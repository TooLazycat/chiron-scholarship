"""Rehearse a builder mapping against the packaged public MCP using synthetic notices."""

import asyncio
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from .. import __version__
from ..core import ChironError
from ..diagnostics import _error, public_session
from ..scholarship_demo import SOURCE, seed_scholarship_demo
from ..service import Chiron
from .builder import CONTRACT, BuilderAdapter
from .legacy_client import require_sdk
from .public_api import PUBLIC_TOOLS

PREFLIGHT_TIMEOUT = 40


async def _compare(folder, adapter):
    from jsonschema import validate

    operations = {row["name"]: row for row in adapter.contract()["operations"]}
    tools = {name: row["input_schema"] for name, row in operations.items()}
    async with public_session(folder) as (client, handshake, _):
        advertised = (await client.list_tools()).tools
        schemas = {row.name: row.inputSchema for row in advertised}
        if tools.keys() != PUBLIC_TOOLS or schemas != tools:
            raise ChironError("BUILDER_SCHEMA", "The advertised public input schemas differ")
        for row in advertised:
            result_schema = operations[row.name]["response_schema"]["properties"]["result"]
            if not row.outputSchema or any(
                row.outputSchema.get(k) != v for k, v in result_schema.items()
            ):
                raise ChironError("BUILDER_SCHEMA", "Public result schemas differ")
        called = []

        async def compare(name, **arguments):
            request = {"contract": CONTRACT, "operation": name, "arguments": arguments}
            response = adapter.call(request)
            validate(response, operations[name]["response_schema"])
            local = response["result"]
            wire = await client.call_tool(name, arguments)
            if wire.isError or wire.structuredContent != json.loads(json.dumps(local)):
                raise ChironError("BUILDER_RESULT", f"Public results differ for {name}")
            called.append(name)
            return local

        await compare("get_coverage")
        await compare("list_sources")
        await compare("get_source_status", source_id=SOURCE.id)
        items = (await compare("search_opportunities", keyword="장학", source_id=SOURCE.id))[
            "items"
        ]
        if not items:
            raise ChironError("BUILDER_RESULT", "The synthetic scholarship search returned no rows")
        key = items[0]["id"]
        for name in ("get_opportunity", "get_opportunity_evidence", "get_opportunity_history"):
            row = await compare(name, opportunity_id=key)
            if row["id"] != key:
                raise ChironError("BUILDER_RESULT", "The selected public notice changed")
        rejected = []
        for name, arguments in (
            ("list_sources", {"limit": "1"}),
            ("list_sources", {"unexpected": True}),
            ("get_profile", {}),
        ):
            try:
                adapter.call({"contract": CONTRACT, "operation": name, "arguments": arguments})
            except ChironError as error:
                expected = "INVALID_ARGUMENTS" if name in PUBLIC_TOOLS else "UNKNOWN_OPERATION"
                if error.code != expected:
                    raise
            else:
                raise ChironError("BUILDER_INPUT", f"Local adapter accepted invalid call to {name}")
            if not (await client.call_tool(name, arguments)).isError:
                raise ChironError("BUILDER_INPUT", f"MCP accepted invalid call to {name}")
            rejected.append({"operation": name, "argument_keys": sorted(arguments)})
    digest = hashlib.sha256(json.dumps(tools, sort_keys=True).encode()).hexdigest()
    return {
        "contract": CONTRACT,
        "version": __version__,
        "protocol": handshake.protocolVersion,
        "transport": "local MCP stdio",
        "schema_sha256": digest,
        "matching_operations": sorted(called),
        "rejected_calls": rejected,
        "evidence_notice_id": key,
        "organizer_builder": "NOT_TESTED",
    }


async def _bounded_compare(folder, adapter):
    async with asyncio.timeout(PREFLIGHT_TIMEOUT):
        return await _compare(folder, adapter)


def preflight():
    require_sdk()
    with TemporaryDirectory(prefix="chiron-builder-check-") as work:
        folder = Path(work)
        adapter = BuilderAdapter(folder)
        fixture = seed_scholarship_demo(Chiron(folder))
        path = folder / "public.sqlite3"
        before = hashlib.sha256(path.read_bytes()).digest()
        try:
            result = asyncio.run(_bounded_compare(folder, adapter))
        except (TimeoutError, ExceptionGroup) as exc:
            failure = _error(exc)
            raise ChironError(failure["code"], failure["message"]) from None
        if (folder / "private.sqlite3").exists() or hashlib.sha256(
            path.read_bytes()
        ).digest() != before:
            raise ChironError("BUILDER_MUTATION", "The rehearsal changed the fixture data")
        return result | {"synthetic_notices": len(fixture), "public_db_unchanged": True}

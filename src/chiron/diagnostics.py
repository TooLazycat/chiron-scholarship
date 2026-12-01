"""Read-only local checks and an actual two-session MCP stdio probe."""

import asyncio
import os
import platform
import sqlite3
import sys
from contextlib import asynccontextmanager, closing
from datetime import timedelta
from importlib import metadata
from pathlib import Path

from . import __version__
from .core import ChironError, canonical_url
from .infrastructure import KINDS, installed_schema_version
from .integrations.mcp_server import PUBLIC_TOOLS


def _public_database(directory: Path) -> dict:
    path = directory / "public.sqlite3"
    if path.is_symlink() or (path.exists() and not path.is_file()):
        raise ChironError("DB_FILE", "Expected a regular public database file")
    if not path.is_file():
        raise ChironError(
            "DB_MISSING",
            "Use init-sample for the bundled public notices, or open your existing data directory",
        )
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=5)) as db:
        db.execute("PRAGMA query_only=ON")
        db.execute("BEGIN")
        if db.execute("PRAGMA application_id").fetchone()[0] != KINDS["public"]:
            raise ChironError("DB_IDENTITY", "This file is not a CHIRON public database")
        current = db.execute("PRAGMA user_version").fetchone()[0]
        expected = installed_schema_version("public")
        if current != expected:
            raise ChironError(
                "SCHEMA_VERSION",
                f"Public schema {current} does not match installed schema {expected}",
            )
        if db.execute("PRAGMA quick_check(1)").fetchone()[0] != "ok":
            raise ChironError("DB_INTEGRITY", "SQLite's public database quick check failed")
        count = db.execute("SELECT count(*) FROM opportunities").fetchone()[0]
        sources = db.execute("SELECT count(*) FROM sources").fetchone()[0]
        return {
            "ok": True,
            "path": str(path),
            "schema_version": current,
            "quick_check": "ok",
            "stored_unique_opportunities": count,
            "registered_sources": sources,
            "journal_mode": db.execute("PRAGMA journal_mode").fetchone()[0],
            "read_only_check": True,
        }


def _server_command() -> tuple[str, list[str], str]:
    """Use the installed entrypoint or the same module in an unpacked checkout."""
    script = Path(sys.executable).parent / ("chiron-mcp.exe" if os.name == "nt" else "chiron-mcp")
    # A source checkout must probe this revision even when a different release is installed.
    module_parent = Path(__file__).resolve().parents[1]
    if module_parent.name == "src" and (module_parent.parent / "run_chiron.py").is_file():
        return sys.executable, ["-B", "-m", "chiron.integrations.mcp_server"], "source_module"
    if script.is_file():
        return str(script), [], "installed_entrypoint"
    return sys.executable, ["-I", "-B", "-m", "chiron.integrations.mcp_server"], "installed_module"


@asynccontextmanager
async def public_session(directory: Path):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    command, args, route = _server_command()
    environment = {
        "CHIRON_DATA_DIR": str(directory),
        "CHIRON_FREEZE": "1",
        "PYTHONIOENCODING": "utf-8",
        "PYTHONUTF8": "1",
    }
    if route == "source_module":
        environment["PYTHONPATH"] = str(Path(__file__).resolve().parents[1])
    params = StdioServerParameters(
        command=command,
        args=args,
        env=environment,
        cwd=directory,
        encoding="utf-8",
        encoding_error_handler="strict",
    )
    # The module/entrypoint receives no profile token or public mutating permissions.
    async with (
        stdio_client(params) as (reader, writer),
        ClientSession(reader, writer, read_timeout_seconds=timedelta(seconds=10)) as session,
    ):
        handshake = await session.initialize()
        if handshake.serverInfo.name != "chiron-mcp" or handshake.serverInfo.version != __version__:
            raise ChironError(
                "MCP_IDENTITY", "The responding server differs from this CHIRON runtime"
            )
        yield session, handshake, route


async def _call(client, name, args):
    result = await client.call_tool(name, args)
    if result.isError or not isinstance(result.structuredContent, dict):
        raise ChironError(
            "MCP_TOOL", f"Public tool {name} did not return a valid structured result"
        )
    return result.structuredContent


def _notice_evidence(item, detail, proof, history):
    """Cross-check one public search hit, its detail, and the stored title citation."""
    key = item["id"]
    if any(response.get("id") != key for response in (detail, proof, history)):
        raise ChironError("MCP_DATA", "Linked public results disagree on notice identity")
    url = item.get("canonical_url")
    versions = history.get("versions")
    if not url or detail.get("canonical_url") != url or not isinstance(versions, list):
        raise ChironError("MCP_DATA", "Linked public results disagree on the notice URL or history")
    title = proof.get("evidence", {}).get("title", {})
    if (
        not title.get("url")
        or not title.get("observed_at")
        or title.get("value") != detail.get("title")
        or title != detail.get("evidence", {}).get("title")
    ):
        raise ChironError("MCP_EVIDENCE", "The notice title lacks a consistent stored citation")
    for version in versions:
        record = version["fields"]["record"]
        observation = record.get("evidence", {}).get("title", {})
        if (
            canonical_url(record.get("official_url") or record["url"]) == url
            and observation.get("value") == title["value"]
            and observation.get("url") == title["url"]
        ):
            # A citation can point to an attachment or a different observation URL.
            # Keep public URLs and query parameters out of shareable doctor reports.
            return {
                "opportunity_id": key,
                "canonical_url_matches": True,
                "title_evidence_matches_history": True,
                "evidence_status": title["status"],
                "checked_live": False,
            }
    raise ChironError("MCP_EVIDENCE", "The cited title has no matching stored observation")


async def probe_stdio(directory: Path) -> dict:
    directory = directory.absolute()
    completed = []
    skipped = []
    async with asyncio.timeout(40):
        async with public_session(directory) as (client, handshake, route):
            listed = await client.list_tools()
            tools = {tool.name for tool in listed.tools}
            if tools != PUBLIC_TOOLS or listed.nextCursor:
                raise ChironError(
                    "MCP_TOOLS", "The installed public tool set differs from the expected seven"
                )
            scope = await _call(client, "get_coverage", {})
            completed.append("get_coverage")
            search = await _call(client, "search_opportunities", {"keyword": "장학", "limit": 1})
            unicode_matches = len(search["items"])
            if not search["items"]:
                search = await _call(client, "search_opportunities", {"limit": 1})
            completed.append("search_opportunities")
            selection = await _call(client, "list_sources", {"limit": 1})
            completed.append("list_sources")
            if selection["sources"]:
                source = selection["sources"][0]["id"]
                state = await _call(client, "get_source_status", {"source_id": source})
                if state["source"]["id"] != source:
                    raise ChironError("MCP_DATA", "Source identity changed between public tools")
                completed.append("get_source_status")
            else:
                skipped.append("get_source_status")
            key = None
            citation = None
            if search["items"]:
                key = search["items"][0]["id"]
                args = {"opportunity_id": key}
                original = await _call(client, "get_opportunity", args)
                proof = await _call(client, "get_opportunity_evidence", args)
                history = await _call(client, "get_opportunity_history", args)
                citation = _notice_evidence(search["items"][0], original, proof, history)
                # Search considers all source observations of the canonical notice. The
                # merged title may come from another source with different wording.
                if unicode_matches and not any(
                    "장학" in revision["fields"]["record"]["title"]
                    for revision in history["versions"]
                ):
                    raise ChironError(
                        "MCP_UNICODE", "No source title matches the Korean search term"
                    )
                completed.extend(
                    ["get_opportunity", "get_opportunity_evidence", "get_opportunity_history"]
                )
            else:
                skipped.extend(
                    ["get_opportunity", "get_opportunity_evidence", "get_opportunity_history"]
                )
        async with public_session(directory) as (again, second, _):
            names = {tool.name for tool in (await again.list_tools()).tools}
            if names != PUBLIC_TOOLS or second.protocolVersion != handshake.protocolVersion:
                raise ChironError(
                    "MCP_RECONNECT", "Reconnected client received a different contract"
                )
            if key:
                record = await _call(again, "get_opportunity", {"opportunity_id": key})
                if record["id"] != key or record["canonical_url"] != original["canonical_url"]:
                    raise ChironError(
                        "MCP_RECONNECT", "Stored notice identity changed after reconnect"
                    )
                with closing(
                    sqlite3.connect((directory / "public.sqlite3").as_uri() + "?mode=ro", uri=True)
                ) as db:
                    row = db.execute(
                        "SELECT canonical_url FROM opportunities WHERE id=?", (key,)
                    ).fetchone()
                    if row != (record["canonical_url"],):
                        raise ChironError(
                            "MCP_DATA", "MCP notice was not present in the selected local database"
                        )
            else:
                await _call(again, "get_coverage", {})
    status = "passed"
    if skipped:
        status = "partial_empty_data"
    elif not unicode_matches:
        status = "partial_no_scholarship"
    return {
        "ok": True,
        "status": status,
        "verification_level": "L2",
        "notice_verification": citation,
        "transport": "stdio",
        "server": handshake.serverInfo.name,
        "server_version": handshake.serverInfo.version,
        "route": route,
        "protocol_version": handshake.protocolVersion,
        "initialized_sessions": 2,
        "tools": sorted(tools),
        "called_tools": sorted(completed),
        "skipped_no_records": sorted(skipped),
        "unicode_query": "장학",
        "unicode_matches_in_first_page": unicode_matches,
        "stored_unique_opportunities": scope["stored_unique_opportunities"],
        "same_notice_after_reconnect": True if key else None,
        "public_only": True,
        "reconnected": True,
    }


def _error(exc) -> dict:
    if isinstance(exc, BaseExceptionGroup):
        for nested in exc.exceptions:
            if isinstance(nested, (ChironError, BaseExceptionGroup)):
                return _error(nested)
        return _error(exc.exceptions[0])
    if isinstance(exc, ChironError):
        return {"ok": False, "code": exc.code, "message": str(exc)}
    if isinstance(exc, TimeoutError):
        return {
            "ok": False,
            "code": "MCP_TIMEOUT",
            "message": "Local MCP subprocess exceeded its time allowance",
        }
    if isinstance(exc, sqlite3.Error):
        return {
            "ok": False,
            "code": "DB_READ",
            "message": "SQLite could not read the public database",
        }
    # Avoid including paths, tokens, exception arguments and untrusted upstream text in diagnostics.
    return {
        "ok": False,
        "code": "LOCAL_RUNTIME",
        "message": "The local runtime check failed",
        "exception_type": type(exc).__name__,
    }


def doctor(directory: Path, *, probe: bool = False, probe_legacy: bool = False) -> dict:
    from .integrations.legacy_client import connection_status

    directory = directory.absolute()
    try:
        sdk = metadata.version("mcp")
    except metadata.PackageNotFoundError:
        sdk = None
    checks = {
        "runtime": {
            "ok": sys.version_info >= (3, 12),
            "python": platform.python_version(),
            "executable": sys.executable,
            "platform": sys.platform,
            "sqlite": sqlite3.sqlite_version,
        },
        "mcp_sdk": {"ok": bool(sdk) or not probe, "installed": sdk, "required_for_probe": probe},
    }
    try:
        checks["public_database"] = _public_database(directory)
    except (ChironError, OSError, sqlite3.Error) as exc:
        checks["public_database"] = _error(exc)
    outcome = {"status": "not_requested", "ok": True}
    if probe:
        if not sdk:
            outcome = _error(
                ChironError(
                    "MCP_DEPENDENCY",
                    "Install the MCP optional requirements with the same Python interpreter",
                )
            )
        elif not checks["public_database"]["ok"]:
            outcome = {"ok": False, "status": "not_run", "code": "DB_UNAVAILABLE"}
        else:
            try:
                outcome = asyncio.run(probe_stdio(directory))
            except Exception as exc:
                outcome = _error(exc)
    legacy = connection_status(probe=probe_legacy)
    return {
        "ok": all(value["ok"] for value in checks.values())
        and outcome["ok"]
        and not (probe_legacy and any(row["status"] == "failed" for row in legacy.values())),
        "version": __version__,
        "data_dir": str(directory),
        "checks": checks,
        "probe": outcome,
        "legacy_connections": legacy,
    }


def render(report: dict) -> str:
    lines = [
        f"PROJECT CHIRON {report['version']}  {'OK' if report['ok'] else 'CHECK REQUIRED'}",
        f"Data directory: {report['data_dir']}",
    ]
    for name, result in report["checks"].items():
        if name == "mcp_sdk" and result["installed"] is None and not result["required_for_probe"]:
            lines.append("mcp_sdk: optional dependency is not installed")
            continue
        lines.append(
            f"{name}: {'OK' if result['ok'] else result.get('code', 'failed')}"
            + (f" — {result['message']}" if result.get("message") else "")
        )
    db = report["checks"]["public_database"]
    if db["ok"]:
        lines.append(
            f"Public records: {db['stored_unique_opportunities']}, sources: {db['registered_sources']}"
        )
    result = report["probe"]
    for provider, row in report["legacy_connections"].items():
        lines.append(
            f"Legacy {provider}: {row['status']}" + (f" ({row['code']})" if "code" in row else "")
        )
    lines.append(f"MCP probe: {result.get('status', result.get('code'))}")
    if "called_tools" in result:
        lines.append(
            f"Public tools exercised: {len(result['called_tools'])}/{len(result['tools'])}, "
            f"sessions: {result['initialized_sessions']}"
        )
    return "\n".join(lines)

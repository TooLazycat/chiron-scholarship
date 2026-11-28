import asyncio
import json
from contextlib import asynccontextmanager
from pathlib import Path

from ..core import ChironError, identifier, now


def require_sdk() -> None:
    try:
        import mcp  # noqa: F401
    except ImportError as exc:
        raise ChironError("MCP_DEPENDENCY", "Install the optional MCP requirements first") from exc


@asynccontextmanager
async def legacy_session(provider: str, checkout: Path, python: Path):
    require_sdk()
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    worker = Path(__file__).with_name("legacy_worker.py").resolve()
    process = StdioServerParameters(
        command=str(python.absolute()),
        cwd=checkout.resolve(strict=True),
        args=["-I", "-B", str(worker), provider, str(checkout.resolve())],
    )
    async with stdio_client(process) as (reader, writer), ClientSession(reader, writer) as client:
        await client.initialize()
        yield client


async def _call(client, name: str, arguments: dict) -> dict:
    output = await client.call_tool(name, arguments)
    if output.isError:
        raise ChironError("UPSTREAM_ERROR", f"Existing MCP tool {name} reported a failure")
    structured = output.structuredContent
    if structured is None and len(output.content) == 1 and output.content[0].type == "text":
        structured = json.loads(output.content[0].text)
    if not isinstance(structured, dict):
        raise ChironError("LEGACY_CONTRACT", "Existing MCP response has an unsupported format")
    return structured


async def snapshot(
    provider: str,
    checkout: Path,
    python: Path,
    sources: list[str],
    *,
    limit: int,
    details: int = 0,
    registry_only: bool = False,
) -> dict:
    maximum = 100 if provider == "inha" else 200
    if not 1 <= limit <= maximum or not 0 <= details <= 3:
        raise ValueError("Limit or detail allowance is outside the legacy contract")
    if not registry_only and (not sources or len(sources) > 12):
        raise ValueError("Select 1–12 specific public sources for each live collection")
    for source in sources:
        identifier(source)
    try:
        async with asyncio.timeout(120), legacy_session(provider, checkout, python) as client:
            registry = await _call(
                client,
                "list_sources",
                {"enabled_only": False} if provider == "radar" else {},
            )
            if registry_only:
                return {"registry": registry}
            args = {"sources": sources, "limit": limit}
            if provider == "inha":
                args |= {"since_hours": None, "include_content": False}
                listing, key, key_id = "get_recent_notices", "notices", "id"
                detail_tool, detail_id = "get_notice", "reference"
            else:
                listing, key, key_id = "get_recent_opportunities", "opportunities", "opportunity_id"
                detail_tool, detail_id = "get_opportunity", "opportunity_id"
            recent = await _call(client, listing, args)
            observed_at = recent.get("fetched_at") or now()
            hydrated = []
            detail_failures = 0
            for item in recent[key][:details]:
                try:
                    hydrated.append(await _call(client, detail_tool, {detail_id: item[key_id]}))
                except ChironError as failure:
                    if failure.code != "UPSTREAM_ERROR":
                        raise
                    detail_failures += 1
            return {
                "registry": registry,
                "recent": recent,
                "details": hydrated,
                "observed_at": observed_at,
                "detail_failures": detail_failures,
                "window": f"existing public source listing; newest {limit} records; no user filter",
            }
    except TimeoutError as exc:
        raise ChironError("UPSTREAM_TIMEOUT", "Existing MCP exceeded the job time limit") from exc

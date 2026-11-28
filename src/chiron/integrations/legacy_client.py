import asyncio
import json
import os
from contextlib import asynccontextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

from ..core import ChironError, identifier, now

COMMAND_ENV = {"inha": "CHIRON_INHA_MCP_COMMAND", "radar": "CHIRON_RADAR_MCP_COMMAND"}


def _executable(path: Path, *, absolute: bool) -> Path:
    path = Path(path)
    if absolute and not path.is_absolute():
        raise ChironError("LEGACY_COMMAND", "An absolute local executable path is required")
    path = path.absolute()
    if os.name == "nt" and path.drive.startswith("\\\\"):
        raise ChironError("LEGACY_COMMAND", "A local drive is required for the executable")
    if (
        not path.is_file()
        or not os.access(path, os.X_OK)
        or (os.name == "nt" and path.suffix.lower() != ".exe")
    ):
        raise ChironError("LEGACY_COMMAND", "Expected an executable file for this operating system")
    if path.resolve().stem.lower() in {
        "sh",
        "bash",
        "zsh",
        "dash",
        "fish",
        "ksh",
        "cmd",
        "pwsh",
        "powershell",
    }:
        raise ChironError(
            "LEGACY_COMMAND", "Select a stdio server executable or its Python environment"
        )
    return path  # Preserve a venv launcher's own environment when the file is a symlink.


def connection(provider, checkout=None, python=None, command=None):
    if provider not in COMMAND_ENV:
        raise ChironError("LEGACY_PROVIDER", "Unknown public source provider")
    if command is not None and (checkout is not None or python is not None):
        raise ChironError("LEGACY_CONFIG", "Choose an installed command or a Python environment")
    if checkout is not None and python is None:
        raise ChironError("LEGACY_CONFIG", "A checkout requires its own Python interpreter")
    if python is not None:
        executable = _executable(python, absolute=checkout is None)
        worker = Path(__file__).with_name("legacy_worker.py").resolve()
        root = Path(checkout).resolve(strict=True) if checkout is not None else None
        if root is not None and not root.is_dir():
            raise ChironError("LEGACY_CONFIG", "Expected a legacy checkout directory")
        return executable, ["-I", "-B", str(worker), provider, *([str(root)] if root else [])], root
    command = command if command is not None else os.environ.get(COMMAND_ENV[provider])
    if not command:
        raise ChironError(
            "LEGACY_DISABLED", "Configure an approved local stdio command or Python environment"
        )
    return _executable(command, absolute=True), [], None


def connection_status(*, probe=False) -> dict:
    from ..collectors.legacy import inventory

    async def registry(provider):
        async with asyncio.timeout(15):
            data = await snapshot(provider, None, None, [], limit=1, registry_only=True)
            return len(inventory(provider, data["registry"]))

    result = {}
    for provider, variable in COMMAND_ENV.items():
        row = {"environment": variable, "status": "disabled", "verified": False}
        result[provider] = row
        if not os.environ.get(variable):
            continue
        try:
            connection(provider)
            row["status"] = "configured_unverified"
            if probe:
                count = asyncio.run(registry(provider))
                row.update(status="registry_verified", verified=True, registered_sources=count)
        except TimeoutError:
            row.update(status="failed", code="UPSTREAM_TIMEOUT")
        except (ChironError, OSError, ValueError, KeyError, TypeError) as exc:
            row.update(status="failed", code=getattr(exc, "code", "LEGACY_CONTRACT"))
    return result


def require_sdk() -> None:
    try:
        import mcp  # noqa: F401
    except ImportError as exc:
        raise ChironError("MCP_DEPENDENCY", "Install the optional MCP requirements first") from exc


@asynccontextmanager
async def legacy_session(provider: str, checkout=None, python=None, *, command=None):
    executable, args, working_dir = connection(provider, checkout, python, command)
    require_sdk()
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    with (
        TemporaryDirectory(prefix="chiron-public-bridge-") as temp,
        open(os.devnull, "w", encoding="utf-8") as errors,
    ):
        # The SDK adds its OS-level allowlist. Caller tokens and data roots are never forwarded.
        process = StdioServerParameters(
            command=str(executable),
            args=args,
            cwd=working_dir or temp,
            env={"PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8", "PYTHONDONTWRITEBYTECODE": "1"},
        )
        async with (
            stdio_client(process, errlog=errors) as (reader, writer),
            ClientSession(reader, writer) as client,
        ):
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
    checkout: Path | None,
    python: Path | None,
    sources: list[str],
    *,
    limit: int,
    details: int = 0,
    registry_only: bool = False,
    command: Path | None = None,
) -> dict:
    maximum = 100 if provider == "inha" else 200
    if not 1 <= limit <= maximum or not 0 <= details <= 3:
        raise ValueError("Limit or detail allowance is outside the legacy contract")
    if not registry_only and (not sources or len(sources) > 12):
        raise ValueError("Select 1–12 specific public sources for each live collection")
    for source in sources:
        identifier(source)
    try:
        async with (
            asyncio.timeout(120),
            legacy_session(provider, checkout, python, command=command) as client,
        ):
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
    except ChironError:
        raise
    except Exception as exc:
        # anyio can group an upstream error when the stdio session closes.
        cause = exc
        while isinstance(cause, ExceptionGroup):
            cause = cause.exceptions[0]
        if isinstance(cause, ChironError):
            raise cause from None
        raise ChironError(
            "UPSTREAM_CONNECTION", "Could not complete the existing public MCP exchange"
        ) from None

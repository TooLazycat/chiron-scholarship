"""Read-only demo engine tools layered on the pinned CHIRON MCP gateway."""

from anyio import to_thread
from contest_intelligence import INTELLIGENCE_TOOLS, run_intelligence
from contest_optimization import OPTIMIZATION_TOOLS, run_optimization

from chiron.core import ChironError

ENGINE_TOOLS = (*INTELLIGENCE_TOOLS, *OPTIMIZATION_TOOLS)
ENGINE_HANDLERS = {
    **{entry["name"]: run_intelligence for entry in INTELLIGENCE_TOOLS},
    **{entry["name"]: run_optimization for entry in OPTIMIZATION_TOOLS},
}


async def engine_result(request, response, data_dir):
    """Run registered extensions only after the pinned gateway accepts the MCP frame."""
    if request.get("method") != "tools/call":
        return False, None
    params = request.get("params")
    if not isinstance(params, dict) or not isinstance(params.get("name"), str):
        return False, None
    name = params["name"]
    handler = ENGINE_HANDLERS.get(name)
    if handler is None:
        return False, None
    arguments = params.get("arguments", {})
    rejected_tool = response.get("result")
    if (
        not isinstance(arguments, dict)
        or not isinstance(rejected_tool, dict)
        or rejected_tool.get("isError") is not True
        or response.get("id") != request.get("id")
    ):
        return True, None
    try:
        projected = await to_thread.run_sync(
            handler,
            data_dir,
            name,
            arguments,
            abandon_on_cancel=True,
        )
    except (ChironError, OSError, ValueError, TypeError, KeyError):
        return True, None
    return True, projected

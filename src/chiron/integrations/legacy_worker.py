"""Run an operator-selected existing checkout using that checkout's Python environment."""

import sys
from pathlib import Path


def main() -> None:
    provider, *checkout = sys.argv[1:]
    root = Path(checkout[0]).resolve(strict=True) if checkout else None
    if provider == "inha" and (root is None or (root / "app" / "mcp" / "server.py").is_file()):
        if root:
            sys.path.insert(0, str(root))
        from app.mcp.server import mcp

        mcp.run(transport="stdio")
    elif provider == "radar" and (
        root is None or (root / "src" / "opportunity_radar" / "mcp_server.py").is_file()
    ):
        if root:
            sys.path.insert(0, str(root / "src"))
        from opportunity_radar.mcp_server import create_mcp

        create_mcp().run(transport="stdio")
    else:
        raise SystemExit("The selected checkout does not match the legacy provider")


if __name__ == "__main__":
    main()

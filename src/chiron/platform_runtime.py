"""Resolve the one user-owned data directory for CLI and MCP, independent of client cwd."""

import os
import sys
from collections.abc import Mapping
from pathlib import Path, PurePath


def platform_directory(
    platform_id: str, home: PurePath, environment: Mapping[str, str]
) -> PurePath:
    if platform_id == "darwin":
        return home / "Library" / "Application Support" / "CHIRON"
    if platform_id == "win32":
        value = environment.get("LOCALAPPDATA")
        candidate = type(home)(value) if value else None
        base = candidate if candidate and candidate.is_absolute() else home / "AppData" / "Local"
        return base / "CHIRON"
    value = environment.get("XDG_DATA_HOME")
    candidate = type(home)(value) if value else None
    base = candidate if candidate and candidate.is_absolute() else home / ".local" / "share"
    return base / "chiron"


def data_directory(override: Path | str | None = None, *, home: Path | None = None) -> Path:
    # A deliberately relative override still follows the caller's historical working directory.
    value = override or os.environ.get("CHIRON_DATA_DIR")
    if value is not None and str(value).strip():
        return Path(value).expanduser().absolute()
    return Path(platform_directory(sys.platform, home or Path.home(), os.environ))

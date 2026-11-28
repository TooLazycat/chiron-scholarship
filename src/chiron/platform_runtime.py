"""Resolve per-platform application data and the native public HTTPS trust configuration."""

import os
import ssl
import sys
from collections.abc import Mapping
from pathlib import Path, PurePath


def public_tls_context() -> ssl.SSLContext:
    context = ssl.create_default_context()
    if sys.platform != "darwin" or "SSL_CERT_FILE" in os.environ or "SSL_CERT_DIR" in os.environ:
        return context
    defaults = ssl.get_default_verify_paths()
    # A capath can load certificates lazily; preserve it even if the current count is zero.
    if not (defaults.cafile or defaults.capath or context.cert_store_stats()["x509_ca"]):
        system_bundle = Path("/etc/ssl/cert.pem")
        if system_bundle.is_file():
            context.load_verify_locations(cafile=str(system_bundle))
    return context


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

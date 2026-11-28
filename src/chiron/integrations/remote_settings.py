"""Operator-selected network exposure and bounds for the optional MCP HTTP listener."""

import ipaddress
import math
import re
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

DNS = re.compile(
    r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)*[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\Z", re.I
)


def origin(value: str) -> str:
    if (
        not isinstance(value, str)
        or not value.isascii()
        or any(ord(c) < 33 or ord(c) == 127 for c in value)
    ):
        raise ValueError("An absolute HTTP(S) origin is required")
    parts = urlsplit(value)
    if (
        parts.scheme not in {"https", "http"}
        or not parts.hostname
        or parts.username is not None
        or parts.password is not None
        or parts.path not in {"", "/"}
        or parts.query
        or parts.fragment
        or any(c in value for c in "?#\\")
        or "%" in parts.netloc
        or parts.netloc.endswith(":")
        or (
            "[" in parts.netloc
            and not re.fullmatch(r"\[[0-9a-fA-F:.]+\](?::[0-9]+)?", parts.netloc)
        )
    ):
        raise ValueError("An origin may contain only a scheme, hostname and optional port")
    host = parts.hostname
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        if len(host) > 253 or not DNS.fullmatch(host):
            raise ValueError("Invalid origin hostname") from None
        loopback = host == "localhost"
    else:
        loopback = address.is_loopback
        host = f"[{address.compressed}]" if address.version == 6 else str(address)
    if parts.scheme == "http" and not loopback:
        raise ValueError("External origins require HTTPS")
    port = parts.port
    if port is not None and not 1 <= port <= 65535:
        raise ValueError("Invalid origin port")
    default_port = 443 if parts.scheme == "https" else 80
    return f"{parts.scheme}://{host}" + (f":{port}" if port and port != default_port else "")


@dataclass(frozen=True)
class RemoteSettings:
    host: str = "127.0.0.1"
    port: int = 8787
    public_url: str | None = None
    allow_network: bool = False
    tls_proxy: bool = False
    certfile: Path | None = None
    keyfile: Path | None = None
    allowed_origins: tuple[str, ...] = ()
    max_request_bytes: int = 65536
    max_response_bytes: int = 4 * 1024 * 1024
    timeout_seconds: float = 15.0
    concurrency: int = 8
    requests_per_minute: int = 120
    user_requests_per_minute: int = 60

    def __post_init__(self):
        counts = (
            self.port,
            self.max_request_bytes,
            self.max_response_bytes,
            self.concurrency,
            self.requests_per_minute,
            self.user_requests_per_minute,
        )
        if (
            not isinstance(self.host, str)
            or any(type(value) is not int for value in counts)
            or type(self.timeout_seconds) not in (int, float)
            or type(self.allow_network) is not bool
            or type(self.tls_proxy) is not bool
        ):
            raise ValueError("Provide a numeric address, typed limits and explicit exposure flags")
        address = ipaddress.ip_address(self.host)
        if "%" in self.host or not 1 <= self.port <= 65535:
            raise ValueError("Use a numeric binding address and a valid port")
        if bool(self.certfile) != bool(self.keyfile):
            raise ValueError("Configure both a TLS certificate and its key")
        if self.certfile and not all(Path(p).is_file() for p in (self.certfile, self.keyfile)):
            raise ValueError("The configured TLS files must exist")
        if self.public_url is not None:
            value = origin(self.public_url)
            if not value.startswith("https://") or not (self.certfile or self.tls_proxy):
                raise ValueError("A public URL requires HTTPS with explicit TLS termination")
            object.__setattr__(self, "public_url", value)
        if self.tls_proxy and (not address.is_loopback or self.certfile or not self.public_url):
            raise ValueError(
                "A TLS-terminating reverse proxy requires a loopback listener and its public URL"
            )
        if not address.is_loopback and not (
            self.allow_network and self.public_url and self.certfile
        ):
            raise ValueError(
                "A non-loopback listener requires explicit approval, an HTTPS public URL and TLS files"
            )
        if not (
            1 <= self.max_request_bytes <= 2**20
            and 256 <= self.max_response_bytes <= 16 * 2**20
            and 1 <= self.concurrency <= 64
            and 1 <= self.requests_per_minute <= 10000
            and 1 <= self.user_requests_per_minute <= 10000
            and math.isfinite(self.timeout_seconds)
            and 0 < self.timeout_seconds <= 120
        ):
            raise ValueError("A transport limit is outside its supported range")
        if len(self.allowed_origins) > 32:
            raise ValueError("Too many allowed browser origins")
        object.__setattr__(self, "allowed_origins", tuple(origin(v) for v in self.allowed_origins))

    @property
    def origins(self):
        if self.public_url:
            return (self.public_url,)
        scheme = "https" if self.certfile else "http"
        address = ipaddress.ip_address(self.host)
        literal = f"[{address.compressed}]" if address.version == 6 else str(address)
        return tuple(
            dict.fromkeys(
                origin(f"{scheme}://{host}:{self.port}")
                for host in (literal, "localhost", "127.0.0.1", "[::1]")
            )
        )

    @property
    def hosts(self):
        hosts = []
        for value in self.origins:
            parsed = urlsplit(value)
            hosts.append(parsed.netloc)
            if parsed.port is None:
                default = 443 if parsed.scheme == "https" else 80
                hosts.append(f"{parsed.netloc}:{default}")
        return tuple(hosts)

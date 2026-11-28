"""Report local TLS and proxy configuration without exposing addresses, paths, or credentials."""

import json
import os
import platform
import ssl
import sys
from datetime import UTC, datetime
from pathlib import Path
from urllib.request import getproxies


def inspect():
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
    from chiron.platform_runtime import public_tls_context

    context = ssl.create_default_context()
    collector = public_tls_context()
    proxies = getproxies()
    return {
        "checked_at_utc": datetime.now(UTC).isoformat(),
        "python": platform.python_version(),
        "tls_library": ssl.OPENSSL_VERSION,
        "verify_hostname": context.check_hostname,
        "certificate_verification_required": context.verify_mode == ssl.CERT_REQUIRED,
        "minimum_tls": context.minimum_version.name,
        "trust_store_counts": context.cert_store_stats(),
        "collector_trust_store_counts": collector.cert_store_stats(),
        "collector_requires_certificate_and_hostname": collector.verify_mode == ssl.CERT_REQUIRED
        and collector.check_hostname,
        "proxy_configured": {kind: bool(proxies.get(kind)) for kind in ("http", "https", "all")},
        "custom_ca_configured": any(
            os.environ.get(name) for name in ("SSL_CERT_FILE", "SSL_CERT_DIR")
        ),
        "network_attempt": False,
        "native_collector_route": "Uses direct HTTPS to a validated address with the original hostname for TLS validation.",
    }


if __name__ == "__main__":
    print(json.dumps(inspect(), indent=2))

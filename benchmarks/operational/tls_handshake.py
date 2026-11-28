"""Exercise native TLS hostname and issuer checks over memory BIOs, with an ephemeral test CA."""

import json
import os
import platform
import ssl
import sys
import tempfile
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from chiron.platform_runtime import public_tls_context  # noqa: E402


def certificate_pair(folder, hostname):
    now = datetime.now(UTC)
    ca_key, key = (ec.generate_private_key(ec.SECP256R1()) for _ in range(2))
    authority = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "CHIRON synthetic CA")])

    def issue(name, public_key, *, ca):
        builder = (
            x509.CertificateBuilder()
            .issuer_name(authority)
            .subject_name(name)
            .public_key(public_key)
            .serial_number(x509.random_serial_number())
            .not_valid_before(now - timedelta(hours=1))
            .not_valid_after(now + timedelta(hours=1))
            .add_extension(x509.BasicConstraints(ca, 0 if ca else None), critical=True)
            .add_extension(x509.SubjectKeyIdentifier.from_public_key(public_key), critical=False)
            .add_extension(
                x509.AuthorityKeyIdentifier.from_issuer_public_key(ca_key.public_key()),
                critical=False,
            )
            .add_extension(
                x509.KeyUsage(True, False, False, False, False, ca, ca, None, None), critical=True
            )
        )
        if not ca:
            builder = builder.add_extension(
                x509.SubjectAlternativeName([x509.DNSName(hostname)]), critical=False
            ).add_extension(
                x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False
            )
        return builder.sign(ca_key, hashes.SHA256()).public_bytes(serialization.Encoding.PEM)

    root, leaf, private = (folder / name for name in ("ca.pem", "site.pem", "synthetic.key"))
    root.write_bytes(issue(authority, ca_key.public_key(), ca=True))
    leaf.write_bytes(
        issue(
            x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, hostname)]),
            key.public_key(),
            ca=False,
        )
    )
    private.write_bytes(
        key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )
    private.chmod(0o600)
    return root, leaf, private


def handshake(client_context, server_context, hostname):
    incoming, outgoing = [ssl.MemoryBIO() for _ in range(2)], [ssl.MemoryBIO() for _ in range(2)]
    peers = (
        client_context.wrap_bio(incoming[0], outgoing[0], server_hostname=hostname),
        server_context.wrap_bio(incoming[1], outgoing[1], server_side=True),
    )
    complete = [False, False]
    for _ in range(16):
        for i, peer in enumerate(peers):
            if not complete[i]:
                try:
                    peer.do_handshake()
                    complete[i] = True
                except ssl.SSLWantReadError:
                    pass
            data = outgoing[i].read()
            if data:
                incoming[1 - i].write(data)
        if all(complete):
            return peers[0].version()
    raise RuntimeError("TLS handshake did not finish within the fixture budget")


def measure(folder):
    host = "chiron-test.example"
    ca, cert, key = certificate_pair(folder, host)
    server = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    server.load_cert_chain(cert, key)
    system = public_tls_context()
    with patch.dict(os.environ, {"SSL_CERT_FILE": str(ca)}):
        client = public_tls_context()
    negotiated = handshake(client, server, host)
    results = {}
    for label, context, site in (
        ("wrong_hostname", client, "other.example"),
        ("untrusted_issuer", system, host),
    ):
        try:
            handshake(context, server, site)
        except ssl.SSLCertVerificationError as exc:
            results[label] = {"rejected": True, "verify_code": exc.verify_code}
        else:
            raise RuntimeError(f"Invalid fixture accepted: {label}")
    return {
        "checked_at_utc": datetime.now(UTC).isoformat(),
        "python": platform.python_version(),
        "scope": "in_process_memory_bio_synthetic_certificates",
        "trusted_name_and_chain": negotiated,
        "negative_controls": results,
        "network_requests": 0,
        "socket_connections": 0,
    }


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="chiron-synthetic-tls-") as temp:
        print(json.dumps(measure(Path(temp)), indent=2))

"""Resource-server validation and locally approved, per-request career account bindings."""

import argparse
import hashlib
import json
import os
import re
import sqlite3
import stat
import sys
import time
from collections.abc import Iterable, Mapping
from contextlib import closing, contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

from ..career_memory import CareerMemory, LinkedCareerAccount
from ..core import ChironError
from ..infrastructure import KINDS, installed_schema_version, request_deadline

TOOL_SCOPES = {
    "get_profile": "chiron:profile:read",
    "update_profile": "chiron:profile:write",
    "list_experiences": "chiron:experiences:read",
    "save_experience": "chiron:experiences:write",
    "recommend_opportunities": "chiron:recommendations:read",
    "prepare_application": "chiron:applications:write",
    "get_application_status": "chiron:applications:read",
}
SCOPES = frozenset(TOOL_SCOPES.values())
WRITE_SCOPES = frozenset(value for value in SCOPES if value.endswith(":write"))
_SCOPE_TOKEN = re.compile(r"[!#-\[\]-~]{1,128}\Z")
_KEY_ID = re.compile(r"[A-Za-z0-9._-]{1,128}\Z")
_STATE = ContextVar("chiron_verified_remote_request", default=None)


class RemoteAuthError(ChironError):
    """Stable client-facing errors never include caller input, credentials, or identifiers."""

    def __init__(self, code="INVALID_TOKEN", *, required_scopes=()):
        messages = {
            "MISSING_TOKEN": "Bearer authentication is required",
            "INVALID_TOKEN": "The bearer credential was rejected",
            "INSUFFICIENT_SCOPE": "This operation needs an additional scope",
            "ACCESS_DENIED": "This identity has no active grant for this resource",
            "FROZEN": "Changes are disabled during review",
            "GRANT_UNAVAILABLE": "The authorization store is unavailable",
            "REQUEST_TIMEOUT": "The request exceeded its time allowance",
        }
        super().__init__(code, messages[code])
        self.status = {
            "MISSING_TOKEN": 401,
            "INVALID_TOKEN": 401,
            "GRANT_UNAVAILABLE": 503,
            "REQUEST_TIMEOUT": 504,
        }.get(code, 403)
        self.required_scopes = tuple(sorted(SCOPES.intersection(required_scopes)))


def _https(value):
    if (
        not isinstance(value, str)
        or len(value) > 1024
        or not value.isascii()
        or any(ord(c) <= 32 or ord(c) == 127 or c in '%?#"\\' for c in value)
    ):
        raise ValueError("Use an absolute HTTPS issuer or resource")
    parsed = urlsplit(value)
    if (
        parsed.scheme != "https"
        or not parsed.hostname
        or parsed.username is not None
        or parsed.password is not None
        or parsed.query
        or parsed.fragment
        or "*" in parsed.netloc
        or any(part in {".", ".."} for part in parsed.path.split("/"))
    ):
        raise ValueError("Use a configured HTTPS issuer or resource without credentials or query")
    if parsed.port is not None and not 0 < parsed.port < 65536:
        raise ValueError("Invalid HTTPS port")
    return value


def _text(value, limit):
    return (
        isinstance(value, str)
        and 0 < len(value) <= limit
        and not any(ord(c) < 32 or ord(c) == 127 for c in value)
    )


def _subject_key(issuer, resource, subject, client_id):
    if not _text(subject, 255) or not _text(client_id, 255):
        raise ValueError("Invalid issuer subject or registered client")
    encoded = json.dumps(
        [_https(issuer), _https(resource), client_id, subject],
        ensure_ascii=False,
        separators=(",", ":"),
    ).encode()
    return hashlib.sha256(encoded).hexdigest()


def _selected(scopes):
    if isinstance(scopes, (str, bytes)):
        raise ValueError("Supply individual supported scope names")
    values = frozenset(scopes)
    if not values.issubset(SCOPES):
        raise ValueError("Unsupported personal tool scope")
    return values


def _mutable():
    if os.environ.get("CHIRON_FREEZE") == "1":
        raise RemoteAuthError("FROZEN")


class GrantStore:
    """The existing private DB remains untouched by provisioning and revocation."""

    def __init__(self, data_dir):
        self.data_dir = Path(data_dir).resolve()
        self.path = self.data_dir / "remote_grants.sqlite3"

    def _change(self, memory, local_token, key, scopes):
        _mutable()
        if memory.db.path.parent.resolve() != self.data_dir:
            raise ValueError(
                "The career account and authorization store must share a data directory"
            )
        try:
            return memory.manage_remote_link(local_token, key, scopes)
        except ChironError as error:
            if error.code in {"ACCESS_DENIED", "GRANT_UNAVAILABLE", "FROZEN"}:
                raise RemoteAuthError(error.code) from None
            raise

    def bind_local(self, memory, local_token, *, issuer, resource, subject, client_id, scopes):
        selected = _selected(scopes)
        if not selected:
            raise ValueError("A new authorization requires at least one personal tool scope")
        return self._change(
            memory,
            local_token,
            _subject_key(issuer, resource, subject, client_id),
            " ".join(sorted(selected)),
        )

    def revoke_local(self, memory, local_token, *, issuer, resource, subject, client_id):
        return self._change(
            memory, local_token, _subject_key(issuer, resource, subject, client_id), None
        )

    def resolve(self, subject_key, token_scopes, required):
        private = self.data_dir / "private.sqlite3"
        if not self.path.is_file() or not private.is_file():
            raise RemoteAuthError("ACCESS_DENIED")
        if self.path.is_symlink() or private.is_symlink():
            raise RemoteAuthError("GRANT_UNAVAILABLE")
        deadline = request_deadline()
        timeout = 3 if deadline is None else min(3, max(0, deadline - time.monotonic()))
        try:
            with closing(
                sqlite3.connect(self.path.as_uri() + "?mode=ro", uri=True, timeout=timeout)
            ) as conn:
                if deadline is not None:
                    conn.set_progress_handler(lambda: int(time.monotonic() >= deadline), 1000)
                conn.execute("ATTACH DATABASE ? AS career", (private.as_uri() + "?mode=ro",))
                conn.execute("PRAGMA query_only=ON")
                conn.execute("BEGIN")
                if (
                    conn.execute("PRAGMA main.application_id").fetchone()[0]
                    != KINDS["remote_grants"]
                    or conn.execute("PRAGMA main.user_version").fetchone()[0]
                    != installed_schema_version("remote_grants")
                    or conn.execute("PRAGMA career.application_id").fetchone()[0]
                    != KINDS["private"]
                    or conn.execute("PRAGMA career.user_version").fetchone()[0]
                    != installed_schema_version("private")
                ):
                    raise RemoteAuthError("GRANT_UNAVAILABLE")
                row = conn.execute(
                    "SELECT g.account_id,g.scopes FROM grants AS g JOIN career.accounts AS a ON a.id=g.account_id WHERE g.subject_key=?",
                    (subject_key,),
                ).fetchone()
        except sqlite3.Error:
            if deadline is not None and time.monotonic() >= deadline:
                raise RemoteAuthError("REQUEST_TIMEOUT") from None
            raise RemoteAuthError("GRANT_UNAVAILABLE") from None
        if deadline is not None and time.monotonic() >= deadline:
            raise RemoteAuthError("REQUEST_TIMEOUT")
        if row is None:
            raise RemoteAuthError("ACCESS_DENIED")
        granted = frozenset(row[1].split())
        if not granted.issuperset(required):
            raise RemoteAuthError("ACCESS_DENIED")
        if not token_scopes.issuperset(required) or not granted.intersection(token_scopes):
            raise RemoteAuthError("INSUFFICIENT_SCOPE", required_scopes=required or granted)
        return LinkedCareerAccount(row[0]), granted.intersection(token_scopes)


@dataclass(frozen=True, slots=True, repr=False)
class Principal:
    _policy: object = field(compare=False)
    _subject_key: str
    rate_key: str = field(repr=False)
    scopes: frozenset[str]
    expires_at: int


def _bearer(headers):
    if hasattr(headers, "getlist"):
        values = headers.getlist("authorization")
    else:
        pairs = headers.items() if isinstance(headers, Mapping) else headers
        values = []
        for name, val in pairs:
            if isinstance(name, (str, bytes)) and name.lower() in (
                "authorization",
                b"authorization",
            ):
                values.append(val)
    if not values:
        raise RemoteAuthError("MISSING_TOKEN")
    if len(values) != 1:
        raise RemoteAuthError()
    raw = values[0]
    if isinstance(raw, bytes):
        try:
            raw = raw.decode("ascii")
        except UnicodeError:
            raise RemoteAuthError() from None
    if not isinstance(raw, str) or len(raw) > 16384:
        raise RemoteAuthError()
    scheme, sep, value = raw.partition(" ")
    if (
        scheme.lower() != "bearer"
        or not sep
        or not re.fullmatch(r"[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+", value)
    ):
        raise RemoteAuthError()
    return value


class RemoteAuth:
    """One explicitly configured OAuth protected resource; no token endpoint or outbound key fetch."""

    def __init__(
        self,
        *,
        issuer,
        resource,
        public_keys,
        client_ids,
        grants: GrantStore,
        frozen=False,
        max_lifetime_seconds=3600,
    ):
        import jwt
        from cryptography.hazmat.primitives.asymmetric.rsa import RSAPublicKey
        from cryptography.hazmat.primitives.serialization import load_pem_public_key

        self.issuer = _https(issuer)
        self.resource = _https(resource)
        if (
            isinstance(client_ids, str)
            or not isinstance(grants, GrantStore)
            or type(frozen) is not bool
        ):
            raise ValueError(
                "Provide an explicit grant store, review mode and reviewed client list"
            )
        self._clients = frozenset(client_ids)
        if not all(_text(c, 255) for c in self._clients):
            raise ValueError("Supply a reviewed OAuth client allowlist")
        if not self._clients or len(self._clients) > 100 or not 1 <= len(public_keys) <= 16:
            raise ValueError("At least one trusted client and key are required")
        if type(max_lifetime_seconds) is not int or not 1 <= max_lifetime_seconds <= 86400:
            raise ValueError("Select an access token lifetime within one day")
        self._keys = {}
        for kid, contents in public_keys.items():
            if not isinstance(kid, str) or not _KEY_ID.fullmatch(kid):
                raise ValueError("Invalid configured key identifier")
            raw = contents.encode("ascii") if isinstance(contents, str) else contents
            if not isinstance(raw, bytes) or not 1 <= len(raw) <= 16384:
                raise ValueError("Supply a public RSA verification key")
            key = load_pem_public_key(raw)
            if not isinstance(key, RSAPublicKey) or not 2048 <= key.key_size <= 8192:
                raise ValueError("Supply an RSA public key between 2048 and 8192 bits")
            self._keys[kid] = key
        self._jwt = jwt
        self._owner = object()
        self.grants = grants
        self.frozen = bool(frozen)
        self._lifetime = max_lifetime_seconds
        url = urlsplit(self.resource)
        self.metadata_url = urlunsplit(
            (url.scheme, url.netloc, "/.well-known/oauth-protected-resource" + url.path, "", "")
        )

    def metadata(self):
        return {
            "resource": self.resource,
            "authorization_servers": [self.issuer],
            "scopes_supported": sorted(SCOPES),
            "bearer_methods_supported": ["header"],
        }

    def challenge(self, error):
        values = [f'resource_metadata="{self.metadata_url}"']
        if error.code == "INVALID_TOKEN":
            values.append('error="invalid_token"')
        elif error.code == "INSUFFICIENT_SCOPE":
            values.append('error="insufficient_scope"')
            if error.required_scopes:
                values.append('scope="' + " ".join(error.required_scopes) + '"')
        return "Bearer " + ", ".join(values)

    def authorize(self, headers, required_scopes: Iterable[str] = ()):
        token = _bearer(headers)
        try:
            header = self._jwt.get_unverified_header(token)
            if (
                set(header) - {"typ", "kid", "alg"}
                or header.get("alg") != "RS256"
                or header.get("typ", "").lower() not in {"at+jwt", "application/at+jwt"}
            ):
                raise RemoteAuthError()
            key = self._keys.get(header.get("kid"))
            if key is None:
                raise RemoteAuthError()
            claims = self._jwt.decode(
                token,
                key,
                algorithms=["RS256"],
                issuer=self.issuer,
                audience=self.resource,
                options={
                    "strict_aud": True,
                    "require": ["iss", "aud", "sub", "exp", "iat", "client_id", "jti", "scope"],
                },
            )
            if (
                claims["client_id"] not in self._clients
                or not _text(claims["jti"], 255)
                or type(claims["iat"]) is not int
                or type(claims["exp"]) is not int
                or "nbf" in claims
                and type(claims["nbf"]) is not int
                or not 0 < claims["exp"] - claims["iat"] <= self._lifetime
            ):
                raise RemoteAuthError()
            identity = _subject_key(self.issuer, self.resource, claims["sub"], claims["client_id"])
            if not _text(claims["scope"], 2048):
                raise RemoteAuthError()
            scopes = frozenset(claims["scope"].split(" "))
            if not all(_SCOPE_TOKEN.fullmatch(s) for s in scopes):
                raise RemoteAuthError()
            rate_key = hashlib.sha256(
                json.dumps(
                    [self.issuer, claims["sub"]], ensure_ascii=False, separators=(",", ":")
                ).encode()
            ).hexdigest()
            principal = Principal(
                self._owner, identity, rate_key, SCOPES.intersection(scopes), claims["exp"]
            )
        except (
            self._jwt.PyJWTError,
            ValueError,
            TypeError,
            AttributeError,
            KeyError,
            OverflowError,
        ):
            raise RemoteAuthError() from None
        self._resolve(principal, _selected(required_scopes))
        return principal

    def _resolve(self, principal, required):
        if (
            not isinstance(principal, Principal)
            or principal._policy is not self._owner
            or principal.expires_at <= time.time()
        ):
            raise RemoteAuthError()
        if required.intersection(WRITE_SCOPES) and (
            self.frozen or os.environ.get("CHIRON_FREEZE") == "1"
        ):
            raise RemoteAuthError("FROZEN")
        return self.grants.resolve(principal._subject_key, principal.scopes, required)

    @contextmanager
    def bind(self, principal):
        if not isinstance(principal, Principal) or principal._policy is not self._owner:
            raise RemoteAuthError()
        reset = _STATE.set(principal)
        try:
            yield
        finally:
            _STATE.reset(reset)

    def require_tool(self, tool_name):
        if tool_name not in TOOL_SCOPES:
            raise RemoteAuthError("ACCESS_DENIED")
        actor, _ = self._resolve(_STATE.get(), {TOOL_SCOPES[tool_name]})
        return actor

    def visible_tools(self):
        _, scopes = self._resolve(_STATE.get(), set())
        if self.frozen or os.environ.get("CHIRON_FREEZE") == "1":
            scopes = scopes - WRITE_SCOPES
        return {name for name, scope in TOOL_SCOPES.items() if scope in scopes}


def _input_file(path, *, token=False):
    if path.is_symlink() or not path.is_file():
        raise ValueError("Expected a regular local input file")
    descriptor = os.open(
        path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    )
    with os.fdopen(descriptor, "rb") as source:
        meta = os.fstat(source.fileno())
        if not stat.S_ISREG(meta.st_mode) or not os.path.samestat(meta, path.lstat()):
            raise ValueError("Expected a stable regular file")
        if token and os.name == "posix" and (meta.st_uid != os.getuid() or meta.st_mode & 0o077):
            raise ValueError("Use an owner-only local token file")
        value = source.read(1025)
    if len(value) > 1024:
        raise ValueError("Input exceeded the authorization identifier limit")
    return value.decode("utf-8-sig").rstrip("\r\n")


def main(argv=None):
    from ..platform_runtime import data_directory

    class GrantParser(argparse.ArgumentParser):
        def error(self, message):
            self.print_usage(sys.stderr)
            self.exit(2, "Invalid authorization command or options. Use --help.\n")

    cli = GrantParser(
        description="Locally link or revoke a verified OAuth identity and a CHIRON account"
    )
    cli.add_argument("action", choices=("link", "revoke"))
    cli.add_argument("--data-dir", type=Path)
    cli.add_argument("--issuer", required=True)
    cli.add_argument(
        "--resource", required=True, help="Canonical HTTPS URI of the protected MCP resource"
    )
    cli.add_argument("--client-id", required=True)
    cli.add_argument("--token-file", type=Path, required=True)
    cli.add_argument(
        "--subject-file",
        type=Path,
        help="Read the exact verified provider subject from this file (default: standard input)",
    )
    cli.add_argument("--scope", action="append", choices=sorted(SCOPES), default=[])
    args = cli.parse_args(argv)
    try:
        _mutable()
        if (args.action == "link") != bool(args.scope):
            raise ValueError("Linking requires scopes; revoke removes the entire local grant")
        root = data_directory(args.data_dir)
        key = _input_file(args.token_file, token=True)
        if args.subject_file is not None:
            subject = _input_file(args.subject_file)
        else:
            raw = sys.stdin.readline(1025)
            if len(raw) > 1024:
                raise ValueError("Input exceeded the authorization identifier limit")
            subject = raw.rstrip("\r\n")
        details = {
            "issuer": args.issuer,
            "resource": args.resource,
            "subject": subject,
            "client_id": args.client_id,
        }
        memory = CareerMemory(root, existing_only=True)
        store = GrantStore(root)
        if args.action == "link":
            store.bind_local(memory, key, **details, scopes=args.scope)
            status = "linked"
        else:
            status = "revoked" if store.revoke_local(memory, key, **details) else "absent"
    except (OSError, ValueError, sqlite3.Error, ChironError) as error:
        code = error.code if isinstance(error, ChironError) else "INVALID_LOCAL_INPUT"
        print(json.dumps({"ok": False, "error": code}), file=sys.stderr)
        return 1
    print(json.dumps({"ok": True, "status": status}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

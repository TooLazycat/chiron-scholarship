"""Bound HTTP work before handing a complete request to the SDK transport."""

import asyncio
import ipaddress
import json
import time
from collections import Counter
from contextlib import nullcontext, suppress

from ..infrastructure import read_deadline

_BROWSER_HEADERS = {"accept", "authorization", "content-type", "mcp-protocol-version"}
_SDK_HEADERS = {
    b"host",
    b"origin",
    b"content-type",
    b"content-length",
    b"accept",
    b"mcp-protocol-version",
    b"mcp-session-id",
    b"last-event-id",
}


class Refused(Exception):
    def __init__(self, status, code, headers=()):
        self.status, self.code, self.headers = status, code, headers


async def reply(send, status, document, headers=()):
    body = json.dumps(document, ensure_ascii=False, separators=(",", ":")).encode()
    await send(
        {
            "type": "http.response.start",
            "status": status,
            "headers": [
                (b"content-type", b"application/json; charset=utf-8"),
                (b"content-length", str(len(body)).encode()),
                (b"cache-control", b"no-store"),
                (b"x-content-type-options", b"nosniff"),
                *headers,
            ],
        }
    )
    await send({"type": "http.response.body", "body": body})


async def read_body(receive, limit):
    body = bytearray()
    while True:
        event = await receive()
        if event["type"] == "http.disconnect":
            raise Refused(499, "CLIENT_DISCONNECTED")
        chunk = event.get("body", b"")
        if len(body) + len(chunk) > limit:
            raise Refused(413, "REQUEST_LIMIT")
        body.extend(chunk)
        if not event.get("more_body"):
            return bytes(body)


def headers_for(scope):
    headers = {}
    for k, v in scope["headers"]:
        key = k.decode("latin1").lower()
        if key in headers and key in {
            "host",
            "origin",
            "content-length",
            "authorization",
            "mcp-protocol-version",
        }:
            raise Refused(400, "DUPLICATE_HEADER")
        headers[key] = v.decode("latin1")
    return headers


class TransportGuard:
    def __init__(self, app, *, settings, authorization, metrics):
        self.app = app
        self.settings = settings
        self.authorization = authorization
        self.metrics = metrics
        self.local = ipaddress.ip_address(settings.host).is_loopback
        self.hosts = frozenset(settings.hosts)
        self.origins = frozenset((*settings.origins, *settings.allowed_origins))
        self.active = 0
        self.peers = Counter()
        self.users = Counter()
        self.window = -1

    def check_rate(self, counts, key, limit):
        now = time.monotonic()
        window = int(now // 60)
        if window != self.window:
            self.peers.clear()
            self.users.clear()
            self.window = window
        if (key not in counts and len(counts) >= 1024) or counts[key] >= limit:
            raise Refused(
                429,
                "RATE_LIMIT",
                [(b"retry-after", str(60 - int(now) % 60).encode())],
            )
        counts[key] += 1

    def admit(self, scope):
        peer = (scope.get("client") or ("local", 0))[0]
        self.check_rate(self.peers, peer, self.settings.requests_per_minute)
        if self.active >= self.settings.concurrency:
            raise Refused(503, "SERVER_BUSY", [(b"retry-after", b"1")])

    def validate(self, scope, headers):
        if self.local:
            try:
                peer = ipaddress.ip_address((scope.get("client") or ("", 0))[0])
            except ValueError:
                raise Refused(403, "LOCAL_PEER_REQUIRED") from None
            if not peer.is_loopback:
                raise Refused(403, "LOCAL_PEER_REQUIRED")
        if self.settings.certfile and scope.get("scheme") != "https":
            raise Refused(403, "TLS_REQUIRED")
        if headers.get("host", "").lower() not in self.hosts:
            raise Refused(421, "HOST_NOT_ALLOWED")
        incoming = headers.get("origin")
        if incoming is not None and incoming not in self.origins:
            raise Refused(403, "ORIGIN_NOT_ALLOWED")
        if scope.get("query_string"):
            raise Refused(400, "QUERY_NOT_ACCEPTED")
        size = headers.get("content-length")
        if size is not None:
            if not size.isascii() or not size.isdigit() or len(size) > 12:
                raise Refused(400, "INVALID_LENGTH")
            if int(size) > self.settings.max_request_bytes:
                raise Refused(413, "REQUEST_LIMIT")
        if headers.get("content-encoding", "identity").lower() != "identity":
            raise Refused(415, "ENCODING_NOT_SUPPORTED")

    async def principal(self, path, headers, body):
        if path != "/mcp/personal" or self.authorization is None:
            return nullcontext()
        from anyio import to_thread

        from .remote_auth import TOOL_SCOPES, RemoteAuthError

        try:
            try:
                request = json.loads(body)
            except (ValueError, UnicodeError, RecursionError):
                request = None  # The SDK handles framing after authentication.
            required = ()
            if isinstance(request, dict) and request.get("method") == "tools/call":
                params = request.get("params")
                name = params.get("name") if isinstance(params, dict) else None
                if isinstance(name, str) and name in TOOL_SCOPES:
                    required = (TOOL_SCOPES[name],)
            actor = await to_thread.run_sync(self.authorization.authorize, headers, required)
        except RemoteAuthError as exc:
            challenge = self.authorization.challenge(exc)
            raise Refused(
                exc.status, exc.code, [(b"www-authenticate", challenge.encode("ascii"))]
            ) from None
        self.check_rate(self.users, actor.rate_key, self.settings.user_requests_per_minute)
        return self.authorization.bind(actor)

    async def dispatch(self, scope, receive, headers):
        path = scope["path"]
        is_mcp = path == "/mcp" or (path == "/mcp/personal" and self.authorization is not None)
        if is_mcp and scope["method"] != "POST":
            if scope["method"] == "OPTIONS" and headers.get("origin"):
                requested = {
                    v.strip().lower()
                    for v in headers.get("access-control-request-headers", "").split(",")
                    if v.strip()
                }
                if (
                    headers.get("access-control-request-method") != "POST"
                    or not requested <= _BROWSER_HEADERS
                ):
                    raise Refused(403, "PREFLIGHT_NOT_ALLOWED")
                return {
                    "type": "http.response.start",
                    "status": 204,
                    "headers": [
                        (b"access-control-allow-methods", b"POST"),
                        (
                            b"access-control-allow-headers",
                            ", ".join(sorted(_BROWSER_HEADERS)).encode(),
                        ),
                        (b"access-control-max-age", b"300"),
                    ],
                }, b""
            raise Refused(405, "POST_REQUIRED", [(b"allow", b"POST, OPTIONS")])
        if (
            is_mcp
            and headers.get("content-type", "").partition(";")[0].strip().lower()
            != "application/json"
        ):
            raise Refused(415, "JSON_REQUIRED")
        body = await read_body(receive, self.settings.max_request_bytes)
        if is_mcp:
            try:
                body.decode("utf-8")
            except UnicodeDecodeError:
                raise Refused(400, "UTF8_REQUIRED") from None
        first = True
        start, output = None, bytearray()
        oversized = False
        disconnected = asyncio.Event()

        async def replay():
            nonlocal first
            if first:
                first = False
                return {"type": "http.request", "body": body, "more_body": False}
            await disconnected.wait()
            return {"type": "http.disconnect"}

        async def wait_for_disconnect():
            # Once the body is complete the next transport event may arrive
            # before a tool finishes. Only this task reads the actual connection.
            while True:
                if (await receive())["type"] == "http.disconnect":
                    disconnected.set()
                    return

        async def capture(message):
            nonlocal start, oversized
            if message["type"] == "http.response.start":
                start = message
            elif message["type"] == "http.response.body":
                piece = message.get("body", b"")
                if oversized or len(output) + len(piece) > self.settings.max_response_bytes:
                    oversized = True
                    output.clear()
                else:
                    output.extend(piece)

        principal = await self.principal(path, headers, body)
        clean_scope = dict(
            scope,
            headers=[
                (k, v.lower() if k.lower() == b"host" else v)
                for k, v in scope["headers"]
                if k.lower() in _SDK_HEADERS
            ],
        )
        with principal:
            handling = asyncio.create_task(self.app(clean_scope, replay, capture))
            watching = asyncio.create_task(wait_for_disconnect())
            try:
                finished, _ = await asyncio.wait(
                    {handling, watching}, return_when=asyncio.FIRST_COMPLETED
                )
                if handling not in finished:
                    await watching
                    raise Refused(499, "CLIENT_DISCONNECTED")
                await handling
            except Refused:
                raise
            except Exception:
                raise Refused(503, "TRANSPORT_UNAVAILABLE") from None
            finally:
                handling.cancel()
                watching.cancel()
                await asyncio.gather(handling, watching, return_exceptions=True)
        if oversized:
            raise Refused(503, "RESPONSE_LIMIT")
        if start is None:
            raise Refused(503, "TRANSPORT_UNAVAILABLE")
        return start, bytes(output)

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        started = time.monotonic()
        loop = asyncio.get_running_loop()
        deadline = loop.time() + self.settings.timeout_seconds
        status = 500
        cors = []
        sending = False
        try:
            self.admit(scope)
            self.active += 1
            try:
                async with asyncio.timeout_at(deadline):
                    headers = headers_for(scope)
                    self.validate(scope, headers)
                    if "origin" in headers:
                        cors = [
                            (b"access-control-allow-origin", headers["origin"].encode("ascii")),
                            (b"vary", b"Origin"),
                            (
                                b"access-control-expose-headers",
                                b"WWW-Authenticate, MCP-Protocol-Version, Retry-After",
                            ),
                        ]
                    with read_deadline(started + self.settings.timeout_seconds):
                        start, body = await self.dispatch(scope, receive, headers)
                    if time.monotonic() - started >= self.settings.timeout_seconds:
                        raise TimeoutError()
                status = start["status"]
                safe = [
                    (k, v)
                    for k, v in start.get("headers", ())
                    if k not in {b"cache-control", b"x-content-type-options"}
                ]
                try:
                    async with asyncio.timeout_at(deadline):
                        sending = True
                        await send(
                            dict(
                                start,
                                headers=safe
                                + [
                                    (b"cache-control", b"no-store"),
                                    (b"x-content-type-options", b"nosniff"),
                                    *cors,
                                ],
                            )
                        )
                        await send({"type": "http.response.body", "body": body})
                except OSError:
                    raise Refused(499, "CLIENT_DISCONNECTED") from None
            finally:
                self.active -= 1
        except (TimeoutError, Refused) as exc:
            problem = exc if isinstance(exc, Refused) else Refused(504, "REQUEST_TIMEOUT")
            status = problem.status
            if not sending and status != 499:
                # After response headers are sent, ASGI cannot replace the response.
                # Bound error delivery to peers that have stopped reading.
                with suppress(TimeoutError):
                    async with asyncio.timeout(min(1, self.settings.timeout_seconds)):
                        await reply(
                            send, status, {"error": problem.code}, [*problem.headers, *cors]
                        )
        finally:
            if self.metrics is not None:
                with suppress(Exception):
                    self.metrics("remote_http", status=status, seconds=time.monotonic() - started)

import asyncio
import hashlib
import importlib.util
import sqlite3
import tempfile
import time
import unittest
from contextlib import asynccontextmanager, closing
from pathlib import Path
from types import SimpleNamespace
from unittest import skipUnless
from unittest.mock import patch

from chiron.core import ChironError
from chiron.integrations.remote_guard import TransportGuard
from chiron.integrations.remote_mcp import RemoteSettings, create_app
from chiron.opportunities import OpportunityStore
from scripts.verify_remote_mcp import verify_sessions

from .support import notice, scan

SDK = importlib.util.find_spec("mcp") is not None
BASE = "http://127.0.0.1:8787"
HEADERS = {"accept": "application/json, text/event-stream", "content-type": "application/json"}
LIST = {"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}}


class BoundaryTests(unittest.TestCase):
    def test_disconnect_cancels_work_and_keeps_credentials_out_of_app(self):
        async def run():
            entered = asyncio.Event()
            cancelled = asyncio.Event()
            incoming = asyncio.Queue()
            incoming.put_nowait({"type": "http.request", "body": b"{}", "more_body": False})
            messages, metrics = [], []

            async def handler(scope, receive, send):
                self.assertEqual(
                    dict(scope["headers"]),
                    {b"host": b"127.0.0.1:8787", b"content-type": b"application/json"},
                )
                await receive()
                entered.set()
                try:
                    await asyncio.Event().wait()
                finally:
                    cancelled.set()

            async def send(message):
                messages.append(message)

            guard = TransportGuard(
                handler,
                settings=RemoteSettings(),
                authorization=None,
                metrics=lambda _, **v: metrics.append(v),
            )
            scope = {
                "type": "http",
                "method": "POST",
                "path": "/mcp",
                "client": ("127.0.0.1", 1),
                "headers": [
                    (b"host", b"127.0.0.1:8787"),
                    (b"content-type", b"application/json"),
                    (b"authorization", b"synthetic"),
                    (b"cookie", b"synthetic"),
                ],
            }
            active = asyncio.create_task(guard(scope, incoming.get, send))
            await asyncio.wait_for(entered.wait(), 2)
            incoming.put_nowait({"type": "http.disconnect"})
            await asyncio.wait_for(active, 2)
            self.assertTrue(cancelled.is_set())
            self.assertEqual(guard.active, 0)
            self.assertEqual(messages, [])
            self.assertEqual([e["status"] for e in metrics], [499])

        asyncio.run(run())

    def test_external_binding_requires_explicit_https(self):
        default = RemoteSettings()
        self.assertEqual(default.host, "127.0.0.1")
        self.assertIn("127.0.0.1:8787", default.hosts)
        for options in (
            {"host": "0.0.0.0"},
            {"host": "0.0.0.0", "allow_network": True, "public_url": "https://career.example.org"},
            {"host": "0.0.0.0", "public_url": "https://career.example.org", "tls_proxy": True},
            {"tls_proxy": True},
            {"allowed_origins": ("https://*.example.org",)},
            {"allowed_origins": ("http://external.example.org",)},
            {"public_url": "https://career.example.org/mcp", "tls_proxy": True},
            {"concurrency": 0},
            {"timeout_seconds": float("nan")},
        ):
            with self.subTest(options=options), self.assertRaises(ValueError):
                RemoteSettings(**options)
        proxy = RemoteSettings(tls_proxy=True, public_url="https://career.example.org")
        self.assertEqual(proxy.hosts, ("career.example.org", "career.example.org:443"))

    def test_readonly_database_cannot_create_migrate_or_write(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "public-data"
            with self.assertRaises(ChironError):
                OpportunityStore(root, read_only=True)
            self.assertFalse(root.exists())
            public = OpportunityStore(root)
            current = OpportunityStore(root, read_only=True)
            with self.assertRaises(ChironError) as err:
                current.apply([scan(notice())])
            self.assertEqual(err.exception.code, "READ_ONLY")
            with current.db.transaction() as db, self.assertRaises(sqlite3.OperationalError):
                db.execute("DELETE FROM scans")
            with closing(sqlite3.connect(public.db.path)) as db:
                db.execute("PRAGMA user_version=1")
            with self.assertRaises(ChironError):
                OpportunityStore(root, read_only=True)
            with closing(sqlite3.connect(public.db.path)) as db:
                self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], 1)


@skipUnless(SDK, "Optional MCP SDK is required")
class RemoteProtocolTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def prepare(self):
        store = OpportunityStore(self.root)
        store.apply([scan(notice(title="장학 지원 모집", deadline="2026-11-30"))])
        return store.db.path

    @asynccontextmanager
    async def running(self, settings=None, **kwargs):
        import httpx

        app = create_app(self.root, settings, **kwargs)
        async with (
            app.router.lifespan_context(app),
            httpx.AsyncClient(
                base_url=BASE, transport=httpx.ASGITransport(app=app), trust_env=False
            ) as client,
        ):
            self.assertTrue(app.state.running)
            yield client
        self.assertFalse(app.state.running)

    async def test_two_sdk_clients_and_stdio_tool_parity(self):
        from mcp import ClientSession
        from mcp.client.streamable_http import streamable_http_client

        from chiron.diagnostics import public_session

        path = self.prepare()
        before = hashlib.sha256(path.read_bytes()).digest()
        async with self.running() as http:
            report = await verify_sessions(BASE + "/mcp", http)
            self.assertEqual(report["initialized_clients"], 2)
            self.assertEqual(len(report["tools"]), 7)
            self.assertEqual(report["stored_unique_opportunities"], 1)
            async with (
                streamable_http_client(BASE + "/mcp", http_client=http) as (reader, writer, _),
                ClientSession(reader, writer) as remote,
                public_session(self.root) as (local, local_protocol, _),
            ):
                handshake = await remote.initialize()
                self.assertEqual(handshake.protocolVersion, local_protocol.protocolVersion)
                self.assertEqual(
                    (await local.list_tools()).model_dump(),
                    (await remote.list_tools()).model_dump(),
                )
                from chiron.integrations.builder import BuilderAdapter

                contract = BuilderAdapter(self.root).contract()
                self.assertEqual(
                    {row["name"]: row["input_schema"] for row in contract["operations"]},
                    {tool.name: tool.inputSchema for tool in (await remote.list_tools()).tools},
                )
                for client in (local, remote):
                    for invalid in ({"limit": "1"}, {"unexpected": True}):
                        self.assertTrue((await client.call_tool("list_sources", invalid)).isError)
                args = {"keyword": "장학", "limit": 1}
                local_rows = (await local.call_tool("search_opportunities", args)).structuredContent
                remote_rows = (
                    await remote.call_tool("search_opportunities", args)
                ).structuredContent
                self.assertEqual(local_rows["items"][0]["id"], remote_rows["items"][0]["id"])
                self.assertEqual(local_rows["items"][0]["title"], "장학 지원 모집")
        self.assertEqual(hashlib.sha256(path.read_bytes()).digest(), before)
        self.assertFalse((self.root / "private.sqlite3").exists())

    async def test_lifecycle_readiness_and_recovery(self):
        async with self.running() as client:
            self.assertEqual((await client.get("/healthz")).json(), {"status": "alive"})
            waiting = await client.get("/readyz")
            self.assertEqual(
                (waiting.status_code, waiting.json()), (503, {"status": "unavailable"})
            )
            before = await client.post("/mcp", headers=HEADERS, json=LIST)
            self.assertEqual(before.status_code, 503)
            self.assertEqual(list(self.root.iterdir()), [])
            self.prepare()
            self.assertEqual((await client.get("/readyz")).json(), {"status": "ready"})
            self.assertEqual(
                (await client.post("/mcp", headers=HEADERS, json=LIST)).status_code, 200
            )
        async with self.running(readiness=lambda: False) as client:
            self.assertEqual((await client.get("/readyz")).status_code, 503)
            self.assertEqual((await client.get("/healthz")).status_code, 200)

    async def test_front_end_https_policy(self):
        import httpx

        origin = "https://career.example.org"
        settings = RemoteSettings(public_url=origin, tls_proxy=True)
        app = create_app(self.root, settings)
        async with (
            app.router.lifespan_context(app),
            httpx.AsyncClient(transport=httpx.ASGITransport(app), base_url=origin) as front,
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app, client=("192.0.2.1", 80)), base_url=origin
            ) as other,
        ):
            self.assertEqual((await front.get("/healthz")).status_code, 200)
            self.assertEqual(
                (await front.get("/healthz", headers={"host": "127.0.0.1:8787"})).status_code, 421
            )
            self.assertEqual(
                (await other.get("/healthz", headers={"x-forwarded-for": "127.0.0.1"})).status_code,
                403,
            )

        # The ASGI test checks the listener contract. Certificate negotiation is
        # tested by the actual network operator with its certificate and domain.
        certfile, keyfile = self.root / "dummy.cert", self.root / "dummy.key"
        certfile.touch()
        keyfile.touch()
        direct = create_app(
            self.root,
            RemoteSettings(
                host="0.0.0.0",
                allow_network=True,
                public_url=origin,
                certfile=certfile,
                keyfile=keyfile,
            ),
        )
        async with (
            direct.router.lifespan_context(direct),
            httpx.AsyncClient(transport=httpx.ASGITransport(direct)) as client,
        ):
            self.assertEqual((await client.get(origin + "/healthz")).status_code, 200)
            self.assertEqual(
                (
                    await client.get(
                        "http://career.example.org/healthz", headers={"x-forwarded-proto": "https"}
                    )
                ).status_code,
                403,
            )

    async def test_http_method_version_and_browser_contracts(self):
        self.prepare()
        origin = "https://viewer.example.org"
        async with self.running(RemoteSettings(allowed_origins=(origin,))) as client:
            notification = {"jsonrpc": "2.0", "method": "notifications/initialized"}
            self.assertEqual(
                (await client.post("/mcp", headers=HEADERS, json=notification)).status_code, 202
            )
            invalid_version = await client.post(
                "/mcp", headers=HEADERS | {"mcp-protocol-version": "2099-01-01"}, json=LIST
            )
            self.assertEqual(invalid_version.status_code, 400)
            self.assertEqual((await client.get("/mcp")).status_code, 405)
            self.assertEqual((await client.delete("/mcp")).status_code, 405)
            self.assertEqual(
                (await client.post("/mcp/personal", headers=HEADERS, json=LIST)).status_code, 404
            )
            self.assertEqual(
                (
                    await client.get("/.well-known/oauth-protected-resource/mcp/personal")
                ).status_code,
                404,
            )
            self.assertEqual(
                (
                    await client.get("/readyz", headers={"host": "unexpected.example.org"})
                ).status_code,
                421,
            )
            self.assertEqual(
                (
                    await client.get("/readyz", headers={"origin": "https://unlisted.example.org"})
                ).status_code,
                403,
            )
            self.assertEqual((await client.get("/readyz?extra=1")).status_code, 400)
            preflight = await client.options(
                "/mcp",
                headers={
                    "origin": origin,
                    "access-control-request-method": "POST",
                    "access-control-request-headers": "Content-Type, MCP-Protocol-Version",
                },
            )
            self.assertEqual(preflight.status_code, 204)
            self.assertEqual(preflight.headers["access-control-allow-origin"], origin)
            self.assertNotIn("access-control-allow-credentials", preflight.headers)
            self.assertEqual(
                (
                    await client.options(
                        "/mcp",
                        headers={"origin": origin, "access-control-request-method": "DELETE"},
                    )
                ).status_code,
                403,
            )
            browser = await client.post("/mcp", headers=HEADERS | {"origin": origin}, json=LIST)
            self.assertEqual(browser.status_code, 200)
            self.assertEqual(browser.headers["access-control-allow-origin"], origin)
            self.assertEqual(browser.headers["cache-control"], "no-store")

    async def test_work_budgets_and_metadata_only_metrics(self):
        events = []
        self.prepare()
        async with self.running(
            RemoteSettings(max_request_bytes=64, max_response_bytes=256),
            metrics=lambda name, **fields: events.append((name, fields)),
        ) as client:
            over = await client.post("/mcp", headers=HEADERS, content=b" " * 65)
            self.assertEqual((over.status_code, over.json()["error"]), (413, "REQUEST_LIMIT"))

            async def chunks():
                yield b" " * 50
                yield b" " * 15

            streamed = await client.post("/mcp", headers=HEADERS, content=chunks())
            self.assertEqual(streamed.status_code, 413)
            large = await client.post("/mcp", headers=HEADERS, json=LIST)
            self.assertEqual((large.status_code, large.json()["error"]), (503, "RESPONSE_LIMIT"))
            self.assertEqual((await client.get("/healthz")).status_code, 200)
        self.assertEqual([e[1]["status"] for e in events], [413, 413, 503, 200])
        self.assertTrue(
            all(
                name == "remote_http" and fields.keys() == {"status", "seconds"}
                for name, fields in events
            )
        )

    async def test_peer_rate_and_concurrent_request_recovery(self):
        now = time.monotonic()
        with patch("chiron.integrations.remote_guard.time", SimpleNamespace(monotonic=lambda: now)):
            async with self.running(RemoteSettings(requests_per_minute=2)) as client:
                for _ in range(2):
                    self.assertEqual((await client.get("/healthz")).status_code, 200)
                denied = await client.get("/healthz")
                self.assertEqual(denied.status_code, 429)
                self.assertIn("retry-after", denied.headers)

        async with self.running(RemoteSettings(concurrency=1)) as client:
            entered = asyncio.Event()
            finish = asyncio.Event()

            async def waiting():
                entered.set()
                await finish.wait()
                yield b"{}"

            first = asyncio.create_task(client.post("/mcp", headers=HEADERS, content=waiting()))
            await asyncio.wait_for(entered.wait(), 2)
            try:
                busy = await client.get("/readyz")
                self.assertEqual((busy.status_code, busy.json()["error"]), (503, "SERVER_BUSY"))
            finally:
                finish.set()
                await first
            self.assertEqual((await client.get("/healthz")).status_code, 200)

        async with self.running(RemoteSettings(timeout_seconds=0.25)) as client:

            async def delayed():
                await asyncio.Event().wait()
                yield b"{}"

            late = await client.post("/mcp", headers=HEADERS, content=delayed())
            self.assertEqual((late.status_code, late.json()["error"]), (504, "REQUEST_TIMEOUT"))
            self.assertEqual((await client.get("/healthz")).status_code, 200)

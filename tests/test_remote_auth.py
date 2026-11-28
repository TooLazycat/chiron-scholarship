import asyncio
import hashlib
import importlib.util
import io
import json
import os
import sqlite3
import time
from contextlib import closing, redirect_stderr, redirect_stdout
from unittest import skipUnless
from unittest.mock import patch

from chiron.core import ChironError
from chiron.integrations.mcp_server import PUBLIC_TOOLS, create_mcp
from chiron.integrations.remote_auth import (
    SCOPES,
    TOOL_SCOPES,
    GrantStore,
    RemoteAuth,
    RemoteAuthError,
)
from chiron.integrations.remote_auth import (
    main as grant_main,
)

from .support import WorkspaceTest

SDK = importlib.util.find_spec("mcp") is not None
ISSUER = "https://id.example.test/synthetic"
RESOURCE = "https://career.example.test/mcp/personal"
CLIENT = "test-consumer"
SHORT = {TOOL_SCOPES["get_profile"]}
FULL = set(SCOPES)


def content(result):
    # FastMCP returns the content and structured output pair for a typed tool.
    return result[1] if isinstance(result, tuple) else result


@skipUnless(SDK, "Optional MCP SDK is required")
class RequestAuthorizationTests(WorkspaceTest):
    @classmethod
    def setUpClass(cls):
        from cryptography.hazmat.primitives.asymmetric import rsa
        from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

        cls.signer = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        cls.verification_key = cls.signer.public_key().public_bytes(
            Encoding.PEM, PublicFormat.SubjectPublicKeyInfo
        )

    def setUp(self):
        super().setUp()
        self.addCleanup(patch.stopall)
        patch.dict(os.environ, {"CHIRON_FREEZE": "0"}).start()
        self.store = GrantStore(self.location)
        self.auth = self.policy()
        self.accounts = {
            who: self.chiron.memory.create_account() for who in ("A", "B", "C", "operator")
        }
        for who in ("A", "B", "C"):
            self.link(who, SHORT if who == "C" else FULL)

    def policy(self, **change):
        fields = dict(
            issuer=ISSUER,
            resource=RESOURCE,
            public_keys={"synth": self.verification_key},
            client_ids={CLIENT},
            grants=self.store,
        )
        return RemoteAuth(**(fields | change))

    def link(self, who, scopes, *, subject=None):
        self.store.bind_local(
            self.chiron.memory,
            self.accounts[who]["token"],
            issuer=ISSUER,
            resource=RESOURCE,
            subject=subject or ("fixture/" + who),
            client_id=CLIENT,
            scopes=scopes,
        )

    def header(
        self,
        who="A",
        *,
        scopes=FULL,
        changes=None,
        kid="synth",
        typ="at+jwt",
        algorithm="RS256",
        missing=(),
    ):
        import jwt

        now = int(time.time())
        claims = dict(
            iss=ISSUER,
            aud=RESOURCE,
            sub="fixture/" + who,
            client_id=CLIENT,
            jti="synthetic-nonce",
            iat=now - 5,
            exp=now + 120,
            scope=" ".join(sorted(scopes)),
        )
        claims.update(changes or {})
        for key in missing:
            claims.pop(key)
        token = jwt.encode(
            claims, self.signer, algorithm=algorithm, headers={"typ": typ, "kid": kid}
        )
        return {"authorization": "Bearer " + token}

    def test_verifier_accepts_only_configured_recipient_issuer_client_and_access_tokens(self):
        now = int(time.time())
        for header in [
            {},
            {"authorization": "Bearer " + self.accounts["A"]["token"]},
            self.header(changes={"aud": "https://other.example.test/resource"}),
            self.header(changes={"iss": "https://other.example.test"}),
            self.header(changes={"client_id": "unregistered"}),
            self.header(kid="unknown"),
            self.header(typ="JWT"),
            self.header(algorithm="PS256"),
            self.header(changes={"aud": [RESOURCE, "https://other.example.test"]}),
            self.header(changes={"exp": now - 3, "iat": now - 60}),
            self.header(changes={"nbf": now + 100}),
            self.header(changes={"exp": now + 7200}),
            self.header(missing=("sub",)),
            self.header(missing=("jti",)),
        ]:
            with self.assertRaises(RemoteAuthError) as rejected:
                self.auth.authorize(header)
            self.assertEqual(rejected.exception.status, 401)
            self.assertNotIn("fixture/", str(rejected.exception))
        header = self.header()["authorization"].encode()
        with self.assertRaises(RemoteAuthError):
            self.auth.authorize([(b"authorization", header), (b"AUTHORIZATION", header)])
        principal = self.auth.authorize(self.header(), SHORT)
        self.assertNotIn("fixture/A", repr(principal))

    def test_metadata_scope_challenges_and_local_provider_config(self):
        meta = self.auth.metadata()
        self.assertEqual(meta["resource"], RESOURCE)
        self.assertEqual(meta["authorization_servers"], [ISSUER])
        self.assertEqual(set(meta["scopes_supported"]), SCOPES)
        self.assertEqual(
            self.auth.metadata_url,
            "https://career.example.test/.well-known/oauth-protected-resource/mcp/personal",
        )
        with self.assertRaises(RemoteAuthError) as denied:
            self.auth.authorize(self.header(scopes=SHORT), [TOOL_SCOPES["save_experience"]])
        self.assertEqual(
            (denied.exception.status, denied.exception.code), (403, "INSUFFICIENT_SCOPE")
        )
        self.assertIn('error="insufficient_scope"', self.auth.challenge(denied.exception))
        self.assertIn('scope="chiron:experiences:write"', self.auth.challenge(denied.exception))
        for change in [
            {"issuer": "http://id.example.test"},
            {"resource": "https://user@career.example.test/mcp"},
            {"resource": "https://career.example.test/mcp?reply=x"},
            {"client_ids": set()},
            {"public_keys": {}},
        ]:
            with self.assertRaises(ValueError):
                self.policy(**change)

    def test_unknown_account_local_grants_operator_and_user_revocation(self):
        p = self.auth.authorize(self.header("A"))
        with self.assertRaises(RemoteAuthError) as absent:
            self.auth.authorize(self.header("operator", scopes={"chiron:admin:write"}))
        self.assertEqual((absent.exception.status, absent.exception.code), (403, "ACCESS_DENIED"))
        with self.assertRaises(ValueError):
            self.link("operator", {"chiron:admin:write"})
        with self.assertRaises(RemoteAuthError):
            self.link("B", FULL, subject="fixture/A")
        with self.assertRaises(RemoteAuthError) as unapproved:
            self.auth.authorize(self.header("C"), [TOOL_SCOPES["update_profile"]])
        self.assertEqual(unapproved.exception.code, "ACCESS_DENIED")
        restarted = self.policy(grants=GrantStore(self.location))
        with restarted.bind(restarted.authorize(self.header("A"))):
            self.assertEqual(
                restarted.require_tool("get_profile").account_id, self.accounts["A"]["account_id"]
            )
        with self.assertRaises(RemoteAuthError), restarted.bind(p):
            pass
        self.assertFalse(
            self.store.revoke_local(
                self.chiron.memory,
                self.accounts["B"]["token"],
                issuer=ISSUER,
                resource=RESOURCE,
                subject="fixture/A",
                client_id=CLIENT,
            )
        )
        with self.auth.bind(p):
            self.assertTrue(
                self.store.revoke_local(
                    self.chiron.memory,
                    self.accounts["A"]["token"],
                    issuer=ISSUER,
                    resource=RESOURCE,
                    subject="fixture/A",
                    client_id=CLIENT,
                )
            )
            with self.assertRaises(RemoteAuthError):
                self.auth.require_tool("get_profile")
        self.chiron.memory.delete_account(self.accounts["B"]["token"])
        with self.assertRaises(RemoteAuthError):
            self.auth.authorize(self.header("B"))

    def test_bindings_are_per_resource_and_client_rate_limit_is_per_subject(self):
        second = "https://second.example.test/mcp/personal"
        with self.assertRaises(RemoteAuthError) as foreign:
            self.policy(resource=second).authorize(self.header(changes={"aud": second}))
        self.assertEqual(foreign.exception.code, "ACCESS_DENIED")
        other_client = "second-consumer"
        policy = self.policy(client_ids=[CLIENT, other_client])
        self.store.bind_local(
            self.chiron.memory,
            self.accounts["A"]["token"],
            issuer=ISSUER,
            resource=RESOURCE,
            client_id=other_client,
            subject="fixture/A",
            scopes=SHORT,
        )
        a = policy.authorize(self.header())
        self.assertEqual(
            a.rate_key, policy.authorize(self.header(changes={"client_id": other_client})).rate_key
        )
        self.assertNotEqual(a.rate_key, policy.authorize(self.header("B")).rate_key)
        with (
            policy.bind(a),
            patch("chiron.integrations.remote_auth.time.time", return_value=a.expires_at),
            self.assertRaises(RemoteAuthError) as expired,
        ):
            policy.require_tool("get_profile")
        self.assertEqual(expired.exception.status, 401)

    def test_binding_store_keeps_private_bytes_and_excludes_credentials(self):
        private = self.location / "private.sqlite3"
        original = hashlib.sha256(private.read_bytes()).hexdigest()
        self.link("A", SHORT)
        self.assertEqual(hashlib.sha256(private.read_bytes()).hexdigest(), original)
        raw = self.store.path.read_bytes()
        self.assertNotIn(b"fixture/A", raw)
        self.assertNotIn(self.accounts["A"]["token"].encode(), raw)
        self.assertNotIn(self.header()["authorization"].encode(), raw)
        with patch.dict(os.environ, {"CHIRON_FREEZE": "1"}), self.assertRaises(RemoteAuthError):
            self.link("A", FULL)

    def test_three_users_thread_handoff_scope_specific_listing_and_no_id_parameters(self):
        from mcp.server.fastmcp.exceptions import ToolError

        server = create_mcp(self.chiron, remote_auth=self.auth)

        async def person(who):
            principal = self.auth.authorize(self.header(who))
            with self.auth.bind(principal):
                await asyncio.sleep(0)
                names = {t.name for t in await server.list_tools()}
                if who == "C":
                    self.assertEqual(names, {"get_profile"})
                    with self.assertRaises(ToolError):
                        await server.call_tool("update_profile", {"profile": {"major": "other"}})
                else:
                    self.assertEqual(names, set(TOOL_SCOPES))
                    await server.call_tool("update_profile", {"profile": {"major": "major-" + who}})
                await asyncio.sleep(0)
                result = content(await server.call_tool("get_profile", {}))
                return result["profile"].get("major")

        async def exercise():
            self.assertEqual(
                await asyncio.gather(*(person(who) for who in ("A", "B", "C"))),
                ["major-A", "major-B", None],
            )
            with self.auth.bind(self.auth.authorize(self.header())):
                with self.assertRaisesRegex(ToolError, "INVALID_TOOL_ARGUMENTS"):
                    await server.call_tool(
                        "get_profile", {"user_id": self.accounts["B"]["account_id"]}
                    )
                with self.assertRaises(ToolError) as error:
                    await server.call_tool("update_profile", {"profile": "synthetic-private-input"})
                self.assertNotIn("synthetic-private-input", str(error.exception))
            with self.assertRaises(RemoteAuthError):
                await server.list_tools()

        asyncio.run(exercise())

    def test_stateless_private_http_sdk_two_accounts_challenges_and_discovery(self):
        from contextlib import asynccontextmanager
        from datetime import timedelta

        import httpx
        from mcp import ClientSession
        from mcp.client.streamable_http import streamable_http_client

        from chiron.integrations.remote_mcp import create_app
        from chiron.integrations.remote_settings import RemoteSettings

        origin = "https://career.example.test"
        app = create_app(
            self.location,
            RemoteSettings(public_url=origin, tls_proxy=True),
            authorization=self.auth,
        )

        @asynccontextmanager
        async def session(who):
            async with (
                httpx.AsyncClient(
                    transport=httpx.ASGITransport(app), headers=self.header(who), trust_env=False
                ) as http,
                streamable_http_client(RESOURCE, http_client=http, terminate_on_close=False) as (
                    reader,
                    writer,
                    _,
                ),
                ClientSession(reader, writer, read_timeout_seconds=timedelta(seconds=8)) as client,
            ):
                await client.initialize()
                yield client

        async def exercise():
            payload = {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "tools/call",
                "params": {
                    "name": "update_profile",
                    "arguments": {"profile": {"major": "blocked"}},
                },
            }
            async with (
                app.router.lifespan_context(app),
                httpx.AsyncClient(
                    transport=httpx.ASGITransport(app), base_url=origin, trust_env=False
                ) as raw,
            ):
                metadata = await raw.get(self.auth.metadata_url)
                self.assertEqual(metadata.status_code, 200)
                self.assertEqual(metadata.json(), self.auth.metadata())
                denied = await raw.post(RESOURCE, json=payload)
                self.assertEqual(denied.status_code, 401)
                self.assertIn(self.auth.metadata_url, denied.headers["www-authenticate"])
                limited = await raw.post(
                    RESOURCE, headers=self.header("C", scopes=SHORT), json=payload
                )
                self.assertEqual(limited.status_code, 403)
                operator = await raw.post(
                    RESOURCE,
                    headers=self.header("operator", scopes={"chiron:admin:write"}),
                    json=payload,
                )
                self.assertEqual(operator.status_code, 403)
                async with session("A") as a, session("B") as b:
                    updates = await asyncio.gather(
                        a.call_tool("update_profile", {"profile": {"major": "synthetic-A"}}),
                        b.call_tool("update_profile", {"profile": {"major": "synthetic-B"}}),
                    )
                    self.assertTrue(all(not v.isError for v in updates))
                    stored = await a.call_tool(
                        "save_experience",
                        {"experience": {"title": "A-only", "action": "local prototype"}},
                    )
                    self.assertFalse(stored.isError)
                    foreign = await b.call_tool(
                        "save_experience",
                        {
                            "experience": {"title": "changed", "action": "edited"},
                            "experience_id": stored.structuredContent["id"],
                        },
                    )
                    self.assertTrue(foreign.isError)
                    first, second = await asyncio.gather(
                        a.call_tool("get_profile", {}), b.call_tool("get_profile", {})
                    )
                    self.assertEqual(first.structuredContent["profile"]["major"], "synthetic-A")
                    self.assertEqual(second.structuredContent["profile"]["major"], "synthetic-B")
                    self.assertEqual(set(first.structuredContent), {"profile"})
                    self.assertEqual(set(second.structuredContent), {"profile"})
                    a_exp, b_exp = await asyncio.gather(
                        a.call_tool("list_experiences", {}), b.call_tool("list_experiences", {})
                    )
                    self.assertEqual(len(a_exp.structuredContent["experiences"]), 1)
                    self.assertEqual(b_exp.structuredContent["experiences"], [])
                async with session("C") as c:
                    viewed = await c.list_tools()
                    self.assertEqual([tool.name for tool in viewed.tools], ["get_profile"])
                with patch.dict(os.environ, {"CHIRON_FREEZE": "1"}):
                    frozen = await raw.post(RESOURCE, headers=self.header("A"), json=payload)
                    self.assertEqual(frozen.status_code, 403)
                    self.assertEqual(frozen.json()["error"], "FROZEN")

        asyncio.run(exercise())

    def test_same_subject_http_quota_across_peer_addresses(self):
        import httpx

        from chiron.integrations.remote_mcp import create_app
        from chiron.integrations.remote_settings import RemoteSettings

        origin = "https://career.example.test"
        app = create_app(
            self.location,
            RemoteSettings(public_url=origin, tls_proxy=True, user_requests_per_minute=2),
            authorization=self.auth,
        )

        async def ping(who, ip):
            headers = self.header(who) | {
                "accept": "application/json, text/event-stream",
                "mcp-protocol-version": "2025-11-25",
            }
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app, client=(ip, 1234)),
                headers=headers,
                trust_env=False,
            ) as client:
                return (
                    await client.post(RESOURCE, json={"jsonrpc": "2.0", "id": 1, "method": "ping"})
                ).status_code

        async def exercise():
            async with app.router.lifespan_context(app):
                codes = [
                    await ping("A", "127.0.0.1"),
                    await ping("A", "127.0.0.2"),
                    await ping("A", "127.0.0.3"),
                    await ping("B", "127.0.0.1"),
                ]
                self.assertEqual(codes, [200, 200, 429, 200])

        asyncio.run(exercise())

    def test_foreign_experience_frozen_remote_mutation_and_local_token_separation(self):
        from mcp.server.fastmcp.exceptions import ToolError

        server = create_mcp(self.chiron, remote_auth=self.auth)
        a = self.auth.authorize(self.header("A"))
        b = self.auth.authorize(self.header("B"))

        async def exercise():
            with self.auth.bind(a):
                own = content(
                    await server.call_tool(
                        "save_experience",
                        {"experience": {"title": "A only", "action": "created a prototype"}},
                    )
                )
            with self.auth.bind(b):
                with self.assertRaisesRegex(ToolError, "NOT_FOUND"):
                    await server.call_tool(
                        "save_experience",
                        {
                            "experience": {"title": "changed", "action": "edited"},
                            "experience_id": own["id"],
                        },
                    )
                self.assertFalse(
                    content(await server.call_tool("list_experiences", {}))["experiences"]
                )
            with self.auth.bind(a), patch.dict(os.environ, {"CHIRON_FREEZE": "1"}):
                self.assertNotIn("save_experience", {t.name for t in await server.list_tools()})
                with self.assertRaisesRegex(ToolError, "FROZEN"):
                    await server.call_tool("save_experience", {"experience": {"title": "new"}})
                self.assertEqual(
                    content(await server.call_tool("list_experiences", {}))["experiences"][0][
                        "title"
                    ],
                    "A only",
                )
            public = create_mcp(
                self.chiron, collection=True, http_settings={"stateless_http": True}
            )
            self.assertEqual({t.name for t in await public.list_tools()}, PUBLIC_TOOLS)

        asyncio.run(exercise())
        with self.assertRaises(ChironError):
            create_mcp(
                self.chiron, self.accounts["A"]["token"], http_settings={"stateless_http": True}
            )
        with self.assertRaises(ChironError):
            create_mcp(self.chiron, self.header()["authorization"].removeprefix("Bearer "))


class PublicStateTests(WorkspaceTest):
    def test_local_operator_cli_files_stdin_and_safe_output(self):
        token = self.location / "owner.secret"
        account = self.chiron.memory.create_account(token_file=token)
        subject = self.location / "subject.txt"
        subject.write_text("artificial-provider-subject", encoding="utf-8")
        common = [
            "--data-dir",
            str(self.location),
            "--issuer",
            ISSUER,
            "--resource",
            RESOURCE,
            "--client-id",
            CLIENT,
            "--token-file",
            str(token),
        ]

        def invoke(*args):
            out, err = io.StringIO(), io.StringIO()
            with redirect_stdout(out), redirect_stderr(err):
                code = grant_main(list(args))
            data = out.getvalue() or err.getvalue()
            self.assertNotIn(token.read_text().strip(), data)
            self.assertNotIn(subject.read_text(), data)
            return code, json.loads(data)

        self.assertEqual(
            invoke(
                "link", *common, "--scope", "chiron:profile:read", "--subject-file", str(subject)
            ),
            (0, {"ok": True, "status": "linked"}),
        )
        with patch("sys.stdin", io.StringIO(subject.read_text() + "\n")):
            self.assertEqual(invoke("revoke", *common), (0, {"ok": True, "status": "revoked"}))
        self.assertEqual(invoke("link", *common, "--subject-file", str(subject))[0], 1)
        self.assertEqual(
            invoke(
                "link", *common, "--scope", "chiron:profile:read", "--subject-file", str(subject)
            )[0],
            0,
        )
        self.chiron.memory.delete_account(token.read_text().strip())
        with closing(sqlite3.connect(self.location / "remote_grants.sqlite3")) as conn:
            self.assertEqual(
                conn.execute(
                    "SELECT count(*) FROM grants WHERE account_id=?", (account["account_id"],)
                ).fetchone()[0],
                0,
            )

    def test_existing_only_and_freeze_prevent_remote_bootstrap_or_migration(self):
        from chiron import infrastructure
        from chiron.career_memory import CareerMemory
        from chiron.infrastructure import Database

        fresh = self.location / "fresh"
        with patch.dict(os.environ, {"CHIRON_FREEZE": "1"}):
            with self.assertRaises(ChironError):
                Database(fresh, "private")
            with self.assertRaises(ChironError):
                CareerMemory(fresh, existing_only=True)
            self.assertFalse(fresh.exists())
            # Existing local-only test clients may explicitly create a first private account.
            CareerMemory(fresh).create_account()
        existing = CareerMemory(fresh, existing_only=True)
        db = fresh / "private.sqlite3"
        with closing(sqlite3.connect(db)) as connection:
            connection.execute("PRAGMA user_version=777")
        before = hashlib.sha256(db.read_bytes()).hexdigest()
        with self.assertRaises(ChironError):
            CareerMemory(fresh, existing_only=True)
        self.assertEqual(hashlib.sha256(db.read_bytes()).hexdigest(), before)
        db.unlink()
        with self.assertRaises(ChironError):
            existing.read("x" * 43)
        self.assertFalse(db.exists())
        # Enabling freeze while an ordinary private schema change is in flight must
        # roll it back. A new local account bootstrap must start in the chosen mode.
        db.touch()
        apply = infrastructure._apply_script

        def change_during_review(connection, migration):
            apply(connection, migration)
            os.environ["CHIRON_FREEZE"] = "1"

        with (
            patch.dict(os.environ, {"CHIRON_FREEZE": "0"}),
            patch.object(infrastructure, "_apply_script", side_effect=change_during_review),
            self.assertRaises(ChironError) as guarded,
        ):
            Database(fresh, "private")
        self.assertEqual(guarded.exception.code, "FROZEN")
        with closing(sqlite3.connect(db)) as connection:
            self.assertEqual(connection.execute("PRAGMA user_version").fetchone()[0], 0)
            self.assertIsNone(
                connection.execute("SELECT name FROM sqlite_schema LIMIT 1").fetchone()
            )

    def test_remote_private_write_rolls_back_at_request_deadline(self):
        from chiron.career_memory import CareerMemory
        from chiron.infrastructure import read_deadline

        self.chiron.memory.create_account()
        remote = CareerMemory(self.location, existing_only=True)
        with (
            patch("chiron.infrastructure.time.monotonic", return_value=3) as clock,
            read_deadline(4),
            self.assertRaises(ChironError) as timeout,
            remote.db.transaction(write=True) as conn,
        ):
            conn.execute(
                "INSERT INTO accounts VALUES(?,?)", ("deadline-fixture", "synthetic-digest")
            )
            clock.return_value = 5
        self.assertEqual(timeout.exception.code, "REQUEST_TIMEOUT")
        with remote.db.transaction() as conn:
            self.assertFalse(
                conn.execute("SELECT 1 FROM accounts WHERE id='deadline-fixture'").fetchone()
            )

    def test_constructing_optional_grant_store_does_not_create_private_schema(self):
        store = GrantStore(self.location)
        self.assertFalse(store.path.exists())
        self.assertFalse((self.location / "private.sqlite3").exists())
        with self.assertRaises(RemoteAuthError):
            store.resolve("0" * 64, frozenset(), set())
        self.assertFalse(store.path.exists())
        self.assertFalse((self.location / "private.sqlite3").exists())

import asyncio
import importlib.util
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
from contextlib import asynccontextmanager, closing
from pathlib import Path, PurePosixPath, PureWindowsPath
from unittest import TestCase, skipUnless
from unittest.mock import patch

from chiron import __version__
from chiron.cli import execute, parser
from chiron.core import ChironError
from chiron.diagnostics import _notice_evidence, _server_command, doctor, probe_stdio
from chiron.integrations.mcp_server import PUBLIC_TOOLS
from chiron.platform_runtime import data_directory, platform_directory
from chiron.service import Chiron

from .support import LATER, WorkspaceTest, notice, scan, source

ROOT = Path(__file__).resolve().parents[1]
SDK = importlib.util.find_spec("mcp") is not None


class PlatformPaths(TestCase):
    def test_locations_and_absolute_precedence(self):
        posix = PurePosixPath("/users/테스트")
        self.assertEqual(
            platform_directory("darwin", posix, {}), posix / "Library/Application Support/CHIRON"
        )
        self.assertEqual(platform_directory("linux", posix, {}), posix / ".local/share/chiron")
        self.assertEqual(
            platform_directory("linux", posix, {"XDG_DATA_HOME": "relative"}),
            posix / ".local/share/chiron",
        )
        self.assertEqual(
            platform_directory("linux", posix, {"XDG_DATA_HOME": "/tmp/새 경로"}),
            PurePosixPath("/tmp/새 경로/chiron"),
        )
        windows = PureWindowsPath(r"C:\Users\합성 사용자")
        self.assertEqual(
            platform_directory("win32", windows, {}), windows / "AppData" / "Local" / "CHIRON"
        )
        self.assertEqual(
            platform_directory("win32", windows, {"LOCALAPPDATA": r"D:\Local Data"}),
            PureWindowsPath(r"D:\Local Data\CHIRON"),
        )
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            with patch.dict(os.environ, {"CHIRON_DATA_DIR": str(root / "from env")}):
                self.assertEqual(data_directory(), root / "from env")
                self.assertEqual(data_directory(root / "explicit"), root / "explicit")
            self.assertEqual(list(root.iterdir()), [])

    def test_diagnostics_do_not_create_or_repair_user_databases(self):
        with tempfile.TemporaryDirectory(prefix="chiron-테스트-") as temp:
            directory = Path(temp) / "공용"
            self.assertEqual(doctor(directory)["checks"]["public_database"]["code"], "DB_MISSING")
            self.assertFalse(directory.exists())
            directory.mkdir()
            path = directory / "public.sqlite3"
            with closing(sqlite3.connect(path)) as connection:
                connection.execute("CREATE TABLE unrelated(id INTEGER)")
            before = path.read_bytes()
            report = doctor(directory, probe=True)
            self.assertFalse(report["ok"])
            self.assertEqual(report["checks"]["public_database"]["code"], "DB_IDENTITY")
            self.assertEqual(path.read_bytes(), before)
            self.assertFalse((directory / "private.sqlite3").exists())

    def test_cold_search_stays_empty_and_explicit_sample_preserves_existing_store(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / "공고"
            with patch.dict(os.environ, {"CHIRON_DATA_DIR": str(root)}):
                cold = execute(parser().parse_args(["search", "--limit", "1"]))
                self.assertEqual(cold["items"], [])
                prepared = execute(parser().parse_args(["init-sample"]))
                self.assertFalse(prepared["created"])
                self.assertEqual(prepared["stored_unique_opportunities"], 0)
            self.assertFalse((root / "private.sqlite3").exists())

    def test_frozen_sample_command_leaves_fresh_location_absent(self):
        from chiron.core import ChironError

        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / "동결"
            options = parser().parse_args(["init-sample", "--data-dir", str(root)])
            with (
                patch.dict(os.environ, {"CHIRON_FREEZE": "1"}),
                self.assertRaises(ChironError) as caught,
            ):
                execute(options)
            self.assertEqual(caught.exception.code, "FROZEN")
            self.assertFalse(root.exists())


class PublicCitation(WorkspaceTest):
    def test_matching_ids_alone_do_not_verify_a_notice_or_its_source(self):
        self.store.apply([scan(notice(title="장학 지원"))])
        item = self.store.search(keyword="장학")["items"][0]
        detail = self.store.get(item["id"], history=True)
        proof = {"id": item["id"], "evidence": detail["evidence"]}
        wrong = notice("other").url
        with self.assertRaises(ChironError) as caught:
            _notice_evidence(item | {"canonical_url": wrong}, detail, proof, detail)
        self.assertEqual(caught.exception.code, "MCP_DATA")
        detail["evidence"]["title"]["url"] = wrong
        with self.assertRaises(ChironError) as caught:
            _notice_evidence(item, detail, proof, detail)
        self.assertEqual(caught.exception.code, "MCP_EVIDENCE")


@skipUnless(SDK, "Install the optional MCP SDK for subprocess protocol checks")
class PlatformProtocol(WorkspaceTest):
    @staticmethod
    def _command(location, *, personal=False):
        exe, args, route = _server_command()
        env = {
            "CHIRON_DATA_DIR": str(location),
            "PYTHONDONTWRITEBYTECODE": "1",
            "PYTHONIOENCODING": "utf-8",
        }
        if route == "source_module":
            env["PYTHONPATH"] = str(ROOT / "src")
        if personal:
            args = [*args, "--personal"]
        return exe, args, env

    def test_public_probe_on_fresh_seed_and_independent_working_directories(self):
        env = os.environ.copy()
        target = self.location / "공통 데이터"
        env.update(
            CHIRON_DATA_DIR=str(target), PYTHONDONTWRITEBYTECODE="1", PYTHONIOENCODING="ascii"
        )
        with tempfile.TemporaryDirectory() as other:
            prepared = subprocess.run(
                [sys.executable, str(ROOT / "run_chiron.py"), "init-sample"],
                cwd=other,
                env=env,
                capture_output=True,
                check=True,
            )
            self.assertEqual(json.loads(prepared.stdout)["stored_unique_opportunities"], 218)
            result = subprocess.run(
                [sys.executable, str(ROOT / "run_chiron.py"), "doctor", "--json", "--probe"],
                cwd=other,
                env=env,
                capture_output=True,
                check=True,
                timeout=55,
            )
        report = json.loads(result.stdout.decode("utf-8"))
        self.assertEqual(result.stderr, b"")
        self.assertTrue(report["ok"])
        self.assertEqual(report["data_dir"], str(target))
        self.assertEqual(set(report["probe"]["called_tools"]), PUBLIC_TOOLS)
        self.assertEqual(report["probe"]["initialized_sessions"], 2)
        self.assertTrue(report["probe"]["same_notice_after_reconnect"])
        self.assertGreater(report["probe"]["unicode_matches_in_first_page"], 0)
        citation = report["probe"]["notice_verification"]
        self.assertTrue(citation["canonical_url_matches"])
        self.assertTrue(citation["title_evidence_matches_history"])
        self.assertFalse(citation["checked_live"])
        self.assertEqual(report["probe"]["verification_level"], "L2")
        self.assertFalse((target / "private.sqlite3").exists())

    def test_empty_store_probe_marks_unexercised_record_lookups(self):
        report = asyncio.run(probe_stdio(self.location))
        self.assertTrue(report["ok"])
        self.assertEqual(report["status"], "partial_empty_data")
        self.assertEqual(
            set(report["called_tools"]), {"search_opportunities", "list_sources", "get_coverage"}
        )
        self.assertEqual(len(report["skipped_no_records"]), 4)
        self.assertFalse((self.location / "private.sqlite3").exists())

    def test_nonempty_store_without_scholarship_reports_fallback_as_partial(self):
        self.store.apply([scan(notice(title="인턴 모집"))])
        report = asyncio.run(probe_stdio(self.location))
        self.assertTrue(report["ok"])
        self.assertEqual(report["status"], "partial_no_scholarship")
        self.assertEqual(set(report["called_tools"]), PUBLIC_TOOLS)
        self.assertEqual(report["unicode_matches_in_first_page"], 0)
        self.assertEqual(report["notice_verification"]["opportunity_id"], notice().key)
        self.assertFalse((self.location / "private.sqlite3").exists())

    def test_unicode_probe_checks_the_matching_observation_of_a_shared_notice(self):
        self.store.apply(
            [
                scan(notice(title="장학 지원"), publisher=source("first")),
                scan(notice(title="재정 지원"), publisher=source("other"), observed=LATER),
            ]
        )
        self.assertEqual(self.store.search(keyword="장학")["items"][0]["title"], "재정 지원")
        report = asyncio.run(probe_stdio(self.location))
        self.assertEqual(report["status"], "passed")
        self.assertEqual(report["unicode_matches_in_first_page"], 1)

    def test_raw_server_stdout_contains_only_utf8_jsonrpc_and_ignores_personal_env(self):
        self.store.apply([scan(notice())])

        async def run():
            command, args, extra = self._command(self.location)
            env = os.environ.copy() | extra | {"CHIRON_TOKEN": "invalid-but-public-session"}
            proc = await asyncio.create_subprocess_exec(
                command,
                *args,
                cwd=self.location,
                env=env,
                stdout=asyncio.subprocess.PIPE,
                stdin=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )

            def send(value):
                proc.stdin.write((json.dumps(value, ensure_ascii=False) + "\n").encode())

            try:
                async with asyncio.timeout(20):
                    send(
                        {
                            "jsonrpc": "2.0",
                            "id": 1,
                            "method": "initialize",
                            "params": {
                                "protocolVersion": "2025-11-25",
                                "capabilities": {},
                                "clientInfo": {"name": "합성 클라이언트", "version": "1"},
                            },
                        }
                    )
                    await proc.stdin.drain()
                    first = json.loads((await proc.stdout.readline()).decode("utf-8"))
                    self.assertEqual(
                        (first["jsonrpc"], first["id"], first["result"]["serverInfo"]["name"]),
                        ("2.0", 1, "chiron-mcp"),
                    )
                    self.assertEqual(first["result"]["serverInfo"]["version"], __version__)
                    send({"jsonrpc": "2.0", "method": "notifications/initialized"})
                    send({"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}})
                    await proc.stdin.drain()
                    tools = json.loads((await proc.stdout.readline()).decode("utf-8"))
                    self.assertEqual({t["name"] for t in tools["result"]["tools"]}, PUBLIC_TOOLS)
                    proc.stdin.close()
                    for line in (await proc.stdout.read()).splitlines():
                        self.assertEqual(json.loads(line.decode("utf-8"))["jsonrpc"], "2.0")
                    self.assertEqual(await proc.wait(), 0)
            finally:
                if proc.returncode is None:
                    proc.kill()
                    await proc.wait()

        asyncio.run(run())
        self.assertFalse((self.location / "private.sqlite3").exists())

    def test_two_private_clients_conflict_persist_and_isolate_synthetic_accounts(self):
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client

        root = self.location / "합성 사용자"
        backend = Chiron(root)
        owner = backend.memory.create_account()["token"]
        guest = backend.memory.create_account()["token"]
        backend.memory.put_profile(guest, {"major": "별도 계정"})

        def token_file(label, value):
            path = self.location / (label + ".txt")
            path.write_text(value, encoding="utf-8-sig")
            return path

        owner_file, guest_file = token_file("세션1", owner), token_file("세션2", guest)

        @asynccontextmanager
        async def session(path):
            exe, args, env = self._command(root, personal=True)
            params = StdioServerParameters(
                command=exe,
                args=args,
                env=env | {"CHIRON_TOKEN_FILE": str(path)},
                cwd=self.location,
            )
            with tempfile.TemporaryFile(mode="w+", encoding="utf-8") as errors:
                async with (
                    stdio_client(params, errlog=errors) as (reader, writer),
                    ClientSession(reader, writer) as client,
                ):
                    await client.initialize()
                    yield client

        async def scenario():
            async with asyncio.timeout(35):
                async with session(owner_file) as first, session(owner_file) as second:
                    tools = {t.name for t in (await first.list_tools()).tools}
                    self.assertIn("update_profile", tools)
                    self.assertTrue(tools >= PUBLIC_TOOLS)
                    writes = await asyncio.gather(
                        first.call_tool(
                            "update_profile", {"profile": {"major": "전력"}, "expected_version": 0}
                        ),
                        second.call_tool(
                            "update_profile", {"profile": {"major": "제어"}, "expected_version": 0}
                        ),
                    )
                    self.assertEqual(sorted(result.isError for result in writes), [False, True])
                    winner = next(r.structuredContent["major"] for r in writes if not r.isError)
                    created = (
                        await first.call_tool(
                            "save_experience",
                            {"experience": {"title": "합성 실습", "action": "관측"}},
                        )
                    ).structuredContent
                    edits = await asyncio.gather(
                        *(
                            client.call_tool(
                                "save_experience",
                                {
                                    "experience_id": created["id"],
                                    "expected_version": created["version"],
                                    "experience": {"title": "합성 실습", "action": action},
                                },
                            )
                            for client, action in ((first, "측정"), (second, "모의실험"))
                        )
                    )
                    self.assertEqual(sorted(result.isError for result in edits), [False, True])
                    saved = next(result.structuredContent for result in edits if not result.isError)
                async with session(owner_file) as owner_again, session(guest_file) as other:
                    mine = (await owner_again.call_tool("get_profile", {})).structuredContent
                    theirs = (await other.call_tool("get_profile", {})).structuredContent
                    self.assertEqual(
                        (mine["profile"]["major"], mine["profile"]["version"]), (winner, 1)
                    )
                    self.assertEqual(mine["experiences"], [saved])
                    self.assertEqual(theirs["profile"]["major"], "별도 계정")
                    self.assertEqual(theirs["experiences"], [])
                    wrong_account = await other.call_tool(
                        "save_experience",
                        {
                            "experience_id": created["id"],
                            "expected_version": saved["version"],
                            "experience": {"title": "분리된 계정", "action": "관측"},
                        },
                    )
                    self.assertTrue(wrong_account.isError)

        asyncio.run(scenario())

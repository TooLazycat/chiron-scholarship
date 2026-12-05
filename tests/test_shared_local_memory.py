import asyncio
import importlib.util
import json
import sqlite3
import sys
import tomllib
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import skipUnless

from chiron.career_memory import CareerMemory
from chiron.core import ChironError, digest
from chiron.infrastructure import KINDS, MIGRATIONS, Database, installed_schema_version
from chiron.local_memory import (
    apply_profile_file,
    apply_work_state_files,
    client_config,
    export_local_files,
    verify_local_files,
)
from chiron.operations import backup, migrate_personal, restore_backup, verify_backup
from chiron.scholarship_demo import FINANCIAL, PROFILE, seed_scholarship_demo

from .support import WorkspaceTest

ROOT = Path(__file__).resolve().parents[1]


class SharedMemoryFixture(WorkspaceTest):
    def setUp(self):
        super().setUp()
        self.owner = self.chiron.memory.create_account()["token"]

    def _grant(self, client, permission):
        path = self.location / f"{client}.token"
        self.chiron.memory.grant_client(self.owner, client, permission, path)
        return path, path.read_text().strip()


class SharedMemoryTests(SharedMemoryFixture):
    def test_simultaneous_writes_have_one_winner_and_no_overwrite(self):
        _, first = self._grant("codex", "read_write")
        _, second = self._grant("claude", "read_write")

        def put(pair):
            token, name = pair
            try:
                return self.chiron.memory.put_work_state(
                    token,
                    "current",
                    {"task": name, "status": "in_progress"},
                    expected_version=0,
                )["version"]
            except ChironError as error:
                return error.code

        with ThreadPoolExecutor(max_workers=2) as pool:
            outcomes = list(pool.map(put, [(first, "자료 비교"), (second, "초안 점검")]))
        self.assertCountEqual(outcomes, [1, "VERSION_CONFLICT"])
        self.assertEqual(
            self.chiron.memory.work_state(first), CareerMemory(self.location).work_state(second)
        )
        self.assertEqual(len(self.chiron.memory.export(self.owner)["work_state_versions"]), 1)

    def test_scopes_revocation_and_other_owner_are_enforced_in_storage(self):
        _, write = self._grant("codex", "read_write")
        _, read = self._grant("gemini", "read_only")
        other = self.chiron.memory.create_account()["token"]
        with self.assertRaisesRegex(ChironError, "current revision"):
            self.chiron.memory.put_profile(write, PROFILE)
        self.chiron.memory.put_profile(write, PROFILE, 0)
        with self.assertRaisesRegex(ChironError, "stored revision"):
            self.chiron.memory.put_profile(write, PROFILE, 0)
        self.assertEqual(self.chiron.memory.read(read)["profile"]["major"], PROFILE["major"])
        self.assertEqual(self.chiron.memory.read(other)["profile"], {"version": 0})
        for operation in (
            lambda: self.chiron.memory.put_profile(read, PROFILE),
            lambda: self.chiron.memory.put_work_state(
                read, "current", {"task": "오류", "status": "planned"}, expected_version=0
            ),
            lambda: self.chiron.memory.export(write),
        ):
            with self.assertRaisesRegex(ChironError, "permission"):
                operation()
        self.chiron.memory.revoke_client(self.owner, "gemini")
        with self.assertRaisesRegex(ChironError, "session token"):
            self.chiron.memory.read(read)
        self.assertNotIn(write.encode(), self.chiron.memory.db.path.read_bytes())

    def test_setup_panels_pin_the_same_path_and_only_show_grant_filename(self):
        for client in ("codex", "claude", "claude-desktop", "gemini", "antigravity"):
            path, secret = self._grant(client, "read_only")
            result = client_config(self.chiron.memory, client, path)
            self.assertNotIn(secret, json.dumps(result))
            config = (
                tomllib.loads(result["toml"])["mcp_servers"]
                if "toml" in result
                else result["config"]["mcpServers"]
            )
            entry = config["chiron-personal"]
            self.assertIn(str(self.location.resolve()), entry["args"])
            self.assertIn("--personal", entry["args"])
            self.assertEqual(entry["env"], {"CHIRON_TOKEN_FILE": str(path.absolute())})
        with self.assertRaisesRegex(ChironError, "own scoped credential"):
            client_config(self.chiron.memory, "codex", path)

    def test_exports_detect_edits_and_restore_verified_backup_independently(self):
        self.chiron.memory.put_financial_context(
            self.owner,
            FINANCIAL,
            expected_version=0,
            confirmed=True,
            profile_patch=PROFILE,
        )
        self.chiron.memory.put_work_state(
            self.owner,
            "current",
            {"task": "서류 정리", "status": "planned", "handoff": "재학증명서 확인"},
            expected_version=0,
        )
        report = export_local_files(self.chiron.memory, self.owner)
        bundle = Path(report["bundle"])
        self.assertTrue(verify_local_files(bundle)["ok"])
        self.assertIn("재학증명서", (bundle / "state/HANDOFF.md").read_text(encoding="utf-8"))
        path = bundle / "memory/PROFILE.json"
        payload = json.loads(path.read_bytes())
        self.assertNotIn("financial_context", payload["profile"])
        payload["profile"]["year"] = 4
        path.write_text(json.dumps(payload), encoding="utf-8")
        self.assertEqual(verify_local_files(bundle)["changed_files"], ["memory/PROFILE.json"])
        apply_profile_file(self.chiron.memory, self.owner, path, confirmed=True)
        with self.assertRaisesRegex(ChironError, "stored revision"):
            apply_profile_file(self.chiron.memory, self.owner, path, confirmed=True)
        (bundle / "state/HANDOFF.md").write_text("# 인수인계\n\n신청 링크 확인", encoding="utf-8")
        updated = apply_work_state_files(self.chiron.memory, self.owner, bundle, confirmed=True)
        self.assertEqual(updated["handoff"], "신청 링크 확인")
        self.assertEqual(updated["version"], 2)
        with self.assertRaisesRegex(ChironError, "stored revision"):
            apply_work_state_files(self.chiron.memory, self.owner, bundle, confirmed=True)
        with TemporaryDirectory() as folder:
            target = Path(folder) / "verified"
            backup(self.location, target, include_personal=True)
            self.assertTrue(verify_backup(target)["includes_personal"])
            transferred = Path(folder) / "another-device"
            restore_backup(target, transferred)
            restored = CareerMemory(transferred)
            self.assertEqual(restored.work_state(self.owner)["task"], "서류 정리")
            self.assertEqual(restored.read(self.owner)["profile"]["year"], 4)
            with self.assertRaises(FileExistsError):
                restore_backup(target, transferred)
            with (target / "private.sqlite3").open("ab") as stream:
                stream.write(b"modified")
            with self.assertRaisesRegex(ChironError, "differs from the saved snapshot"):
                verify_backup(target)

    def test_handoff_import_removes_only_the_exported_heading_for_lf_and_crlf(self):
        memory = self.chiron.memory
        memory.put_work_state(
            self.owner, "current", {"task": "서류 확인", "status": "planned"}, expected_version=0
        )
        body = "# 인수인계\n\n첫째  항목\r\n둘째 항목"
        for header, expected in (
            ("# 인수인계\n\n", body),
            ("# 인수인계\r\n\r\n", body),
            ("# 인수인계\r\n", "# 인수인계\r\n" + body),
        ):
            with self.subTest(header=header):
                bundle = Path(export_local_files(memory, self.owner)["bundle"])
                (bundle / "state/HANDOFF.md").write_bytes((header + body).encode("utf-8"))
                updated = apply_work_state_files(memory, self.owner, bundle, confirmed=True)
                self.assertEqual(updated["handoff"], expected)
                self.assertEqual(memory.work_state(self.owner)["handoff"], expected)

    def test_original_private_schema_migrates_in_place(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            Database(root, "public")
            private = root / "private.sqlite3"
            token = "A" * 43
            with closing(sqlite3.connect(private)) as connection, connection:
                connection.executescript((MIGRATIONS / "private_001.sql").read_text())
                connection.execute(f"PRAGMA application_id = {KINDS['private']}")
                connection.execute("PRAGMA user_version = 1")
                connection.execute("INSERT INTO accounts VALUES ('legacy', ?)", (digest(token),))
                connection.execute("INSERT INTO profiles VALUES ('legacy',1,'{\"year\":2}')")
            original = private.read_bytes()
            with self.assertRaisesRegex(ChironError, "local-migrate"):
                CareerMemory(root)
            self.assertEqual(private.read_bytes(), original)
            report = migrate_personal(root, root / "before-upgrade")
            self.assertEqual(report["private_schema_version"], installed_schema_version("private"))
            with closing(sqlite3.connect(root / "before-upgrade/private.sqlite3")) as saved:
                self.assertEqual(saved.execute("PRAGMA user_version").fetchone()[0], 1)
                self.assertEqual(
                    saved.execute("SELECT fields FROM profiles").fetchone()[0], '{"year":2}'
                )
            self.assertEqual(CareerMemory(root).read(token)["profile"], {"version": 1, "year": 2})
            with Database(root, "private").transaction() as connection:
                self.assertEqual(
                    connection.execute("SELECT count(*) FROM work_states").fetchone()[0], 0
                )
                self.assertEqual(
                    connection.execute("SELECT fields FROM profiles").fetchone()[0], '{"year":2}'
                )


@skipUnless(importlib.util.find_spec("mcp"), "Optional MCP SDK is required")
class SharedClientProtocolTests(SharedMemoryFixture):
    def test_native_stdio_sessions_share_state_memory_and_application_context(self):
        from contextlib import AsyncExitStack

        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client

        keys = seed_scholarship_demo(self.chiron, clock=datetime.now(UTC))
        first, _ = self._grant("codex", "read_write")
        second, _ = self._grant("claude", "read_write")
        third, _ = self._grant("gemini", "read_only")

        async def connect(stack, token_path):
            params = StdioServerParameters(
                command=sys.executable,
                cwd=str(ROOT),
                args=[
                    str(ROOT / "run_chiron.py"),
                    "--data-dir",
                    str(self.location),
                    "mcp",
                    "--personal",
                    "--collection",
                ],
                env={"CHIRON_TOKEN_FILE": str(token_path)},
            )
            channel = await stack.enter_async_context(stdio_client(params))
            client = await stack.enter_async_context(ClientSession(*channel))
            await client.initialize()
            return client

        async def call(client, tool_name, args):
            result = await client.call_tool(tool_name, args)
            self.assertFalse(result.isError, (tool_name, result.content))
            return result.structuredContent

        async def exercise():
            async with AsyncExitStack() as stack:
                a = await connect(stack, first)
                b = await connect(stack, second)
                reader = await connect(stack, third)
                data = {
                    "task": "장학 서류 제출 준비",
                    "status": "in_progress",
                    "handoff": "검토한 원문을 이어서 읽기",
                }
                await call(a, "save_work_state", {"state": data, "expected_version": 0})
                receipt = await call(b, "get_work_state", {"include_handoff": True})
                self.assertEqual(receipt["handoff"], data["handoff"])
                self.assertNotIn("handoff", await call(reader, "get_work_state", {}))
                self.assertNotIn(
                    "save_work_state", {item.name for item in (await reader.list_tools()).tools}
                )
                denied = await reader.call_tool(
                    "save_work_state", {"state": data, "expected_version": 1}
                )
                self.assertTrue(denied.isError)
                document = await call(
                    a,
                    "import_career_document",
                    {
                        "kind": "resume",
                        "title": "합성 지원 이력",
                        "source_text": "산업공학\n학업 계획 실습\n데이터 12건을 확인했습니다.",
                        "experiences": [
                            {
                                "title": {"value": "학업 계획 실습", "quote": "학업 계획 실습"},
                                "action": {
                                    "value": "데이터 12건을 확인했습니다.",
                                    "quote": "데이터 12건을 확인했습니다.",
                                },
                            }
                        ],
                    },
                )
                await call(
                    a,
                    "confirm_career_document",
                    {"document_id": document["id"], "expected_version": 1, "confirmed": True},
                )
                await call(
                    a,
                    "update_scholarship_profile",
                    {
                        "financial_context": FINANCIAL,
                        "expected_version": 0,
                        "confirmed": True,
                        "profile_patch": PROFILE,
                    },
                )
                memory = await call(b, "get_career_memory", {})
                self.assertEqual(memory["profile"]["year"], 3)
                self.assertNotIn("financial_context", memory["profile"])
                found = await call(b, "find_scholarships", {"urgent": True})
                self.assertEqual(found["eligible"][0]["id"], keys["living"])
                context = await call(
                    reader,
                    "get_application_context",
                    {
                        "opportunity_id": keys["living"],
                        "experience_ids": [memory["experiences"][0]["id"]],
                    },
                )
                self.assertEqual(context["facts"][0]["value"], "데이터 12건을 확인했습니다.")
                self.assertEqual(context["question_focus"], ["study_plan", "contribution"])
                await call(
                    a,
                    "set_application_status",
                    {
                        "opportunity_id": keys["living"],
                        "status": "interested",
                        "expected_version": 0,
                    },
                )
                await call(
                    b,
                    "save_application_event",
                    {
                        "opportunity_id": keys["living"],
                        "event": {"kind": "reminder", "value": "2026-12-11", "precision": "date"},
                        "confirmed": True,
                        "expected_version": 1,
                    },
                )
                stale = await a.call_tool(
                    "set_application_status",
                    {
                        "opportunity_id": keys["living"],
                        "status": "drafting",
                        "expected_version": 1,
                    },
                )
                self.assertTrue(stale.isError)
                tracking = await call(
                    reader, "get_application_status", {"opportunity_id": keys["living"]}
                )
                self.assertEqual(tracking["application"]["version"], 2)
                self.assertEqual(tracking["application"]["status"], "interested")
                self.assertEqual(tracking["application"]["events"][0]["value"], "2026-12-11")
            async with AsyncExitStack() as reopened:
                second_session = await connect(reopened, second)
                self.assertEqual((await call(second_session, "get_work_state", {}))["version"], 1)

        asyncio.run(exercise())

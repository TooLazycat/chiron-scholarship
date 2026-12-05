import contextlib
import io
import json
import os
import stat
import subprocess
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path
from unittest.mock import patch

from chiron import client_config as clients
from chiron.platform_runtime import data_directory


class ClientConfigTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="chiron-client-test-")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.project = self.root / "work tree"
        self.project.mkdir()
        self.home = self.root / "profile"
        self.home.mkdir()
        self.state = self.root / "receipts"
        self.opts = dict(
            home=self.home,
            project_dir=self.project,
            python=sys.executable,
            data_dir=self.root / "자료 with $spaces",
            state_dir=self.state,
        )

    def apply(self, action, client, scope="project", **overrides):
        return clients.manage_client(action, client, scope=scope, **(self.opts | overrides))

    def test_scoped_paths_and_syntax_for_all_clients(self):
        expected = {
            ("codex", "project"): self.project / ".codex/config.toml",
            ("codex", "user"): self.home / ".codex/config.toml",
            ("claude", "project"): self.project / ".mcp.json",
            ("claude", "local"): self.home / ".claude.json",
            ("claude", "user"): self.home / ".claude.json",
            ("gemini", "project"): self.project / ".gemini/settings.json",
            ("gemini", "user"): self.home / ".gemini/settings.json",
            ("antigravity", "project"): self.project / ".agents/mcp_config.json",
            ("antigravity", "user"): self.home / ".gemini/config/mcp_config.json",
        }
        for (name, scope), path in expected.items():
            with self.subTest(name=name, scope=scope):
                plan = self.apply("plan", name, scope)
                self.assertEqual(Path(plan["config_path"]), path)
                self.assertFalse(plan["collision"])
                self.assertFalse(path.exists())
                self.assertEqual(self.apply("register", name, scope)["status"], "registered")
                original = path.read_bytes()
                registered = self.apply("register", name, scope)
                self.assertEqual(
                    (registered["status"], registered["changed"]), ("already_registered", False)
                )
                self.assertEqual(original, path.read_bytes())
                self.assertEqual(self.apply("probe", name, scope)["status"], "managed")
                body = tomllib.loads(original.decode()) if name == "codex" else json.loads(original)
                if scope == "local":
                    body = body["projects"][str(self.project.resolve())]
                section = body["mcp_servers" if name == "codex" else "mcpServers"][clients.NAME]
                self.assertEqual(section, plan["entry"])
                self.assertEqual(
                    section["args"],
                    [
                        "-I",
                        "-m",
                        "chiron",
                        "--data-dir",
                        str(self.opts["data_dir"]),
                        "mcp",
                        "--collection",
                    ],
                )
                self.assertNotIn("env", section)
                self.assertNotIn("trust", section)
                self.assertEqual(self.apply("unregister", name, scope)["status"], "unregistered")
                self.assertFalse(path.exists())
                self.assertEqual(self.apply("unregister", name, scope)["status"], "already_absent")
                self.assertEqual(self.apply("restore", name, scope)["status"], "restored")
                self.assertEqual(path.read_bytes(), original)
                self.assertEqual(self.apply("restore", name, scope)["status"], "nothing_to_restore")
                self.assertEqual(self.apply("unregister", name, scope)["status"], "unregistered")
        self.assertFalse(self.apply("probe", "codex")["changed"])

    def test_prior_settings_round_trip_byte_for_byte_without_storing_unrelated_secret(self):
        values = {
            "codex": b'# user comment\r\n[preferences]\r\nother = "fixture-secret"',
            "claude": b'{\r\n  "mcpServers": { "unrelated": {} }, "credential": "fixture-secret" }',
            "gemini": b'\n{ "credential" : "fixture-secret" }\r\n',
        }
        for name, original in values.items():
            with self.subTest(name=name):
                loc = Path(self.apply("probe", name)["config_path"])
                loc.parent.mkdir(exist_ok=True)
                loc.write_bytes(original)
                loc.chmod(0o640)
                self.apply("register", name)
                self.apply("restore", name)
                self.assertEqual(loc.read_bytes(), original)
                if os.name != "nt":
                    self.assertEqual(stat.S_IMODE(loc.stat().st_mode), 0o640)
        for path in self.state.glob("*.json"):
            self.assertNotIn(b"fixture-secret", path.read_bytes())
            if os.name != "nt":
                self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)

    def test_unrelated_edits_survive_remove_and_restoration(self):
        for name in clients.CLIENTS:
            with self.subTest(name=name):
                result = self.apply("register", name)
                path = Path(result["config_path"])
                if name == "codex":
                    with path.open("a") as stream:
                        stream.write("[features]\none = true\n")
                else:
                    body = json.loads(path.read_bytes())
                    body["mcpServers"]["vendor"] = {"command": "other"}
                    path.write_text(json.dumps(body))
                self.apply("unregister", name)
                self.assertIn(b"one = true" if name == "codex" else b"vendor", path.read_bytes())
                self.apply("restore", name)
                self.assertIn(b"one = true" if name == "codex" else b"vendor", path.read_bytes())
                self.assertEqual(self.apply("probe", name)["status"], "managed")

    def test_repair_recreates_only_missing_owned_entry_and_keeps_manual_changes(self):
        result = self.apply("register", "antigravity", "user")
        config = Path(result["config_path"])
        config.write_text('{"mcpServers":{"other":{"command":"vendor"}}}')
        self.assertEqual(self.apply("probe", "antigravity", "user")["status"], "conflict")
        self.assertEqual(self.apply("repair", "antigravity", "user")["status"], "registered")
        self.assertEqual(
            self.apply("repair", "antigravity", "user")["status"], "already_registered"
        )
        entries = json.loads(config.read_bytes())["mcpServers"]
        self.assertEqual(entries["other"], {"command": "vendor"})
        entries[clients.NAME]["command"] = "user-modified"
        content = json.dumps({"mcpServers": entries}).encode()
        config.write_bytes(content)
        with self.assertRaises(clients.ClientConfigError):
            self.apply("repair", "antigravity", "user")
        self.assertEqual(config.read_bytes(), content)

    def test_custom_gemini_home_overrides_only_user_scope_without_explicit_home(self):
        custom = self.root / "alternate"
        with patch.dict(os.environ, {"GEMINI_CLI_HOME": str(custom)}):
            self.assertEqual(
                Path(self.apply("plan", "gemini", "user", home=None)["config_path"]),
                custom / ".gemini/settings.json",
            )
            self.assertEqual(
                Path(self.apply("plan", "gemini", "user")["config_path"]),
                self.home / ".gemini/settings.json",
            )
            self.assertEqual(
                Path(self.apply("plan", "gemini", "project", home=None)["config_path"]),
                self.project / ".gemini/settings.json",
            )
        self.assertFalse(custom.exists())

    def test_foreign_and_modified_targets_are_preserved(self):
        path = self.project / ".mcp.json"
        path.write_text(json.dumps({"mcpServers": {clients.NAME: {"command": "other"}}}))
        before = path.read_bytes()
        self.assertTrue(self.apply("plan", "claude")["collision"])
        for action in ("register", "unregister"):
            with self.assertRaises(clients.ClientConfigError):
                self.apply(action, "claude")
        self.assertEqual(path.read_bytes(), before)
        path.unlink()
        self.apply("register", "claude")
        body = json.loads(path.read_bytes())
        body["mcpServers"][clients.NAME]["env"] = {"CHANGED": "1"}
        path.write_text(json.dumps(body))
        edited = path.read_bytes()
        for action in ("register", "unregister", "restore"):
            with self.assertRaisesRegex(clients.ClientConfigError, "tracked CHIRON entry changed"):
                self.apply(action, "claude")
        self.assertEqual(path.read_bytes(), edited)

    def test_equivalent_preexisting_server_is_not_adopted(self):
        plan = self.apply("plan", "claude")
        path = Path(plan["config_path"])
        path.write_text(json.dumps({"mcpServers": {clients.NAME: plan["entry"]}}))
        before = path.read_bytes()
        self.assertEqual(self.apply("register", "claude")["status"], "present_unmanaged")
        with self.assertRaises(clients.ClientConfigError) as caught:
            self.apply("unregister", "claude")
        self.assertEqual(caught.exception.code, "UNMANAGED_ENTRY")
        self.assertEqual(before, path.read_bytes())

    def test_default_data_matches_cli_and_explicit_overrides_remain_stable(self):
        with patch.dict(os.environ, {}, clear=True):
            expected = data_directory(home=self.home)
            self.assertEqual(
                Path(self.apply("plan", "codex", data_dir=None)["entry"]["args"][-3]), expected
            )
            self.assertFalse(expected.exists())
        override = self.root / "explicit environment"
        with patch.dict(os.environ, {"CHIRON_DATA_DIR": str(override)}):
            self.assertEqual(
                self.apply("plan", "claude", data_dir=None)["entry"]["args"][-3], str(override)
            )
            self.apply("register", "claude", data_dir=None)
        with patch.dict(os.environ, {"CHIRON_DATA_DIR": str(self.root / "other")}):
            self.assertEqual(
                self.apply("plan", "claude", data_dir=None)["entry"]["args"][-3], str(override)
            )
            self.assertEqual(
                self.apply("register", "claude", data_dir=None)["status"], "already_registered"
            )

    def test_legacy_receipt_can_be_read_removed_restored_and_explicitly_hardened(self):
        for client in clients.CLIENTS:
            with self.subTest(client=client):
                path = Path(self.apply("plan", client)["config_path"])
                path.parent.mkdir(exist_ok=True)
                original = b"# before\n" if client == "codex" else b'{"unrelated": 1}\n'
                path.write_bytes(original)
                self.apply("register", client)
                receipt = next(
                    file
                    for file in self.state.glob("*.json")
                    if json.loads(file.read_bytes())["owned"]
                )
                saved = json.loads(receipt.read_bytes())
                entry = saved["owned"]["entry"]
                entry["args"] = entry["args"][1:]
                # An early managed registration could point at a previously selected location.
                entry["args"][-3] = str(self.root / "legacy explicit data")
                path.write_bytes(original)
                keys = ("mcp_servers" if client == "codex" else "mcpServers", clients.NAME)
                content, owner = clients._edit(original, client, keys, None, entry)
                saved["owned"] = owner
                path.write_bytes(content)
                receipt.write_text(json.dumps(saved), encoding="utf-8")
                self.assertEqual(self.apply("probe", client, data_dir=None)["status"], "managed")
                plan = self.apply("plan", client, data_dir=None)
                self.assertTrue(plan["isolation_upgrade_available"])
                self.assertFalse(plan["collision"])
                self.assertEqual(path.read_bytes(), content)
                self.apply("unregister", client, data_dir=None)
                self.assertEqual(path.read_bytes(), original)
                self.apply("restore", client, data_dir=None)
                self.assertEqual(path.read_bytes(), content)
                self.assertEqual(
                    self.apply("register", client, data_dir=None)["status"], "registered"
                )
                self.assertEqual(
                    self.apply("register", client, data_dir=None)["status"], "already_registered"
                )
                self.assertEqual(
                    self.apply("plan", client, data_dir=None)["entry"]["args"][-3],
                    str(self.root / "legacy explicit data"),
                )
                self.assertIn(b'"-I"', path.read_bytes())
                self.apply("restore", client, data_dir=None)
                self.assertEqual(path.read_bytes(), content)
                self.apply("unregister", client, data_dir=None)
                self.assertEqual(path.read_bytes(), original)

    def test_file_access_copy_failure_leaves_client_settings_intact(self):
        path = self.project / ".mcp.json"
        original = b'{"other": 1}'
        path.write_bytes(original)
        with (
            patch.object(clients, "copy_access", side_effect=PermissionError()),
            self.assertRaises(clients.ClientConfigError) as caught,
        ):
            self.apply("register", "claude")
        self.assertEqual(caught.exception.code, "ACCESS_METADATA")
        self.assertEqual(path.read_bytes(), original)

    @unittest.skipUnless(sys.platform == "darwin", "macOS file ACL test")
    def test_macos_existing_acl_survives_register_and_remove(self):
        path = self.project / ".mcp.json"
        path.write_text("{}")
        subprocess.run(
            ["/bin/chmod", "+a", "everyone allow readattr", path], check=True, capture_output=True
        )

        def entries():
            return subprocess.check_output(["/bin/ls", "-lde", path], text=True).splitlines()[1:]

        acl = entries()
        self.assertTrue(acl)
        self.apply("register", "claude")
        self.assertEqual(entries(), acl)
        self.apply("unregister", "claude")
        self.assertEqual(entries(), acl)

    @unittest.skipUnless(sys.platform.startswith("linux"), "Linux extended attribute test")
    def test_linux_existing_attributes_survive_register_and_remove(self):
        path = self.project / ".mcp.json"
        path.write_text("{}")
        key = "user.chiron_test"
        try:
            os.setxattr(path, key, b"fixture")
        except OSError as error:
            self.skipTest(f"Temporary filesystem does not support user attributes ({error.errno})")
        self.apply("register", "claude")
        self.assertEqual(os.getxattr(path, key), b"fixture")
        self.apply("unregister", "claude")
        self.assertEqual(os.getxattr(path, key), b"fixture")

    @unittest.skipUnless(os.name == "nt", "Windows DACL test")
    def test_windows_explicit_dacl_survives_register_and_remove(self):
        path = self.project / ".mcp.json"
        path.write_text("{}")
        icacls = Path(os.environ["SYSTEMROOT"]) / "System32/icacls.exe"
        subprocess.run([icacls, path, "/inheritance:d"], check=True, capture_output=True)

        def saved_dacl():
            target = self.root / "fixture-dacl.txt"
            subprocess.run([icacls, path, "/save", target, "/q"], check=True, capture_output=True)
            return target.read_bytes()

        original = saved_dacl()
        self.apply("register", "claude")
        self.assertEqual(saved_dacl(), original)
        self.apply("unregister", "claude")
        self.assertEqual(saved_dacl(), original)

    def test_same_name_server_in_another_applicable_scope_is_reported_without_exposure(self):
        global_config = self.home / ".claude.json"
        raw = {
            "mcpServers": {
                clients.NAME: {"command": "other", "env": {"sensitive": "fictional-secret"}}
            }
        }
        global_config.write_text(json.dumps(raw))
        plan = self.apply("plan", "claude")
        self.assertEqual(plan["other_scope_conflicts"], ["user"])
        self.assertTrue(plan["collision"])
        self.assertNotIn("fictional-secret", json.dumps(plan))
        with self.assertRaises(clients.ClientConfigError) as caught:
            self.apply("register", "claude")
        self.assertEqual(caught.exception.code, "SCOPE_CONFLICT")
        self.assertFalse((self.project / ".mcp.json").exists())

    def test_equivalent_server_in_another_scope_is_identified_in_plan(self):
        self.apply("register", "gemini", "user")
        plan = self.apply("plan", "gemini", "project")
        self.assertEqual(plan["same_entry_scopes"], ["user"])
        self.assertFalse(plan["collision"])
        self.assertFalse(Path(plan["config_path"]).exists())

    def test_interrupted_competing_edit_keeps_other_editor_changes(self):
        path = self.project / ".mcp.json"
        initial = b'{"theme":"light"}'
        path.write_bytes(initial)
        with self.assertRaises(clients.ClientConfigError) as caught:
            clients._atomic(path, b'{"theme":"dark"}', b"{}")
        self.assertEqual(caught.exception.code, "CONFIG_CHANGED")
        self.assertEqual(path.read_bytes(), initial)

    def test_atomic_new_config_preserves_a_file_created_after_final_read(self):
        path = self.project / ".mcp.json"
        publish = clients.replace_config

        def competing_publish(temporary, destination, *, existing):
            destination.write_bytes(b'{"external":true}')
            publish(temporary, destination, existing=existing)

        with (
            patch.object(clients, "replace_config", side_effect=competing_publish),
            self.assertRaises(clients.ClientConfigError) as caught,
        ):
            clients._atomic(path, b"{}", None)
        self.assertEqual(caught.exception.code, "CONFIG_CHANGED")
        self.assertEqual(path.read_bytes(), b'{"external":true}')

    def test_refuse_damaged_unrepresentable_or_ambiguous_file(self):
        values = [
            ("codex", b"mcp_servers = { vendor = {} }"),
            ("gemini", b'{"mcpServers":false}'),
            ("claude", b'{"x":1,"x":2}'),
            ("claude", b"invalid"),
        ]
        for name, data in values:
            with self.subTest(name=name, data=data):
                path = (
                    self.project
                    / {
                        "codex": ".codex/config.toml",
                        "claude": ".mcp.json",
                        "gemini": ".gemini/settings.json",
                    }[name]
                )
                path.parent.mkdir(exist_ok=True)
                path.write_bytes(data)
                with self.assertRaises(clients.ClientConfigError):
                    self.apply("register", name)
                self.assertEqual(path.read_bytes(), data)

    def test_pending_operation_retries_before_or_after_atomic_config_change(self):
        real = clients._atomic
        for i, failure_stage in enumerate(("before", "after")):
            project = self.root / f"crash{i}"
            project.mkdir()
            opts = {"project_dir": project}
            target = project / ".mcp.json"

            def fail_once(path, payload, expected, stage=failure_stage, target=target):
                if path == target:
                    if stage == "after":
                        real(path, payload, expected)
                    raise OSError("simulated interruption")
                return real(path, payload, expected)

            with (
                patch.object(clients, "_atomic", side_effect=fail_once),
                self.assertRaises(OSError),
            ):
                self.apply("register", "claude", **opts)
            self.assertEqual(self.apply("probe", "claude", **opts)["status"], "recovery_pending")
            self.apply("register", "claude", **opts)
            self.assertEqual(self.apply("probe", "claude", **opts)["status"], "managed")
            self.apply("restore", "claude", **opts)
            self.assertFalse(target.exists())

    def test_safe_argument_vectors_scope_and_missing_interpreter(self):
        for name in clients.CLIENTS:
            plan = self.apply("plan", name, "user")
            if name == "antigravity":
                self.assertIsNone(plan["native_add_argv"])
                self.assertIsNone(plan["native_remove_argv"])
            else:
                self.assertIsInstance(plan["native_add_argv"], list)
                self.assertIn(clients.NAME, plan["native_remove_argv"])
                self.assertNotIn("--trust", plan["native_add_argv"])
        self.assertIsNone(self.apply("plan", "codex", "project")["native_add_argv"])
        with self.assertRaises(clients.ClientConfigError) as caught:
            self.apply("register", "gemini", python=self.root / "missing")
        self.assertEqual(caught.exception.code, "PYTHON_UNAVAILABLE")
        with self.assertRaises(clients.ClientConfigError):
            self.apply("probe", "gemini", "local")
        with self.assertRaises(clients.ClientConfigError):
            self.apply("register", "codex", data_dir="relative")

    def test_unreadable_or_non_public_restore_backup_cannot_replace_client_settings(self):
        self.apply("register", "gemini")
        self.apply("unregister", "gemini")
        record = next(self.state.glob("*.json"))
        data = json.loads(record.read_bytes())
        data["undo"]["entry"]["args"].append("--personal")
        record.write_text(json.dumps(data))
        with self.assertRaises(clients.ClientConfigError) as caught:
            self.apply("restore", "gemini")
        self.assertEqual(caught.exception.code, "INVALID_RECEIPT")
        self.assertFalse((self.project / ".gemini/settings.json").exists())

    def test_explicit_home_isolated_from_environment_and_no_probe_side_effects(self):
        with patch.dict(
            os.environ,
            {
                "CODEX_HOME": str(self.root / "unrelated-codex"),
                "CLAUDE_CONFIG_DIR": str(self.root / "unrelated-claude"),
            },
        ):
            self.assertEqual(
                Path(self.apply("probe", "codex", "user")["config_path"]).parent,
                self.home / ".codex",
            )
            self.assertEqual(
                Path(self.apply("probe", "claude", "user")["config_path"]).parent, self.home
            )
        self.assertFalse(self.state.exists())
        self.assertEqual(list(self.home.iterdir()), [])
        self.assertEqual(list(self.project.iterdir()), [])

    def test_reject_configuration_symlink(self):
        actual = self.root / "unrelated"
        actual.write_text("{}")
        link = self.project / ".mcp.json"
        try:
            link.symlink_to(actual)
        except (OSError, NotImplementedError):
            self.skipTest("Symlink unavailable")
        with self.assertRaises(clients.ClientConfigError) as caught:
            self.apply("register", "claude")
        self.assertEqual(caught.exception.code, "UNSAFE_CONFIG")
        self.assertEqual(actual.read_text(), "{}")

    def test_cli_contract_returns_safe_errors(self):
        output = io.BytesIO()
        with (
            io.TextIOWrapper(output, encoding="cp1252", write_through=True) as out,
            patch("sys.stdout", out),
        ):
            code = clients.main(
                [
                    "plan",
                    "codex",
                    "--scope",
                    "project",
                    "--project-dir",
                    str(self.project),
                    "--home",
                    str(self.home),
                    "--state-dir",
                    str(self.state),
                    "--python",
                    sys.executable,
                    "--data-dir",
                    str(self.opts["data_dir"]),
                ]
            )
            self.assertEqual(code, 0)
            result = json.loads(output.getvalue())
            self.assertEqual(result["status"], "absent")
            self.assertEqual(result["entry"]["args"][-3], str(self.opts["data_dir"]))
        errors = io.StringIO()
        with contextlib.redirect_stderr(errors):
            self.assertEqual(clients.main(["register", "codex", "--scope", "local"]), 1)
        self.assertEqual(json.loads(errors.getvalue())["error"], "INVALID_SCOPE")

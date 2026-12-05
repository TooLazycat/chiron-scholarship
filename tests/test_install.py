"""Local-only installer lifecycle, archive, ownership, and recovery regressions."""

import base64
import csv
import hashlib
import io
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
import zipfile
from contextlib import closing, contextmanager, redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from scripts import install, install_source


def sha(data):
    return hashlib.sha256(data).hexdigest()


@contextmanager
def database(path):
    with closing(sqlite3.connect(path)) as db, db:
        yield db


def wheel(folder, version="0.2.1rc1"):
    folder.mkdir(exist_ok=True)
    root = f"project_chiron-{version}.dist-info"
    record = root + "/RECORD"
    script = f"""import json, sqlite3, sys
from pathlib import Path
if '--version' in sys.argv:
    print({version!r})
    raise SystemExit
location = Path(sys.argv[sys.argv.index('--data-dir') + 1])
p = location / 'public.sqlite3'
if 'init-sample' in sys.argv:
    location.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(p) as db:
        db.execute("PRAGMA application_id=111")
        db.execute("PRAGMA user_version=6")
        db.execute("CREATE TABLE IF NOT EXISTS sample (n INTEGER PRIMARY KEY)")
        db.execute("INSERT OR IGNORE INTO sample VALUES (1)")
    print(json.dumps({{'created': True}}))
elif 'doctor' in sys.argv:
    valid = p.is_file()
    print(json.dumps({{'ok': valid, 'checks': {{'public_database': {{'ok': valid}}}}}}))
    raise SystemExit(0 if valid else 1)
else:
    with sqlite3.connect(p.resolve().as_uri() + '?mode=ro', uri=True) as db:
        print(json.dumps({{'items': db.execute('SELECT n FROM sample').fetchall()}}))
"""
    files = {
        "chiron/__init__.py": b"",
        "chiron/__main__.py": script.encode(),
        "chiron/infrastructure.py": b"""import sqlite3
KINDS = {'public':111, 'private':222}
def installed_schema_version(kind):
    return 6 if kind == 'public' else 2

def Database(path, kind):
    with sqlite3.connect(path / (kind + '.sqlite3')) as db:
        db.execute('PRAGMA user_version=' + str(installed_schema_version(kind)))
""",
        root
        + "/METADATA": f"Metadata-Version: 2.2\nName: project-chiron\nVersion: {version}\n".encode(),
        root
        + "/WHEEL": b"Wheel-Version: 1.0\nGenerator: fixture\nRoot-Is-Purelib: true\nTag: py3-none-any\n",
    }
    listing = io.StringIO()
    writer = csv.writer(listing)
    for name, data in files.items():
        digest = base64.urlsafe_b64encode(hashlib.sha256(data).digest()).decode().rstrip("=")
        writer.writerow((name, "sha256=" + digest, len(data)))
    writer.writerow((record, "", ""))
    files[record] = listing.getvalue().encode()
    target = folder / f"project_chiron-{version}-py3-none-any.whl"
    with zipfile.ZipFile(target, "w") as z:
        for name, data in files.items():
            z.writestr(name, data)
    return target


def bundle(folder, binary, extras=None):
    release = folder / "release"
    release.mkdir()
    members = {
        "dist/" + binary.name: binary.read_bytes(),
        "README.md": b"fixture",
        **(extras or {}),
    }
    manifest = json.dumps(
        {"git_commit": "a" * 40, "files": {k: sha(v) for k, v in members.items()}}
    ).encode()
    archive = folder / "release.zip"
    with zipfile.ZipFile(archive, "w") as z:
        for name, body in {**members, "RELEASE-MANIFEST.json": manifest}.items():
            dest = release / name
            dest.parent.mkdir(exist_ok=True, parents=True)
            dest.write_bytes(body)
            z.writestr("project-chiron/" + name, body)
    return release, archive


class SourceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.wheel = wheel(self.root)
        self.output = self.root / "out"

    def test_release_file_and_directory_verify_all_files(self):
        directory, archive = bundle(self.root, self.wheel)
        for source, kind in [
            (self.wheel, "wheel"),
            (directory, "release_directory"),
            (archive, "release_zip"),
        ]:
            p, info = install_source.select_wheel(source, self.output)
            self.assertEqual(info["source_kind"], kind)
            self.assertEqual(install_source.file_hash(p), sha(self.wheel.read_bytes()))
        (directory / "README.md").write_text("changed")
        with self.assertRaisesRegex(ValueError, "SHA-256 mismatch"):
            install_source.select_wheel(directory, self.output)
        with self.assertRaisesRegex(ValueError, "SHA-256 mismatch"):
            install_source.select_wheel(archive, self.output, expected_sha="0" * 64)

    def test_archive_path_aliases_and_traversal(self):
        for names in [
            ["../elsewhere"],
            ["C:/file"],
            ["abc:stream"],
            ["test/CoM1.txt"],
            ["a/NUL"],
            ["."],
            ["a."],
            ["node", "node/child"],
            ["x/space "],
            ["dir/a", "DIR/else"],
            ["café.md", "cafe\u0301.md"],
        ]:
            with self.subTest(names=names), io.BytesIO() as data:
                with zipfile.ZipFile(data, "w") as z:
                    for name in names:
                        z.writestr(name, b"x")
                data.seek(0)
                with zipfile.ZipFile(data) as z, self.assertRaises(ValueError):
                    install_source.inspect_zip(z, 10_000)
        # A Windows reader exposes a normalized filename and the original spelling.
        with io.BytesIO() as data, zipfile.ZipFile(data, "w") as archive:
            archive.writestr("a/file", b"x")
            member = archive.infolist()[0]
            self.assertIn("a/file", install_source.inspect_zip(archive, 10_000))
            member.orig_filename = "a\\file"
            with self.assertRaises(ValueError):
                install_source.inspect_zip(archive, 10_000)

    def test_unlisted_or_corrupted_wheel(self):
        with zipfile.ZipFile(self.wheel, "a") as z:
            z.writestr("unrecorded", "10")
        with self.assertRaisesRegex(ValueError, "unrecorded"):
            install_source.wheel_info(self.wheel)
        with self.assertRaisesRegex(ValueError, "mismatch"):
            install_source.wheel_info(self.wheel, "b" * 64)

    def test_prebuilt_checkout_matches_all_package_metadata_and_inputs(self):
        source = self.root / "checkout"
        (source / "src/chiron").mkdir(parents=True)
        with zipfile.ZipFile(self.wheel) as z:
            for name in z.namelist():
                if name.startswith("chiron/"):
                    (source / "src" / name).write_bytes(z.read(name))
        project = source / "pyproject.toml"
        base = '[project]\nname="project-chiron"\nversion="0.2.1rc1"\n'
        project.write_text(base)
        self.assertTrue(install_source.checkout_matches(source.resolve(), self.wheel))
        for extra in [
            '[project.optional-dependencies]\ndev=["ruff==1"]',
            '[project.scripts]\nnew="chiron:main"',
        ]:
            project.write_text(base + extra)
            self.assertFalse(install_source.checkout_matches(source.resolve(), self.wheel))
        project.write_text(base + '[tool.setuptools.data-files]\n"share/chiron"=["missing.json"]')
        with self.assertRaisesRegex(ValueError, "Missing checkout"):
            install_source.checkout_matches(source.resolve(), self.wheel)

    def test_installer_subprocess_does_not_inherit_credentials(self):
        fake = {
            "CHIRON_TOKEN": "synthetic",
            "CHIRON_TOKEN_FILE": "/synthetic",
            "AWS_SECRET_ACCESS_KEY": "synthetic",
            "OTHER_API_KEY": "synthetic",
            "PIP_INDEX_URL": "https://example.invalid",
            "PATH": "/usr/bin",
        }
        with patch.dict(os.environ, fake, clear=True):
            self.assertEqual(install_source.local_environment(), {"PATH": "/usr/bin"})

    def test_no_lock_index_override_or_unpinned_dependencies(self):
        lock = self.root / "requirements.lock"
        for line in [
            "example>=1",
            "--index-url https://example.invalid",
            "a==1 --hash=md5:" + "f" * 32,
            "a==1 --hash=sha256:" + "f" * 64 + "\na==2 --hash=sha256:" + "e" * 64,
        ]:
            lock.write_bytes(line.encode())
            with self.assertRaises(ValueError):
                install_source.checked_lock(self.root, sha(line.encode()))
        valid = "mcp==1.30.0 --hash=sha256:" + "d" * 64 + "\n"
        lock.write_bytes(valid.encode())
        self.assertIn("mcp", install_source.checked_lock(self.root, sha(valid.encode()))[1])
        with self.assertRaises(ValueError):
            install_source.checked_lock(self.root, "1" * 64)

    def test_native_target_matches_only_published_os_architecture_and_abis(self):
        for version, platform_id, arch, expected in [
            ((3, 12), "darwin", "arm64", "macos-arm64-cp312"),
            ((3, 14), "darwin", "arm64", "macos-arm64-cp314"),
            ((3, 15), "darwin", "arm64", "macos-arm64-cp315"),
            ((3, 13), "darwin", "arm64", None),
            ((3, 12), "linux", "arm64", None),
            ((3, 12), "darwin", "x86_64", None),
            ((3, 14), "win32", "AMD64", None),
        ]:
            with (
                self.subTest(version=version, os=platform_id, arch=arch),
                patch.object(install.sys, "version_info", version),
                patch.object(install.sys, "platform", platform_id),
                patch.object(install.platform, "machine", return_value=arch),
            ):
                self.assertEqual(install._kit_target(), expected)

    def test_embedded_kit_matches_only_target_and_manifest(self):
        prefix = "wheelhouses/macos-arm64-cp314/"
        data = b"example wheel contents"
        lock = f"example==1.0 --hash=sha256:{sha(data)}\n".encode()
        directory, archive = bundle(
            self.root,
            self.wheel,
            {prefix + "example-1.0-py3-none-any.whl": data, prefix + "requirements.lock": lock},
        )
        for i, source in enumerate([directory, archive]):
            _, info = install_source.select_wheel(source, self.output)
            self.assertIsNone(
                install_source.embedded_kit(source, info, self.root / "missing", target=None)
            )
            extracted = self.root / ("extracted-" + str(i))
            lock_sha, pins = install_source.embedded_kit(
                source, info, extracted, target="macos-arm64-cp314"
            )
            self.assertEqual(lock_sha, sha(lock))
            self.assertIn("example", pins)
        (directory / (prefix + "requirements.lock")).write_bytes(b"tampered")
        meta = {
            "source_kind": "release_directory",
            "source_manifest_sha256": sha((directory / "RELEASE-MANIFEST.json").read_bytes()),
        }
        with self.assertRaisesRegex(ValueError, "digest mismatch"):
            install_source.embedded_kit(
                directory, meta, self.root / "bad", target="macos-arm64-cp314"
            )


class LifecycleTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.runtime = self.root / "runtime with spaces"
        self.data = self.root / "자료 folder"
        self.args = ["--prefix", str(self.runtime), "--data-dir", str(self.data)]
        self.wheel = wheel(self.root)
        self.addCleanup(patch.stopall)
        patch.dict(os.environ, {"CHIRON_FREEZE": "0"}).start()

    def cmd(self, *args, ok=True):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = install.main(list(map(str, args)))
        if ok:
            self.assertEqual(code, 0, err.getvalue() or out.getvalue())
        else:
            self.assertNotEqual(code, 0, out.getvalue())
        return json.loads(out.getvalue() or err.getvalue())

    def test_lifecycle_offline_stable_rollback_repair_and_owned_only(self):
        common = [*self.args, "--profile", "core", "--offline"]
        first = self.cmd("install", *common, "--source", self.wheel)
        stable = first["python"]
        original = first["state"]["generation"]
        private = self.data / "private.sqlite3"
        with database(private) as db:
            db.execute("PRAGMA application_id=222")
            db.execute("PRAGMA user_version=2")
            db.execute("CREATE TABLE notes(text TEXT)")
            db.execute("INSERT INTO notes VALUES('kept')")
        private_original = private.read_bytes()
        again = self.cmd("install", *common, "--source", self.wheel)
        self.assertEqual(again["state"]["generation"], original)
        self.assertTrue(self.cmd("doctor", *self.args)["ok"])
        nextwheel = wheel(self.root, version="0.2.1rc2")
        upgraded = self.cmd("update", *common, "--source", nextwheel)
        self.assertNotEqual(upgraded["state"]["generation"], original)
        self.assertEqual(upgraded["python"], stable)
        self.assertTrue(Path(upgraded["public_backup"]).is_file())
        denied = self.cmd("update", *common, "--source", self.wheel, ok=False)
        self.assertIn("rollback", denied["message"])
        rolled = self.cmd("rollback", *self.args)
        self.assertEqual(rolled["state"]["generation"], original)
        self.assertEqual(rolled["python"], stable)
        generation = self.runtime / "generations" / original
        damaged = next((generation / "env").rglob("chiron/__init__.py"))
        damaged.write_bytes(b"# changed local file")
        self.assertEqual(self.cmd("doctor", *self.args, ok=False)["reason"], "runtime_integrity")
        self.assertIn(
            "repair", self.cmd("install", *common, "--source", self.wheel, ok=False)["message"]
        )
        repaired = self.cmd("repair", *self.args)
        self.assertNotEqual(repaired["state"]["generation"], original)
        self.assertEqual(repaired["python"], stable)
        self.assertTrue(self.cmd("doctor", *self.args)["ok"])
        unknown = self.runtime / "venv" / "personal.txt"
        unknown.write_bytes(b"extra")
        empty = self.runtime / "venv" / "personal empty directory"
        empty.mkdir()
        self.assertIn("--yes", self.cmd("uninstall", *self.args, ok=False)["message"])
        result = self.cmd("uninstall", *self.args, "--yes")
        self.assertTrue(result["data_preserved"])
        self.assertEqual(private.read_bytes(), private_original)
        self.assertTrue((self.data / "public.sqlite3").is_file())
        self.assertEqual(unknown.read_bytes(), b"extra")
        self.assertTrue(empty.is_dir())
        self.assertTrue(damaged.is_file())
        self.assertEqual(self.cmd("uninstall", *self.args)["status"], "not_installed")
        reinstated = self.cmd("install", *common, "--source", self.wheel)
        self.assertEqual(reinstated["python"], stable)
        self.assertTrue(self.cmd("doctor", *self.args)["ok"])

    def test_dry_run_detects_clients_without_writes_and_rejects_conflicting_data(self):
        with patch.object(
            install.shutil, "which", side_effect=lambda n: "/mock" if n == "claude" else None
        ):
            plan = self.cmd("install", *self.args, "--client", "all", "--dry-run")
        self.assertEqual(
            plan["client_detection"],
            {"codex": False, "claude": True, "gemini": False, "antigravity": False},
        )
        self.assertEqual([entry["client"] for entry in plan["clients"]], ["claude"])
        self.assertFalse(self.runtime.exists())
        self.assertFalse(self.data.exists())
        self.cmd(
            "install",
            "--prefix",
            self.runtime,
            "--data-dir",
            self.runtime / "database",
            "--dry-run",
            ok=False,
        )
        self.runtime.mkdir()
        unrelated = self.runtime / "personal.txt"
        unrelated.write_text("kept")
        self.cmd("install", *self.args, "--source", self.wheel, ok=False)
        self.assertEqual(unrelated.read_text(), "kept")

    def test_auto_selects_one_session_and_does_not_guess_from_installed_programs(self):
        home = self.root / "isolated home"
        home.mkdir()
        environment = install_source.local_environment() | {
            "HOME": str(home),
            "USERPROFILE": str(home),
        }
        command = [
            "install",
            *self.args,
            "--client-home",
            home,
            "--client",
            "auto",
            "--scope",
            "user",
        ]
        for marker, value, client in [
            ("CLAUDECODE", "1", "claude"),
            ("GEMINI_CLI", "1", "gemini"),
            ("CODEX_THREAD_ID", "synthetic-session", "codex"),
        ]:
            with (
                self.subTest(client=client),
                patch.dict(os.environ, environment | {marker: value}, clear=True),
            ):
                plan = self.cmd(*command, "--dry-run")
                self.assertEqual(plan["client_detection"], {client: True})
                self.assertEqual([entry["client"] for entry in plan["clients"]], [client])
                self.assertNotIn(value, json.dumps(plan["client_detection"]))
                self.assertTrue(
                    Path(plan["clients"][0]["config_path"]).is_relative_to(home.resolve())
                )
                self.assertFalse(plan["clients"][0]["collision"])
                self.assertEqual(plan["clients"][0]["status"], "absent")
        for environment in [
            {"CODEX_HOME": str(self.root), "GEMINI_CLI": "false"},
            {"CODEX_SESSION_ID": "synthetic", "CLAUDECODE": "1"},
        ]:
            with (
                patch.dict(os.environ, environment, clear=True),
                patch.object(install.shutil, "which", return_value="/mock"),
            ):
                self.assertIn("Cannot identify", self.cmd(*command, ok=False)["message"])
        self.assertIn("alone", self.cmd(*command, "--client", "claude", ok=False)["message"])
        self.assertFalse(self.runtime.exists())
        self.assertFalse(self.data.exists())

    def test_repair_uses_legacy_adapter_for_an_already_managed_registration(self):
        entry = {"client": "codex", "scope": "user"}
        record = {"client_changes": []}
        results = [
            {"status": "managed", "config_path": "known"},
            {"status": "already_registered", "changed": False},
        ]
        with patch.object(install, "_client", side_effect=results) as adapter:
            install._apply_clients(self.runtime, "python", self.data, record, [entry], "repair")
        self.assertEqual([call.args[1] for call in adapter.call_args_list], ["probe", "register"])

    def test_repeat_user_registration_from_another_checkout_shares_one_receipt(self):
        user = {
            "client": "antigravity",
            "scope": "user",
            "config_path": "common",
            "project_dir": "one",
        }
        later = {**user, "project_dir": "two"}
        self.assertEqual(install._entries_union([user], [later]), [user])
        local = {**user, "client": "claude", "scope": "local"}
        newer = {**local, "project_dir": "two"}
        self.assertEqual(install._entries_union([local], [newer]), [local, newer])

    def test_concurrent_maintenance_and_staged_failure_do_not_activate(self):
        with install._lock(self.runtime):
            self.assertIn(
                "Another",
                self.cmd(
                    "install", *self.args, "--profile", "core", "--source", self.wheel, ok=False
                )["message"],
            )
        self.assertFalse(self.runtime.exists())
        with patch.object(install, "_verify_stage", side_effect=ValueError("failed smoke")):
            self.assertIn(
                "failed smoke",
                self.cmd(
                    "install", *self.args, "--profile", "core", "--source", self.wheel, ok=False
                )["message"],
            )
        self.assertFalse((self.runtime / "current.json").exists())
        self.assertFalse(self.data.exists())
        self.assertEqual(list((self.runtime / "generations").iterdir()), [])

    def test_existing_public_db_is_preserved_on_rejected_upgrade(self):
        self.data.mkdir()
        bad = self.data / "public.sqlite3"
        bad.write_bytes(b"foreign data")
        with self.assertRaises(sqlite3.DatabaseError):
            # SQLite's read-only backup itself will refuse this file.
            install._public_backup(self.root, self.data, "foreign")
        self.assertEqual(bad.read_bytes(), b"foreign data")
        with patch.dict(os.environ, {"CHIRON_FREEZE": "1"}):
            self.assertIn(
                "FREEZE",
                self.cmd("install", *self.args, "--source", self.wheel, ok=False)["message"],
            )
        self.assertFalse(self.runtime.exists())

    def test_public_upgrade_rehearses_private_migration_without_rewriting_original(self):
        self.data.mkdir()
        for kind, appid in [("public", 111), ("private", 222)]:
            with database(self.data / (kind + ".sqlite3")) as db:
                db.execute("PRAGMA application_id=" + str(appid))
                db.execute("PRAGMA user_version=1")
                db.execute("CREATE TABLE sample(n INTEGER PRIMARY KEY)")
                db.execute("INSERT INTO sample VALUES(9001)")
        original = install_source.file_hash(self.data / "private.sqlite3")
        with patch.dict(os.environ, {"CHIRON_DATA_DIR": str(self.data)}):
            result = self.cmd(
                "install",
                "--prefix",
                self.runtime,
                "--source",
                self.wheel,
                "--offline",
                "--profile",
                "core",
            )
        self.assertEqual(result["state"]["data_dir"], str(self.data.resolve()))
        for kind, expected in [("public", 6), ("private", 1)]:
            with database(self.data / (kind + ".sqlite3")) as db:
                self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], expected)
                self.assertEqual(
                    db.execute("SELECT n FROM sample WHERE n=9001").fetchone(), (9001,)
                )
        self.assertFalse(any("private" in f.name for f in (self.runtime / "backups").iterdir()))
        self.assertEqual(install_source.file_hash(self.data / "private.sqlite3"), original)
        with database(result["public_backup"]) as old:
            self.assertEqual(old.execute("PRAGMA user_version").fetchone()[0], 1)
        self.assertTrue(self.cmd("doctor", *self.args)["ok"])

    def test_real_engine_previous_schema_and_private_byte_identity(self):
        self.data.mkdir()
        source = install.ROOT / "src"
        migrations = source / "chiron/migrations"
        for name, app in [("public", 1128812593), ("private", 1128812594)]:
            sql = (migrations / (name + "_001.sql")).read_text()
            with database(self.data / (name + ".sqlite3")) as db:
                db.executescript(sql)
                db.execute("PRAGMA application_id=" + str(app))
                db.execute("PRAGMA user_version=1")
                if name == "public":
                    db.execute(
                        "INSERT INTO opportunities VALUES(?,?)",
                        ("existing", "https://example.edu/items/1"),
                    )
        before = install_source.file_hash(self.data / "private.sqlite3")
        program = "import runpy,sys; sys.path.insert(0,sys.argv.pop(1)); runpy.run_path(sys.argv.pop(1),run_name='__main__')"
        proc = subprocess.run(
            [
                sys.executable,
                "-I",
                "-B",
                "-c",
                program,
                str(source),
                str(install.ROOT / "scripts/install_data.py"),
                "migrate",
                str(self.data),
            ],
            capture_output=True,
            check=True,
        )
        from chiron.infrastructure import installed_schema_version

        self.assertEqual(
            json.loads(proc.stdout)["public"]["current"], installed_schema_version("public")
        )
        with database(self.data / "public.sqlite3") as db:
            self.assertEqual(
                db.execute("SELECT COUNT(*) FROM eligibility_supplements").fetchone()[0], 0
            )
        self.assertEqual(before, install_source.file_hash(self.data / "private.sqlite3"))
        with database(self.data / "public.sqlite3") as db:
            self.assertEqual(
                db.execute("SELECT id,canonical_url FROM opportunities").fetchall(),
                [("existing", "https://example.edu/items/1")],
            )

    def test_removal_does_not_follow_replaced_directory(self):
        self.runtime.mkdir()
        child = self.runtime / "site-packages"
        child.mkdir()
        (child / "module.py").write_text("owned")
        receipt = install._inventory(self.runtime)
        child.rename(self.root / "original")
        elsewhere = self.root / "other-project"
        elsewhere.mkdir()
        sentinel = elsewhere / "module.py"
        sentinel.write_text("owned")
        try:
            child.symlink_to(elsewhere, target_is_directory=True)
        except OSError:
            self.skipTest("This account cannot create directory symlinks")
        install._owned_remove(self.runtime, receipt)
        self.assertEqual(sentinel.read_text(), "owned")
        self.assertTrue(child.is_symlink())

    def test_interrupted_staging_keeps_unknown_files_and_journal_reverts_switch(self):
        self.runtime.mkdir()
        name = "b" * 32
        directory = self.runtime / "generations" / name
        directory.mkdir(parents=True)
        (directory / "notes.txt").write_text("untracked")
        install._save(self.runtime / "staging.json", {"generation": name})
        install._recover_stage(self.runtime)
        self.assertEqual(
            (self.runtime / "backups" / (name + "-interrupted") / "notes.txt").read_text(),
            "untracked",
        )
        before = {"manager": install.OWNER, "generation": "a" * 32, "data_dir": str(self.data)}
        after = {**before, "generation": name}
        install._save(self.runtime / "current.json", after)
        install._save(
            self.runtime / "pending.json",
            {"before": before, "after": after, "phase": "switch", "client_changes": []},
        )
        install._recover(self.runtime)
        self.assertEqual(install._state(self.runtime), before)

    def test_legacy_new_core_venv(self):
        where = self.root / "standalone"
        result = self.cmd("--venv", where, "--source", self.wheel)
        self.assertEqual(result["profile"], "core")
        self.assertTrue(install.executable(where).is_file())
        self.assertIn("new", self.cmd("--venv", where, "--source", self.wheel, ok=False)["message"])


if __name__ == "__main__":
    unittest.main()

"""Exercise this native host using temporary runtimes; retain only public CI evidence."""

import argparse
import hashlib
import importlib.util
import json
import os
import platform
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
import tomllib
import unittest
import venv
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = Path(__file__).resolve()
NATIVE = {
    "macos-15": ("Darwin", "arm64"),
    "ubuntu-24.04": ("Linux", "x64"),
    "windows-2025": ("Windows", "x64"),
}
CORE_SKIPS = {
    "Install optional MCP requirements for stdio protocol tests",
    "MCP SDK가 필요합니다.",
    "Optional MCP SDK is required",
    "Install the optional MCP SDK for subprocess protocol checks",
    "optional MCP SDK and Node.js required",
    "Install the pinned pdf extra",
    "PDF extraction backend unavailable",
    "Optional MCP SDK is required for the HTTP transport",
    "Optional MCP and JWT dependencies",
    "MCP test dependencies are optional",
}
MAC_ONLY = {
    "PDFKit on macOS",
    "macOS PDFKit",
    "macOS parent resident memory supervision",
    "macOS file ACL test",
}
SCRIPTS = ROOT / "scripts"
PROTOCOL_TOOLS = 7


def save(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def require(condition, message):
    if not condition:
        raise ValueError(message)


def python_at(folder):
    return folder / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def invoke(*args, env=None, cwd=ROOT, timeout=600):
    clean = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith(("CHIRON_", "PIP_")) and k not in {"PYTHONPATH", "PYTHONHOME"}
    }
    clean.update(PYTHONDONTWRITEBYTECODE="1", PYTHONUTF8="1", PIP_DISABLE_PIP_VERSION_CHECK="1")
    result = subprocess.run(
        args, cwd=cwd, env=clean | (env or {}), capture_output=True, timeout=timeout
    )
    if result.returncode:
        tail = (result.stderr or result.stdout).decode("utf-8", errors="replace")[-3500:]
        # Processes operate only on synthetic local data or a public package index.
        print(tail, file=sys.stderr, flush=True)
        raise RuntimeError(f"{Path(args[0]).name} exited with status {result.returncode}")
    return result.stdout


def suite(profile, output):
    if profile == "core":
        require(
            all(importlib.util.find_spec(name) is None for name in ("mcp", "pypdf", "ruff")),
            "Optional dev or runtime packages were present in the core venv",
        )
    cases = unittest.defaultTestLoader.discover(str(ROOT / "tests"), top_level_dir=str(ROOT))
    result = unittest.TextTestRunner(verbosity=1).run(cases)
    allowed = CORE_SKIPS.copy() if profile == "core" else set()
    if profile == "core" and importlib.util.find_spec("jsonschema") is None:
        allowed.update(
            {"optional Draft 2020-12 schema validator", "선택 개발 도구 jsonschema가 필요합니다."}
        )
    # Rendering is exercised separately with the application-documents extra and Korean font.
    if any(importlib.util.find_spec(pkg) is None for pkg in ("docx", "reportlab", "pypdf")):
        allowed.update(
            {
                "optional application-documents renderers are not installed",
                "Install project-chiron[application-documents] to export documents",
            }
        )
    if sys.platform != "darwin":
        allowed |= MAC_ONLY
    if os.name == "nt":
        allowed.add("Symlink unavailable")
    else:
        allowed.add("Windows DACL test")
    if sys.platform != "linux":
        allowed.add("Linux extended attribute test")
    if profile == "core" and not shutil.which("node"):
        allowed.add("Node.js is required for the native client adapter")
    skipped = [{"test": case.id(), "reason": reason} for case, reason in result.skipped]
    unexpected = [item for item in skipped if item["reason"] not in allowed]
    ok = (
        result.testsRun > 0
        and result.wasSuccessful()
        and not unexpected
        and not result.expectedFailures
        and not result.unexpectedSuccesses
    )
    report = {
        "ok": ok,
        "ran": result.testsRun,
        "passed": result.testsRun - len(skipped) if ok else None,
        "skipped": skipped,
        "unexpected_skips": unexpected,
        "failures": [case.id() for case, _ in result.failures + result.errors],
        "expected_failures": [case.id() for case, _ in result.expectedFailures],
        "unexpected_successes": [case.id() for case in result.unexpectedSuccesses],
    }
    save(output, report)
    for item in unexpected:
        print(f"Unexpected skip: {item['test']} ({item['reason']})", file=sys.stderr)
    return int(not ok)


def identity(db, require_marker=False):
    uri = db.resolve(strict=True).as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as con:
        require(
            con.execute("PRAGMA quick_check").fetchone() == ("ok",),
            "Database integrity check failed",
        )
        pairs = list(con.execute("SELECT id, canonical_url FROM opportunities ORDER BY id"))
        baseline = json.loads(
            (ROOT / "benchmarks/compatibility/public_identity_218.json").read_bytes()
        )
        require(
            len(pairs) == 218 and pairs == [tuple(row[:2]) for row in baseline],
            "The 218 public IDs or their canonical URLs changed",
        )
        if require_marker:
            require(
                con.execute("SELECT 1 FROM sources WHERE id='ci-preservation'").fetchone(),
                "The locally registered test source was lost",
            )
    return {
        "records": len(pairs),
        "id_url_sha256": hashlib.sha256(
            "".join(f"{key}\t{url}\n" for key, url in pairs).encode()
        ).hexdigest(),
    }


class NativeRun:
    def __init__(self, work, out):
        self.work, self.out = work, out
        self.python = python_at(work / "dev")
        self.house = work / "wheelhouse"

    def core_suite(self):
        env = self.work / "core"
        venv.EnvBuilder(with_pip=False).create(env)
        invoke(
            python_at(env),
            "-I",
            "-B",
            SCRIPT,
            "--suite",
            "core",
            "--output",
            self.out / "core-suite.json",
        )

    def dependencies(self, profile):
        invoke(
            sys.executable,
            SCRIPTS / "prepare_wheelhouse.py",
            "--profile",
            profile,
            "--output",
            self.house,
        )
        lock = self.house / "requirements.lock"
        target = json.loads((self.house / "target.json").read_bytes())
        require(
            sha(lock) == target["lock_sha256"], "Wheelhouse lock does not match its target report"
        )
        shutil.copyfile(lock, self.out / "requirements.lock")
        save(self.out / "wheelhouse.json", target)
        venv.EnvBuilder(with_pip=True).create(self.work / "dev")
        invoke(
            self.python,
            "-m",
            "pip",
            "--isolated",
            "install",
            "--only-binary=:all:",
            "--no-index",
            "--require-hashes",
            "--find-links",
            self.house,
            "-r",
            lock,
        )
        invoke(self.python, "-m", "pip", "--isolated", "check")

    def dev_suite(self):
        invoke(
            self.python,
            "-I",
            "-B",
            SCRIPT,
            "--suite",
            "dev",
            "--output",
            self.out / "dev-suite.json",
        )

    def lint(self):
        invoke(self.python, "-m", "ruff", "check", "--no-cache", ".")
        invoke(self.python, "-m", "ruff", "format", "--no-cache", "--check", ".")

    def build(self):
        from scripts import prepare_wheelhouse

        archive = self.work / "git-source.zip"
        invoke("git", "archive", "--format=zip", "--output", archive, "HEAD")
        tree = self.work / "source"
        with ZipFile(archive) as bundle:
            bundle.extractall(tree)  # local Git tree
        config = tomllib.loads((tree / "pyproject.toml").read_text(encoding="utf-8"))
        build_tools = self.work / "build-tools"
        build_tools.mkdir()
        pins = config["build-system"]["requires"]
        invoke(
            self.python,
            "-m",
            "pip",
            "--isolated",
            "download",
            "--only-binary=:all:",
            "--index-url",
            "https://pypi.org/simple",
            "--no-deps",
            "--dest",
            build_tools,
            *pins,
        )
        verified = {}
        for artifact in build_tools.glob("*.whl"):
            name, version = prepare_wheelhouse.wheel_info(artifact, top_level_only=True)
            require(f"{name}=={version}" in pins, "Unexpected build tool")
            checksum = sha(artifact)
            require(
                checksum == prepare_wheelhouse.published_digest(name, version, artifact.name),
                "Build tool hash differs from PyPI",
            )
            verified[artifact.name] = checksum
        require(len(verified) == len(pins), "Missing build tools")
        wheels = []
        for label, epoch in (("initial", "1795846221"), ("repacked", "1795932621")):
            folder = self.work / label
            folder.mkdir()
            invoke(
                self.python,
                "-m",
                "pip",
                "--isolated",
                "wheel",
                "--no-deps",
                "--no-index",
                "--find-links",
                build_tools,
                "--wheel-dir",
                folder,
                tree,
                env={"SOURCE_DATE_EPOCH": epoch, "PYTHONHASHSEED": "0", "TZ": "UTC"},
                cwd=self.work,
            )
            (wheel,) = folder.glob("*.whl")
            wheels.append(wheel)
        require(
            sha(wheels[0]) != sha(wheels[1]),
            "Distinct wheel deliveries are needed for the update check",
        )
        self.update_wheel = wheels[1]
        self.release = self.work / "release.zip"
        invoke(
            self.python,
            SCRIPTS / "package_release.py",
            "--wheel",
            wheels[0],
            "--output",
            self.release,
        )
        report = json.loads(
            invoke(
                self.python,
                SCRIPTS / "verify_release.py",
                self.release,
                "--sha256",
                sha(self.release),
            )
        )
        records = json.loads(
            invoke(
                self.python,
                SCRIPTS / "build_plugins.py",
                "--root",
                tree,
                "--output",
                self.work / "plugins",
            )
        )
        targets = {
            "openai",
            "codex-marketplace",
            "claude-code",
            "claude-desktop",
            "gemini",
            "antigravity",
            "installer-skill",
        }
        require(
            len(records) == len(targets) and {row["target"] for row in records} == targets,
            "클라이언트 패키지 7개가 대상별로 한 번씩 필요합니다.",
        )
        with ZipFile(self.release) as release:
            for row in records:
                name = row["file"]
                local = self.work / "plugins" / name
                with ZipFile(local) as plugin:
                    require(not plugin.testzip(), "Client package CRC mismatch")
                require(
                    sha(local) == row["sha256"]
                    and hashlib.sha256(
                        release.read("project-chiron/dist/plugins/" + name)
                    ).hexdigest()
                    == row["sha256"],
                    "Client package differs from Git release",
                )
        save(
            self.out / "packages.json",
            dict(
                report,
                build_tools=verified,
                plugins=records,
                wheel_sha256=sha(wheels[0]),
                repacked_wheel_sha256=sha(wheels[1]),
                git_archive_sha256=sha(archive),
            ),
        )

    def installation(self):
        prefix, data = self.work / "managed", self.work / "공고 데이터"
        project, home = self.work / "project", self.work / "client-home"
        project.mkdir()
        home.mkdir()
        db = data / "public.sqlite3"

        def manager(action, source=None):
            args = [
                sys.executable,
                SCRIPTS / "install.py",
                action,
                "--prefix",
                prefix,
                "--data-dir",
                data,
                "--project-dir",
                project,
                "--client-home",
                home,
                "--yes",
                "--json",
            ]
            if source is not None:
                args += [
                    "--source",
                    source,
                    "--sha256",
                    sha(source),
                    "--profile",
                    "mcp",
                    "--offline",
                    "--wheelhouse",
                    self.house,
                    "--lock-sha256",
                    sha(self.house / "requirements.lock"),
                ]
            return json.loads(invoke(*args, cwd=project))

        def probe(python, directory):
            report = json.loads(
                invoke(
                    python,
                    "-I",
                    "-m",
                    "chiron",
                    "--data-dir",
                    directory,
                    "doctor",
                    "--json",
                    "--probe",
                    cwd=home,
                )
            )
            check = report["probe"]
            require(
                report["ok"]
                and check["status"] == "passed"
                and len(check["called_tools"]) == PROTOCOL_TOOLS
                and check["initialized_sessions"] == 2
                and check["same_notice_after_reconnect"],
                "Installed stdio probe failed",
            )
            require(
                not (directory / "private.sqlite3").exists(), "Public MCP opened a private store"
            )
            return {
                "tools_called": len(check["called_tools"]),
                "sessions": check["initialized_sessions"],
                "protocol": check["protocol_version"],
                "server_version": check["server_version"],
            }

        first = manager("install", self.release)
        stable = Path(first["python"])
        original = first["state"]["generation"]
        initial_ids = identity(db)
        initial_probe = probe(stable, data)
        # A user-added public source distinguishes a preserved DB from a fresh replay of identical seed IDs.
        invoke(
            stable,
            "-I",
            "-c",
            "from pathlib import Path\nimport sys\nfrom chiron.core import Source\n"
            "from chiron.opportunities import OpportunityStore\n"
            "OpportunityStore(Path(sys.argv[1])).register([Source('ci-preservation','CI','university',"
            "'https://campus.example.org/notices','manual','ci-campus',True)])",
            data,
            cwd=home,
        )
        preserved_hash = sha(db)
        repeat = manager("install", self.release)
        require(
            repeat["state"]["generation"] == original,
            "Repeat installation did not preserve the generation",
        )
        updated = manager("update", self.update_wheel)
        require(
            updated["state"]["previous_generation"] == original
            and updated["state"]["generation"] != original,
            "Updating the wheel failed to switch generations",
        )
        fixed = manager("repair")
        require(
            fixed["state"]["previous_generation"] == updated["state"]["generation"]
            and fixed["state"]["generation"] != updated["state"]["generation"],
            "Repair failed to replace generation",
        )
        backup = Path(fixed["public_backup"])
        restore = self.work / "restored"
        restore.mkdir()
        shutil.copyfile(backup, restore / "public.sqlite3")
        identity(restore / "public.sqlite3", True)
        restored_probe = probe(stable, restore)
        require(manager("doctor")["ok"], "Managed doctor failed after repair")
        reverted = manager("rollback")
        require(
            reverted["state"]["generation"] == updated["state"]["generation"],
            "Rollback did not restore the previous verified generation",
        )
        removed = manager("uninstall")
        require(
            removed["data_preserved"] and not manager("status")["installed"],
            "Managed uninstall failed",
        )
        require(sha(db) == preserved_hash, "Uninstall or maintenance changed the user database")
        identity(db, True)
        restored = manager("install", self.release)
        end_probe = probe(Path(restored["python"]), data)
        require(sha(db) == preserved_hash, "Reinstall changed existing public records")
        identity(db, True)
        save(
            self.out / "installation.json",
            {
                "sample": initial_ids,
                "initial_probe": initial_probe,
                "restored_backup_probe": restored_probe,
                "post_reinstall_probe": end_probe,
                "idempotent_install": True,
                "changed_wheel_same_version_update": True,
                "repair": True,
                "rollback": True,
                "uninstall_retained_database": True,
                "reinstall_retained_custom_source": True,
            },
        )

    def live(self):
        invoke(
            self.python,
            SCRIPTS / "verify_environment.py",
            "--strict-chain",
            "--source",
            ROOT / "benchmarks/fieldwork/snu/source.json",
            "--rule",
            ROOT / "benchmarks/fieldwork/snu_validated_rule.json",
            "--sdk-python",
            self.python,
            "--output",
            self.out / "live-chain.json",
        )

    def remote_socket(self):
        invoke(
            self.python,
            SCRIPTS / "verify_remote_mcp.py",
            "--output",
            self.out / "remote-socket.json",
        )


def main():
    sys.path.insert(0, str(ROOT))
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("mode", choices=("core", "native", "live"), nargs="?")
    args.add_argument("--suite", choices=("core", "dev"), help=argparse.SUPPRESS)
    args.add_argument("--output", type=Path, default=os.environ.get("CHIRON_CI_OUTPUT"))
    options = args.parse_args()
    if not options.output:
        args.error("supply a new --output directory or set CHIRON_CI_OUTPUT")
    if options.suite:
        return suite(options.suite, options.output)
    if not options.mode:
        args.error("choose core, native or live")
    out = options.output.absolute()
    try:
        out.mkdir(parents=True, exist_ok=False)
    except FileExistsError:
        args.error("choose a fresh output directory to preserve previous measurements")
    system = platform.system()
    architecture = {"amd64": "x64", "x86_64": "x64", "aarch64": "arm64"}.get(
        platform.machine().lower(), platform.machine().lower()
    )
    label = os.environ.get("CHIRON_CI_RUNNER")
    report = {
        "mode": options.mode,
        "status": "running",
        "runner": label or "local",
        "system": system,
        "release": platform.release(),
        "architecture": architecture,
        "wsl": "microsoft" in platform.release().lower(),
        "python": platform.python_version(),
        "started_at": datetime.now(UTC).isoformat(),
        "steps": [],
    }
    stage = "native_identity"
    try:
        if system == "Darwin":
            report["os_version"] = platform.mac_ver()[0]
        elif system == "Linux":
            try:
                release = platform.freedesktop_os_release()
            except OSError:
                release = {}
            report["distribution"] = release.get("ID")
            report["os_version"] = release.get("VERSION_ID")
        elif system == "Windows":
            record = sys.getwindowsversion()
            report["os_version"] = platform.version()
            report["server_edition"] = record.product_type in (2, 3)
        if label:
            require(
                NATIVE.get(label) == (system, architecture) and not report["wsl"],
                "Native runner identity differs from matrix",
            )
            if label == "macos-15":
                require(report["os_version"].split(".")[0] == "15", "Expected macOS 15")
            elif label == "ubuntu-24.04":
                require(
                    (report["distribution"], report["os_version"]) == ("ubuntu", "24.04"),
                    "Expected native Ubuntu 24.04",
                )
            elif label == "windows-2025":
                require(report["server_edition"], "Expected Windows Server")
        expected = os.environ.get("CHIRON_CI_PYTHON")
        require(
            not expected or expected == ".".join(map(str, sys.version_info[:2])),
            "Unexpected Python interpreter",
        )
        report["commit"] = invoke("git", "rev-parse", "HEAD").decode().strip()
        report["worktree_clean"] = not invoke("git", "status", "--porcelain")
        if options.mode != "live":
            report["suite_source"] = "working_tree"
        if options.mode == "native":
            report["package_source"] = "git_archive_at_commit"
        if os.environ.get("GITHUB_ACTIONS") == "true" and label:
            require(
                report["worktree_clean"], "The matrix checkout differs from the release revision"
            )
        with tempfile.TemporaryDirectory(prefix="chiron-ci-") as tmp:
            run = NativeRun(Path(tmp), out)
            if options.mode == "live":
                steps = (
                    ("wheelhouse", lambda: run.dependencies("mcp")),
                    ("strict_live_chain", run.live),
                )
            else:
                steps = [("core_suite", run.core_suite)]
                if options.mode == "native":
                    steps.extend(
                        (
                            ("wheelhouse", lambda: run.dependencies("dev")),
                            ("dev_suite", run.dev_suite),
                            ("streamable_http_socket", run.remote_socket),
                            ("ruff", run.lint),
                            ("git_archive_wheel_plugins", run.build),
                            ("managed_runtime", run.installation),
                        )
                    )
            for stage, action in steps:
                print(stage, flush=True)
                started = time.monotonic()
                action()
                report["steps"].append(
                    {
                        "name": stage,
                        "status": "passed",
                        "seconds": round(time.monotonic() - started, 2),
                    }
                )
                save(out / "summary.json", report)
        report["status"] = "passed"
    except KeyboardInterrupt:
        report["status"] = "interrupted"
        raise
    except Exception as error:
        report["steps"].append({"name": stage, "status": "failed", "error": type(error).__name__})
        report["status"] = "failed"
        print(f"{stage}: {error}", file=sys.stderr)
    finally:
        report["finished_at"] = datetime.now(UTC).isoformat()
        save(out / "summary.json", report)
    return int(report["status"] != "passed")


if __name__ == "__main__":
    raise SystemExit(main())

"""Run comparable, isolated checks on the four CHIRON owner-device environments."""

import argparse
import hashlib
import json
import os
import platform
import re
import shutil
import sqlite3
import struct
import subprocess
import sys
import sysconfig
import tempfile
import time
import tomllib
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCHEMA = "chiron.device/1"
RC4_SCHEMA = "chiron.device/2"
RC4_PRODUCT = "1069369ab65fe3def0ab51fe616a759306e65278"
RC4_MAC_LOCK = "0d685b10ea2db91581fcfc933f0d6a539201fb31f4fda4ba7e043c7ce52c4255"
RC4_WHEEL = "dfc56844d608eecae93dec6c4d645c60ca2c341e600a4eebae118d40c59859ef"
RC6_SCHEMA = "chiron.device/3"
RC6_PRODUCT = "5f521673f6cac8a7c589b3e29e54101fb37fbc8b"
RC6_WHEEL = "592c67d0a2b88b98652a79ed8c91cc8d81489e3c37d4fe6150650acab6742788"
ALPHA_SCHEMA = "chiron.device/4"
ALPHA_PIN = Path("verification/v031/frozen-product.json")
FROZEN_SCHEMAS = {RC4_SCHEMA, RC6_SCHEMA, ALPHA_SCHEMA}
QA_SCHEMAS = {RC6_SCHEMA, ALPHA_SCHEMA}
FROZEN = {
    "run-rc4": (RC4_SCHEMA, RC4_PRODUCT, RC4_WHEEL, 471),
    "run-rc6": (RC6_SCHEMA, RC6_PRODUCT, RC6_WHEEL, 540),
}
ROLES = ("mac", "desktop", "laptop", "ubuntu-vm")
INPUTS = (
    "benchmarks/hardening_022/panel.json",
    "benchmarks/hardening_022/regression.json",
    "benchmarks/hardening_022/field_excerpts.json",
    "benchmarks/operational/university_holdout.json",
    "benchmarks/compatibility/public_identity_218.json",
)
TOOLS = {
    "get_coverage",
    "get_opportunity",
    "get_opportunity_evidence",
    "get_opportunity_history",
    "get_source_status",
    "list_sources",
    "search_opportunities",
}
BASE = ("install", "sample", "stdio", "rest", "http", "regression_suite")
DESKTOP = ("direct_regression", "direct_independent", "synthetic_repair", "synthetic_soak")
STATUSES = {"PASSED", "FAILED", "PARTIAL", "BLOCKED", "NOT_TESTED"}


class CheckError(Exception):
    pass


def alpha_pin():
    pin = json.loads((ROOT / ALPHA_PIN).read_bytes())
    required(
        pin["version"] == "0.3.1"
        and re.fullmatch(r"[a-f0-9]{40}", pin["product_commit"])
        and all(
            re.fullmatch(r"[a-f0-9]{64}", pin[key]) for key in ("qa_wheel_sha256", "qa_zip_sha256")
        )
        and type(pin["product_tests"]) is int
        and pin["product_tests"] > 0,
        "INVALID_ALPHA_PIN",
    )
    return pin


def frozen_profile(action):
    if action == "run-031":
        pin = alpha_pin()
        return ALPHA_SCHEMA, pin["product_commit"], pin["qa_wheel_sha256"], pin["product_tests"]
    return FROZEN.get(action)


def now():
    return datetime.now(UTC).isoformat(timespec="seconds")


def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def git(directory, *args):
    result = subprocess.run(
        ["git", "--no-optional-locks", "-C", str(directory), *map(str, args)],
        env=os.environ
        | {"GIT_ALLOW_PROTOCOL": "file", "GIT_TERMINAL_PROMPT": "0", "GIT_NO_LAZY_FETCH": "1"},
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        timeout=60,
        check=True,
    )
    return result.stdout.strip()


def pin(root, expected):
    if not re.fullmatch(r"[0-9a-f]{40}", expected):
        raise CheckError("FULL_COMMIT_REQUIRED")
    if git(root, "rev-parse", "--verify", "HEAD").decode() != expected:
        raise CheckError("COMMIT_MISMATCH")
    if git(root, "status", "--porcelain=v1", "--untracked-files=all", "--ignore-submodules=none"):
        raise CheckError("CHECKOUT_HAS_LOCAL_CHANGES")
    inputs = {}
    for name in INPUTS:
        path = root / name
        git(root, "ls-files", "--error-unmatch", "--", name)
        if path.is_symlink() or not path.is_file():
            raise CheckError("EVALUATION_INPUT_MISSING")
        inputs[name] = sha(path)
    return inputs


def isolated_tree(root, work, commit):
    # No user hooks, ignored files, build products, private DBs, or client settings are copied.
    tree = work / "source"
    tree.mkdir()
    git(tree, "init", "--quiet", "--template=")
    git(
        tree,
        "fetch",
        "--quiet",
        "--depth=1",
        "--no-tags",
        "--recurse-submodules=no",
        str(root),
        commit,
    )
    git(
        tree,
        "-c",
        "core.autocrlf=false",
        "-c",
        "core.hooksPath=" + str(work / "no-hooks"),
        "checkout",
        "--quiet",
        "--detach",
        commit,
    )
    return tree


def machine(role):
    os_name, arch = platform.system(), platform.machine().lower()
    report = {
        "os": os_name,
        "arch": arch,
        "python": platform.python_version(),
        "sqlite": sqlite3.sqlite_version,
        "os_version": platform.release(),
        "os_matches": False,
        "hardware_match": "UNVERIFIED",
        "kind": "unknown",
    }
    if os.environ.get("GITHUB_ACTIONS") == "true" or os.environ.get("CI", "").lower() in {
        "true",
        "1",
    }:
        report["kind"] = "ci"
        return report
    if os_name == "Darwin":
        report.update(
            os_version=platform.mac_ver()[0],
            kind="macos_native",
            os_matches=role == "mac" and arch == "arm64",
        )
        try:
            output = subprocess.check_output(
                ["/usr/sbin/system_profiler", "-json", "SPHardwareDataType"],
                timeout=12,
                stderr=subprocess.DEVNULL,
            )
            info = json.loads(output)["SPHardwareDataType"][0]
            match = (info.get("chip_type"), info.get("machine_name")) == ("Apple M1", "MacBook Air")
            report["hardware_match"] = "MATCH" if match else "MISMATCH"
        except (OSError, subprocess.SubprocessError, ValueError, KeyError, IndexError):
            pass
    elif os_name == "Windows":
        version = sys.getwindowsversion()
        desktop_os = version.product_type == 1 and version.major == 10 and version.build >= 22000
        report.update(
            os_version=platform.version(),
            kind="windows_native",
            os_matches=role in {"desktop", "laptop"} and arch in {"amd64", "x86_64"} and desktop_os,
        )
        try:
            ps = (
                "$ErrorActionPreference='Stop'; $cpu=(Get-CimInstance Win32_Processor | "
                "Select-Object -First 1).Name; $system=Get-CimInstance Win32_ComputerSystem; "
                "$model=$system.Model; $caption=(Get-CimInstance Win32_OperatingSystem).Caption; "
                "[pscustomobject]@{ryzen=($cpu -match 'Ryzen 5 5600X');ps63=($model -match 'PS63');"
                "win11=($caption -match 'Windows 11');guest=(($model+' '+$system.Manufacturer) "
                "-match 'Virtual Machine|VirtualBox|VMware|QEMU|KVM|Parallels|Xen|HVM domU')} | "
                "ConvertTo-Json -Compress"
            )
            flags = json.loads(
                subprocess.check_output(
                    ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", ps],
                    stderr=subprocess.DEVNULL,
                    timeout=12,
                )
            )
            if flags["guest"]:
                report.update(kind="windows_vm", os_matches=False)
            if not flags["win11"]:
                report["os_matches"] = False
            match = flags["ryzen"] is True if role == "desktop" else flags["ps63"] is True
            report["hardware_match"] = "MATCH" if match else "MISMATCH"
        except (OSError, subprocess.SubprocessError, ValueError, KeyError):
            pass
    elif os_name == "Linux":
        try:
            distro = platform.freedesktop_os_release()
        except OSError:
            distro = {}
        wsl = "microsoft" in platform.release().lower() or bool(os.environ.get("WSL_INTEROP"))
        report.update(distribution=distro.get("ID"), os_version=distro.get("VERSION_ID"))
        if wsl:
            report["kind"] = "wsl"
            return report
        try:

            def detector(flag):
                p = subprocess.run(["systemd-detect-virt", flag], capture_output=True, timeout=5)
                return p.returncode == 0

            if detector("--container"):
                report["kind"] = "container"
            elif detector("--vm"):
                report["kind"] = "ubuntu_vm"
                # The guest can identify its hypervisor. Pairing it to the MSI host is attested separately.
                report["hardware_match"] = "GUEST_VERIFIED_HOST_OPERATOR_ATTESTED"
            else:
                report["kind"] = "linux_native"
        except (OSError, subprocess.SubprocessError):
            pass
        report["os_matches"] = (
            role == "ubuntu-vm"
            and report["kind"] == "ubuntu_vm"
            and distro.get("ID") == "ubuntu"
            and arch in {"amd64", "x86_64"}
        )
    return report


def environment(home, data):
    # Only transport/OS necessities propagate. No model, Git, or CHIRON credentials enter children.
    names = {
        "PATH",
        "SYSTEMROOT",
        "SYSTEMDRIVE",
        "WINDIR",
        "COMSPEC",
        "PATHEXT",
        "PROGRAMFILES",
        "PROGRAMFILES(X86)",
        "COMMONPROGRAMFILES",
        "LANG",
        "LC_ALL",
        "TZ",
        "SSL_CERT_FILE",
        "SSL_CERT_DIR",
        "HTTPS_PROXY",
        "HTTP_PROXY",
        "NO_PROXY",
        "ALL_PROXY",
        "TMP",
        "TEMP",
        "TMPDIR",
    }
    env = {k: v for k, v in os.environ.items() if k.upper() in names}
    for key, path in {
        "HOME": home,
        "USERPROFILE": home,
        "LOCALAPPDATA": home / "local",
        "APPDATA": home / "roaming",
        "XDG_CONFIG_HOME": home / "config",
        "XDG_DATA_HOME": home / "data",
        "XDG_CACHE_HOME": home / "cache",
        "CODEX_HOME": home / "codex",
        "CLAUDE_CONFIG_DIR": home / "claude",
        "GEMINI_CLI_HOME": home / "gemini",
        "CHIRON_DATA_DIR": data,
    }.items():
        path.mkdir(parents=True, exist_ok=True)
        env[key] = str(path)
    env.update(
        PYTHONUTF8="1",
        PYTHONIOENCODING="utf-8",
        PYTHONDONTWRITEBYTECODE="1",
        PIP_CONFIG_FILE=os.devnull,
        PIP_DISABLE_PIP_VERSION_CHECK="1",
    )
    return env


def execute(python, script, args, tree, env, *, result_file=None, timeout=240):
    # The installer's entry point imports sibling modules. Keep its verified script directory,
    # while excluding user packages and Python environment settings.
    cmd = [str(python), "-E", "-s", "-B", "-X", "utf8", str(tree / script), *map(str, args)]
    p = subprocess.run(cmd, cwd=tree, env=env, capture_output=True, timeout=timeout)
    try:
        value = json.loads(result_file.read_bytes() if result_file is not None else p.stdout)
        if not isinstance(value, dict):
            raise ValueError
    except (OSError, ValueError):
        # The installer may emit paths and index addresses. Retain only known failure categories.
        diagnostics = p.stderr[-32_768:].lower()
        for signal, reason in (
            (b"offline checkout build requires", "OFFLINE_BUILD_BACKEND_MISSING"),
            (b"missing or untrusted", "WHEELHOUSE_INCOMPLETE"),
            (b"wheel is unavailable", "WHEEL_UNAVAILABLE_FOR_INTERPRETER"),
            (b"unexpected wheel hash", "WHEEL_DIGEST_MISMATCH"),
            (b"did not match its trusted hash", "WHEEL_DIGEST_MISMATCH"),
            (b"modulenotfounderror", "PYTHON_MODULE_UNAVAILABLE"),
            (b"permission denied", "LOCAL_PERMISSION_DENIED"),
        ):
            if signal in diagnostics:
                raise CheckError(reason) from None
        raise CheckError(f"PROCESS_RESULT_UNAVAILABLE_EXIT_{p.returncode}") from None
    return p.returncode, value


def required(condition, code):
    if not condition:
        raise CheckError(code)


def check_protocol(payload, transport):
    if payload.get("status") == "BLOCKED":
        return {"status": "BLOCKED", "reason": "SOCKET_BIND_BLOCKED"}
    stdio = transport == "stdio"
    called = payload.get("called_tools" if stdio else "tools", [])
    sessions = payload.get("initialized_sessions" if stdio else "initialized_clients")
    scope = payload.get("transport" if stdio else "scope")
    required(
        set(called) == TOOLS
        and sessions == 2
        and payload.get("same_notice_after_reconnect") is True
        and payload.get("stored_unique_opportunities") == 218
        and bool(payload.get("protocol_version"))
        and scope == ("stdio" if stdio else "tcp_loopback")
        and (payload.get("ok") is True if stdio else payload.get("graceful_shutdown") is True),
        "PROTOCOL_CONTRACT_FAILED",
    )
    return {
        "status": "PASSED",
        "transport": scope,
        "called_tools": sorted(called),
        "sessions": sessions,
        "protocol": payload["protocol_version"],
        "sample_records": 218,
        "same_id_on_reconnect": True,
    }


class Measurements:
    def __init__(self, args, work, tree):
        self.args, self.work, self.tree = args, work, tree
        self.data = work / "한글 자료"
        self.prefix = work / "runtime"
        self.python = (
            self.prefix / "venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
        )
        self.env = environment(work / "profile", self.data)
        self.bootstrap_only = False

    def call(self, script, args=(), *, installed=True, file=None, timeout=240):
        return execute(
            self.python if installed and not self.bootstrap_only else sys.executable,
            script,
            args,
            self.tree,
            self.env,
            result_file=file,
            timeout=timeout,
        )

    def install(self):
        args = [
            "install",
            "--profile",
            "mcp",
            "--prefix",
            self.prefix,
            "--data-dir",
            self.data,
            "--source",
            self.tree,
            "--client-home",
            self.work / "profile",
        ]
        if self.args.wheel:
            version = tomllib.loads((self.tree / "pyproject.toml").read_text("utf-8"))["project"][
                "version"
            ]
            name = f"project_chiron-{version}-py3-none-any.whl"
            required(
                self.args.wheel.name == name and sha(self.args.wheel) == self.args.wheel_sha256,
                "WHEEL_IDENTITY_MISMATCH",
            )
            dist = self.tree / "dist"
            dist.mkdir(exist_ok=True)
            shutil.copyfile(self.args.wheel, dist / name)
            args += ["--sha256", self.args.wheel_sha256]
        if self.args.wheelhouse:
            required(
                sha(self.args.wheelhouse / "requirements.lock") == self.args.lock_sha256,
                "WHEELHOUSE_LOCK_MISMATCH",
            )
            args += [
                "--offline",
                "--wheelhouse",
                self.args.wheelhouse,
                "--lock-sha256",
                self.args.lock_sha256,
            ]
        code, state = self.call("scripts/install.py", args, installed=False, timeout=720)
        required(
            code == 0 and state.get("installed") is True and self.python.is_file(),
            "MANAGED_INSTALL_FAILED",
        )
        revision = state["state"]["generation"]
        required(re.fullmatch(r"[0-9a-f]{32}", revision), "INVALID_INSTALL_GENERATION")
        self.generation_python = (
            self.prefix
            / "generations"
            / revision
            / "env"
            / self.python.relative_to(self.prefix / "venv")
        )
        required(self.generation_python.is_file(), "MISSING_GENERATION_INTERPRETER")
        return {
            key: state["state"].get(key) for key in ("profile", "version", "sha256", "offline")
        } | {
            "status": "PASSED",
            "clean_temp_prefix": True,
            "lock_sha256": self.args.lock_sha256,
        }

    def sample(self):
        # Use the long-standing identity gate without importing the execution checkout.
        sys.path.insert(0, str(self.tree / "scripts"))
        try:
            from ci_compatibility import identity

            checked = identity(self.data / "public.sqlite3")
        finally:
            sys.path.pop(0)
        required(not (self.data / "private.sqlite3").exists(), "UNEXPECTED_PRIVATE_DATABASE")
        return {"status": "PASSED", **checked}

    def stdio(self):
        code, result = self.call(
            "scripts/install.py", ["doctor", "--prefix", self.prefix], installed=False, timeout=240
        )
        required(code == 0 and result.get("ok") is True, "MANAGED_DOCTOR_FAILED")
        diagnostic = result["diagnostic"]
        return check_protocol(diagnostic["probe"], "stdio") | {
            "mcp_sdk": diagnostic["checks"]["mcp_sdk"]["installed"],
        }

    def rest(self):
        # verify_environment.loopback accepts the seeded public DB and also checks detail identity.
        check = (
            "import json,pathlib,sys;sys.path.insert(0,sys.argv[1]);"
            "from verify_environment import loopback;"
            "print(json.dumps(loopback(pathlib.Path(sys.argv[2]),sys.argv[3])))"
        )
        first_id = json.loads((self.tree / INPUTS[-1]).read_bytes())[0][0]
        p = subprocess.run(
            [
                str(self.python),
                "-I",
                "-B",
                "-X",
                "utf8",
                "-c",
                check,
                str(self.tree / "scripts"),
                str(self.data),
                first_id,
            ],
            cwd=self.tree,
            capture_output=True,
            env=self.env,
            timeout=30,
            check=True,
        )
        result = json.loads(p.stdout)
        if result.get("status") != "BLOCKED":
            required(
                result.get("status") == "PASSED" and len(result.get("requests", {})) == 3,
                "REST_CONTRACT_FAILED",
            )
        return result

    def http(self):
        code, result = self.call(
            "scripts/verify_remote_mcp.py", ["--transport", "tcp", "--data-dir", self.data]
        )
        required(
            code == 0 or (code == 2 and result.get("status") == "BLOCKED"), "HTTP_PROBE_FAILED"
        )
        return check_protocol(result, "http")

    def regression_suite(self):
        output = self.work / "suite.json"
        # Package tests create their own venv using site.getsitepackages(). The stable launcher
        # routes imports at runtime, while the installed generation advertises its real site path.
        code, result = execute(
            self.generation_python,
            "scripts/ci_compatibility.py",
            ["--suite", "dev", "--output", output],
            self.tree,
            self.env,
            result_file=output,
            timeout=900,
        )
        required(result.get("ran", 0) >= 305, "BASELINE_TESTS_MISSING")
        return dict(
            status="PASSED" if code == 0 and result.get("ok") is True else "FAILED",
            ran=result["ran"],
            passed=result["passed"],
            skipped=len(result["skipped"]),
            failures=result["failures"],
            unexpected_skips=result["unexpected_skips"],
        )

    def registered_pilot(self):
        probe = Path(__file__).with_name("rc4_collection_probe.py")
        code, payload = execute(
            self.python if self.python.exists() else sys.executable,
            probe,
            ["--product", self.tree],
            self.tree,
            self.env,
            timeout=150,
        )
        required(code == 0 and payload.get("mode") == "direct_https", "PILOT_REPORT_INVALID")
        return payload

    def panel(self, name):
        output = self.work / (name + ".json")
        code, result = self.call(
            "benchmarks/hardening_022/verify_collection.py",
            ["--panel", name, "--output", output],
            file=output,
            timeout=1200,
        )
        status = result.get("status")
        panel_path = INPUTS[0 if name == "independent" else 1]
        required(
            status in {"PASSED", "PARTIAL", "FAILED", "BLOCKED"}
            and code == {"PASSED": 0, "PARTIAL": 1, "FAILED": 1, "BLOCKED": 2}[status]
            and result.get("mode") == "direct_https"
            and result.get("panel") == name
            and result.get("panel_sha256") == sha(self.tree / panel_path)
            and result.get("git_commit") == self.args.commit
            and isinstance(result.get("metrics"), dict),
            "COLLECTION_REPORT_MISMATCH",
        )
        return {
            k: result[k]
            for k in (
                "status",
                "mode",
                "panel",
                "panel_sha256",
                "metrics",
                "schools",
                "scope",
                "started_at",
                "finished_at",
            )
        }

    def synthetic_repair(self):
        out = self.work / "repair.json"
        code, result = self.call(
            "benchmarks/operational/repair_matrix.py", ["--output", out], file=out
        )
        return {
            "status": "PASSED"
            if code == 0 and 0 < result["total"] == result["passed"]
            else "FAILED",
            "mode": result["mode"],
            "passed": result["passed"],
            "total": result["total"],
        }

    def synthetic_soak(self):
        seconds = self.args.soak_hours * 3600 if self.args.soak_hours else 30
        code, result = self.call(
            "benchmarks/operational/soak.py", ["--seconds", seconds], timeout=seconds + 180
        )
        return {
            k: result[k]
            for k in (
                "duration_requested_seconds",
                "workload_elapsed_seconds",
                "completed_24h",
                "operations",
                "crash_recovery",
                "external_api_calls",
            )
        } | {
            "status": "PASSED" if code == 0 and result["ok"] else "FAILED",
            "mode": "synthetic",
        }


def plan(role, schema=SCHEMA):
    pilot = ("registered_pilot",) if schema in FROZEN_SCHEMAS and role in {"mac", "desktop"} else ()
    return BASE + pilot + (DESKTOP if role == "desktop" else ())


def check_native_lock(directory, lock_sha):
    required(sha(directory / "requirements.lock") == lock_sha, "WHEELHOUSE_LOCK_MISMATCH")
    target = directory / "target.json"
    if target.is_file():
        meta = json.loads(target.read_bytes())
        matches = (
            isinstance(meta, dict)
            and meta.get("lock_sha256") == lock_sha
            and meta.get("os") == platform.system()
            and str(meta.get("architecture")).lower() == platform.machine().lower()
            and tuple(str(meta.get("python")).split(".")[:2]) == platform.python_version_tuple()[:2]
        )
    else:
        # The sealed rc4 Mac kit predates target.json. Only this measured lock/ABI is exempt.
        matches = (
            lock_sha == RC4_MAC_LOCK
            and platform.system() == "Darwin"
            and platform.machine() == "arm64"
            and sys.implementation.cache_tag == "cpython-314"
        )
    required(matches, "NATIVE_WHEELHOUSE_TARGET_MISMATCH")


def panel_prerequisite(stages, expand):
    if not expand:
        return {"status": "NOT_TESTED", "reason": "EXPANSION_NOT_REQUESTED"}
    if stages["registered_pilot"]["status"] != "PASSED":
        return {"status": "BLOCKED", "reason": "REGISTERED_PILOT_INCOMPLETE"}
    return None


def verdict(states):
    if all(x == "PASSED" for x in states):
        return "PASSED"
    if "FAILED" in states:
        return "FAILED"
    return "PARTIAL" if any(x in {"PASSED", "PARTIAL"} for x in states) else "BLOCKED"


def error_code(exc):
    if isinstance(exc, CheckError):
        return str(exc)
    return type(exc).__name__


class ReportFile:
    """Own just one new file and replace its complete JSON after each completed stage."""

    def __init__(self, path):
        self.path = path.resolve()
        if self.path.is_relative_to(ROOT):
            raise CheckError("CHOOSE_OUTPUT_OUTSIDE_CHECKOUT")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("x", encoding="utf-8") as out:
            out.write('{"status":"STARTING"}\n')

    def save(self, payload):
        with tempfile.NamedTemporaryFile(
            dir=self.path.parent, mode="w", delete=False, encoding="utf-8"
        ) as tmp:
            json.dump(payload, tmp, ensure_ascii=False, indent=2, allow_nan=False)
            tmp.write("\n")
        os.replace(tmp.name, self.path)


def verify(args, dest):
    frozen = frozen_profile(getattr(args, "action", None))
    schema = frozen[0] if frozen else SCHEMA
    stages = {k: {"status": "NOT_TESTED"} for k in plan(args.role, schema)}
    report = {
        "schema": schema,
        "role": args.role,
        "commit": args.commit,
        "started_at": now(),
        "status": "RUNNING",
        "host": {},
        "inputs": {},
        "stages": stages,
    }
    dest.save(report)
    try:
        if not frozen:
            report["inputs"] = pin(ROOT, args.commit)
        else:
            report["quality_tools"] = {
                name: sha(Path(__file__).with_name(name))
                for name in ("verify_device.py", "rc4_collection_probe.py")
            }
            report["python_abi"] = sys.implementation.cache_tag
            report["expansion_requested"] = args.expand
            report["package_input"] = (
                "recorded_qa_wheel" if args.wheel else "build_from_product_commit"
            )
        required(os.environ.get("CHIRON_FREEZE") != "1", "VERIFICATION_FROZEN")
        host = report["host"] = machine(args.role)
        dest.save(report)
        required(
            host["os_matches"] and host["hardware_match"] != "MISMATCH", "DEVICE_ROLE_MISMATCH"
        )
        with tempfile.TemporaryDirectory(prefix="chiron-device-") as folder:
            work = Path(folder)
            tree = isolated_tree(args.source if frozen else ROOT, work, args.commit)
            inputs = pin(tree, args.commit)
            if frozen:
                report["inputs"] = inputs
                dest.save(report)
                if schema in QA_SCHEMAS:
                    required(
                        sys.implementation.name == "cpython"
                        and struct.calcsize("P") == 8
                        and not sysconfig.get_config_var("Py_GIL_DISABLED"),
                        "UNSUPPORTED_CPYTHON_ABI",
                    )
                    required(
                        args.wheel.is_file() and sha(args.wheel) == frozen[2],
                        "RC6_QA_WHEEL_REQUIRED"
                        if schema == RC6_SCHEMA
                        else "ALPHA_QA_WHEEL_REQUIRED",
                    )
                if args.role == "ubuntu-vm":
                    required(args.msi_host_attested, "MSI_HOST_ATTESTATION_REQUIRED")
                if args.wheelhouse:
                    check_native_lock(args.wheelhouse, args.lock_sha256)
            else:
                required(inputs == report["inputs"], "INPUT_DIGEST_MISMATCH")
            checks = Measurements(args, work, tree)
            for stage in stages:
                tick = time.monotonic()
                checks.bootstrap_only = stages["install"]["status"] == "FAILED"
                prerequisite = (
                    panel_prerequisite(stages, args.expand)
                    if frozen and stage.startswith("direct_")
                    else None
                )
                if prerequisite:
                    stages[stage] = prerequisite
                elif (
                    stage in BASE[1:] or (schema in QA_SCHEMAS and stage != "install")
                ) and stages["install"]["status"] != "PASSED":
                    stages[stage] = {"status": "BLOCKED", "reason": "INSTALL_REQUIRED"}
                else:
                    try:
                        if stage.startswith("direct_"):
                            value = checks.panel(stage.removeprefix("direct_"))
                        else:
                            value = getattr(checks, stage)()
                        required(value.get("status") in STATUSES, "INVALID_STAGE_STATUS")
                        if frozen and stage == "regression_suite" and value.get("ran") != frozen[3]:
                            value.update(
                                status="FAILED",
                                reason={
                                    RC4_SCHEMA: "RC4_SUITE_COUNT_MISMATCH",
                                    RC6_SCHEMA: "RC6_SUITE_COUNT_MISMATCH",
                                    ALPHA_SCHEMA: "ALPHA_SUITE_COUNT_MISMATCH",
                                }[schema],
                            )
                        if schema in QA_SCHEMAS and stage in {"sample", "stdio", "rest", "http"}:
                            value["data_source"] = "stored_qa_snapshot"
                        stages[stage] = value
                        if checks.bootstrap_only:
                            stages[stage]["interpreter"] = "bootstrap_after_install_failure"
                    except (
                        OSError,
                        ValueError,
                        KeyError,
                        TypeError,
                        ImportError,
                        subprocess.SubprocessError,
                        CheckError,
                    ) as exc:
                        stages[stage] = {"status": "FAILED", "reason": error_code(exc)}
                stages[stage]["seconds"] = round(time.monotonic() - tick, 3)
                print(f"{stage}: {stages[stage]['status']}", file=sys.stderr, flush=True)
                dest.save(report)
        report["status"] = verdict(
            [
                it["status"]
                for it in stages.values()
                if it.get("reason") != "EXPANSION_NOT_REQUESTED"
            ]
        )
        if host["hardware_match"] == "UNVERIFIED" and report["status"] == "PASSED":
            report.update(status="PARTIAL", reason="DEVICE_MODEL_UNCONFIRMED")
    except (CheckError, OSError, ValueError, subprocess.SubprocessError) as exc:
        report.update(status="BLOCKED", reason=error_code(exc))
    except KeyboardInterrupt:
        report.update(status="PARTIAL", reason="OPERATOR_INTERRUPTED")
    finally:
        report.update(finished_at=now())
        dest.save(report)
    return report["status"]


def compare(files):
    devices, commit, inputs, wheels, schema, quality_tools = {}, None, None, set(), None, None
    for path in files:
        report = json.loads(path.read_bytes())
        role, stages = report.get("role"), report.get("stages")
        required(
            report.get("schema") in {SCHEMA, *FROZEN_SCHEMAS}
            and role in ROLES
            and role not in devices
            and report.get("status") in STATUSES
            and report.get("finished_at"),
            "INVALID_OR_DUPLICATE_REPORT",
        )
        required(
            re.fullmatch(r"[0-9a-f]{40}", report.get("commit", ""))
            and isinstance(report.get("inputs"), dict)
            and set(report["inputs"]) == set(INPUTS)
            and all(
                isinstance(x, str) and re.fullmatch(r"[0-9a-f]{64}", x)
                for x in report["inputs"].values()
            ),
            "REPORT_HAS_NO_VERIFIED_PIN",
        )
        schema = schema or report["schema"]
        required(report["schema"] == schema, "DIFFERENT_DEVICE_REPORT_SCHEMAS")
        if schema in FROZEN_SCHEMAS:
            action = {RC4_SCHEMA: "run-rc4", RC6_SCHEMA: "run-rc6", ALPHA_SCHEMA: "run-031"}[schema]
            _, expected_commit, expected_wheel, expected_tests = frozen_profile(action)
            scripts = report.get("quality_tools")
            required(
                report["commit"] == expected_commit
                and isinstance(scripts, dict)
                and set(scripts) == {"verify_device.py", "rc4_collection_probe.py"}
                and all(re.fullmatch(r"[a-f0-9]{64}", d) for d in scripts.values())
                and (quality_tools is None or scripts == quality_tools),
                "DIFFERENT_QUALITY_TOOLS",
            )
            quality_tools = scripts
        commit = commit or report["commit"]
        inputs = inputs or report["inputs"]
        required(
            (commit, inputs) == (report["commit"], report["inputs"]), "DIFFERENT_COMMIT_OR_INPUTS"
        )
        required(
            isinstance(stages, dict)
            and set(stages) == set(plan(role, schema))
            and all(isinstance(x, dict) and x.get("status") in STATUSES for x in stages.values()),
            "INCOMPLETE_STAGE_RECORD",
        )
        if schema in QA_SCHEMAS:
            for stage in ("sample", "stdio", "rest", "http"):
                if stages[stage]["status"] == "PASSED":
                    required(
                        stages[stage].get("data_source") == "stored_qa_snapshot",
                        "UNIDENTIFIED_SNAPSHOT",
                    )
            for stage in ("registered_pilot", "direct_regression", "direct_independent"):
                if stages.get(stage, {}).get("status") == "PASSED":
                    required(
                        stages[stage].get("mode") == "direct_https", "UNIDENTIFIED_DIRECT_CAPTURE"
                    )
            if stages["regression_suite"]["status"] == "PASSED":
                required(
                    stages["regression_suite"].get("ran") == expected_tests,
                    "RC6_SUITE_COUNT_MISMATCH"
                    if schema == RC6_SCHEMA
                    else "ALPHA_SUITE_COUNT_MISMATCH",
                )
        host = report.get("host", {})
        if report["status"] == "PASSED":
            required(
                host.get("os_matches") is True
                and host.get("hardware_match") in {"MATCH", "GUEST_VERIFIED_HOST_OPERATOR_ATTESTED"}
                and all(
                    x["status"] == "PASSED"
                    or (
                        schema in FROZEN_SCHEMAS
                        and stage.startswith("direct_")
                        and report.get("expansion_requested") is False
                        and x.get("status") == "NOT_TESTED"
                        and x.get("reason") == "EXPANSION_NOT_REQUESTED"
                    )
                    for stage, x in stages.items()
                ),
                "UNSUPPORTED_PASS",
            )
        if stages["install"]["status"] == "PASSED":
            wheel_sha = stages["install"].get("sha256")
            required(
                isinstance(wheel_sha, str) and re.fullmatch(r"[0-9a-f]{64}", wheel_sha),
                "INSTALLED_WHEEL_HASH_MISSING",
            )
            if schema in QA_SCHEMAS:
                required(
                    wheel_sha == expected_wheel,
                    "RC6_QA_WHEEL_REQUIRED" if schema == RC6_SCHEMA else "ALPHA_QA_WHEEL_REQUIRED",
                )
            wheels.add(wheel_sha)
        devices[role] = {
            "status": report["status"],
            "host": host,
            "stages": {k: v["status"] for k, v in stages.items()},
            "report_sha256": sha(path),
        }
    for role in ROLES:
        devices.setdefault(role, {"status": "NOT_TESTED"})
    return {
        "schema": "chiron.device-comparison/1",
        "commit": commit,
        "inputs": inputs,
        "distinct_installed_wheel_hashes": sorted(wheels),
        "status": verdict([row["status"] for row in devices.values()]),
        "devices": devices,
        "client_matrix": "SEPARATE_EVIDENCE_REQUIRED",
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    run = commands.add_parser("run")
    run.add_argument("--role", choices=ROLES, required=True)
    run.add_argument("--commit", required=True, help="Complete 40-character approved commit")
    run.add_argument("--wheel", type=Path, help="Candidate wheel copied alongside the local bundle")
    run.add_argument("--wheel-sha256")
    run.add_argument("--wheelhouse", type=Path)
    run.add_argument("--lock-sha256")
    run.add_argument("--soak-hours", type=int, choices=range(1, 25), metavar="1..24")
    frozen_commands = []
    for action in (*FROZEN, "run-031"):
        cmd = commands.add_parser(action, help="Measure a fresh snapshot of the pinned product")
        frozen_commands.append(cmd)
        cmd.add_argument(
            "--source", type=Path, default=ROOT, help="Local Git clone or kit source.git"
        )
        cmd.add_argument("--role", required=True, choices=ROLES)
        cmd.add_argument(
            "--wheel", type=Path, required=action != "run-rc4", help="Original QA wheel"
        )
        cmd.add_argument("--wheelhouse", type=Path)
        cmd.add_argument("--lock-sha256")
        cmd.add_argument(
            "--expand", action="store_true", help="Desktop panels after a complete pilot"
        )
        cmd.add_argument(
            "--msi-host-attested", action="store_true", help="Owner confirmed PS63 hosts this VM"
        )
        cmd.add_argument("--soak-hours", type=int, choices=range(1, 25), metavar="1..24")
    merge = commands.add_parser("compare")
    merge.add_argument("reports", type=Path, nargs="+")
    for cmd in (run, *frozen_commands, merge):
        cmd.add_argument(
            "--output", type=Path, required=True, help="New JSON path outside checkout"
        )
    args = parser.parse_args(argv)
    if args.action in {*FROZEN, "run-031"}:
        try:
            _, args.commit, wheel_sha, _ = frozen_profile(args.action)
        except (OSError, ValueError, KeyError, TypeError, CheckError):
            parser.error(
                "The validation checkout or device kit is missing its verified product pin"
            )
        args.source = args.source.expanduser().resolve(strict=True)
        args.wheel_sha256 = wheel_sha if args.wheel else None
        if args.expand and args.role != "desktop":
            parser.error("--expand is available on the Windows desktop")
    if args.action != "compare":
        if bool(args.wheel) != bool(args.wheel_sha256) or bool(args.wheelhouse) != bool(
            args.lock_sha256
        ):
            parser.error("supply each artifact together with its trusted SHA-256")
        if any(
            x and not re.fullmatch(r"[0-9a-fA-F]{64}", x)
            for x in (args.wheel_sha256, args.lock_sha256)
        ):
            parser.error("expected 64 hexadecimal digits")
        args.wheel_sha256 = args.wheel_sha256 and args.wheel_sha256.lower()
        args.lock_sha256 = args.lock_sha256 and args.lock_sha256.lower()
        args.wheelhouse = args.wheelhouse and args.wheelhouse.resolve()
        if args.soak_hours and args.role != "desktop":
            parser.error("--soak-hours selects the owner Windows desktop workload")
    try:
        if args.action == "compare":
            report = compare(args.reports)
            ReportFile(args.output).save(report)
            status = report["status"]
        else:
            status = verify(args, ReportFile(args.output))
    except (CheckError, OSError, KeyError, TypeError, ValueError) as exc:
        print(error_code(exc), file=sys.stderr)
        return 2
    print(status)
    return {"PASSED": 0, "PARTIAL": 1, "FAILED": 1, "BLOCKED": 2}[status]


if __name__ == "__main__":
    raise SystemExit(main())

"""One-run release verification. All databases and decoded pages live on the disposable runner."""

import argparse
import hashlib
import json
import os
import platform
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
BASE = Path(os.environ.get("RUNNER_TEMP", tempfile.gettempdir())) / "chiron-022-check"
ROOT = BASE / "candidate"
DATA = BASE / "공고 표본"
WHEEL = HERE / "project_chiron-0.2.2rc1-py3-none-any.whl"
WHEEL_HASH = "a804e0acca1a6687579b5d17de1c17a7d7475a9bfac8779db5ef554cdd91d779"
COMMIT = "205b84e64686ad143557c576ce41c15b857a3474"
IDENTITY = "95d591a202f47514676c342a0904b262b93d08509ffd2d9f228a8010e58a22a8"


def digest(data):
    return hashlib.sha256(data).hexdigest()


def require(condition, message):
    if not condition:
        raise ValueError(message)


def emit(stage, result):
    row = {"stage": stage, "at": datetime.now(UTC).isoformat(timespec="seconds"), **result}
    line = json.dumps(row, ensure_ascii=False, separators=(",", ":"))
    print("CHIRON_RESULT " + line, flush=True)
    if summary := os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(summary, "a", encoding="utf-8") as stream:
            stream.write("\n```json\n" + line + "\n```\n")
    return row


def prepare():
    manifest = json.loads((HERE / "inputs.json").read_bytes())
    require(
        manifest["release_commit"] == COMMIT and digest(WHEEL.read_bytes()) == WHEEL_HASH,
        "Candidate release identity mismatch",
    )
    ROOT.mkdir(parents=True, exist_ok=False)
    for name, expected in manifest["files"].items():
        target = (ROOT / name).resolve()
        require(target.is_relative_to(ROOT.resolve()), "Invalid input path")
        data = (HERE / Path(name).name).read_bytes()
        if digest(data) != expected:
            data = data.replace(b"\r\n", b"\n")
        require(digest(data) == expected, "Release script or test fixture differs from Git")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    with ZipFile(WHEEL) as z:
        for name in z.namelist():
            if name.endswith("/"):
                continue
            if name.startswith("chiron/"):
                target = ROOT / "src" / name
            elif ".data/data/share/project-chiron/" in name:
                target = ROOT / name.split(".data/data/share/project-chiron/", 1)[1]
            else:
                continue
            require(target.resolve().is_relative_to(ROOT.resolve()), "Wheel member outside scratch")
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(z.read(name))
    for src in ("field_panel.json", "schools.py"):
        shutil.copyfile(HERE / src, ROOT / "benchmarks/operational" / src)
    return dict(
        status="PASSED",
        commit=COMMIT,
        wheel_sha256=WHEEL_HASH,
        runner=os.environ.get("RUNNER_OS"),
        os=platform.system(),
        build=platform.release(),
        arch=platform.machine(),
        python=platform.python_version(),
        sqlite=sqlite3.sqlite_version,
    )


def json_process(cmd, timeout=150):
    env = dict(os.environ, PYTHONUTF8="1", PYTHONIOENCODING="utf-8")
    run = subprocess.run(
        list(map(str, cmd)),
        cwd=BASE,
        env=env,
        capture_output=True,
        timeout=timeout,
        encoding="utf-8",
        errors="replace",
    )
    for blob in (run.stdout, run.stderr):
        try:
            result = json.loads(blob)
        except ValueError:
            continue
        if isinstance(result, dict):
            if run.returncode and result.get("status") not in {"BLOCKED", "FAILED"}:
                break
            return result
    # Use small error classes only. Installer/pip output can contain home paths or remote text.
    joined = (run.stderr + run.stdout).lower()
    markers = (
        "no matching distribution",
        "requires-python",
        "wheel",
        "permission",
        "winerror",
        "charmap",
        "encoding",
        "timeout",
        "certificate",
        "ssl",
        "database",
        "pip",
        "probe",
        "access is denied",
        "no module named",
        "file name too long",
    )
    details = [m for m in markers if m in joined]
    raise RuntimeError(f"child exit {run.returncode} ({', '.join(details) or 'invalid result'})")


def program(profile):
    return Path((BASE / (profile + "-python.txt")).read_text(encoding="utf-8"))


def install(profile):
    prefix = BASE / (profile + "-env")
    args = [
        sys.executable,
        ROOT / "scripts/install.py",
        "install",
        "--source",
        WHEEL,
        "--sha256",
        WHEEL_HASH,
        "--profile",
        profile,
        "--prefix",
        prefix,
        "--data-dir",
        DATA,
        "--client-home",
        BASE / "client-home",
        "--project-dir",
        BASE,
        "--yes",
        "--json",
    ]
    report = json_process(args, timeout=300)
    selected = Path(report["python"])
    require(selected.is_file(), "Installer did not create the runtime")
    (BASE / (profile + "-python.txt")).write_text(str(selected), encoding="utf-8")
    with closing(
        sqlite3.connect((DATA / "public.sqlite3").resolve().as_uri() + "?mode=ro", uri=True)
    ) as db:
        pairs = list(db.execute("SELECT id, canonical_url FROM opportunities ORDER BY id"))
    actual = digest("".join(f"{key}\t{url}\n" for key, url in pairs).encode())
    require(len(pairs) == 218 and actual == IDENTITY, "Lost public ID/URL identity")
    require(not (DATA / "private.sqlite3").exists(), "Public install opened private storage")
    return dict(status="PASSED", profile=profile, restored=len(pairs), id_url_sha256=actual)


def sdk_program():
    if (BASE / "mcp-python.txt").exists():
        return program("mcp"), "managed"
    # Independently test the ordinary wheel route when a managed install failed.
    # The failed installation remains recorded as a separate failing CI step.
    import venv

    target = BASE / "wheel-sdk"
    selected = target / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    venv.EnvBuilder(with_pip=True).create(target)
    pip = [
        str(selected),
        "-m",
        "pip",
        "--isolated",
        "install",
        "--only-binary=:all:",
        "--index-url",
        "https://pypi.org/simple",
        "-c",
        str(ROOT / "configs/distribution-constraints.txt"),
        str(WHEEL) + "[mcp]",
    ]
    result = subprocess.run(pip, cwd=BASE, capture_output=True, timeout=160)
    require(result.returncode == 0, "Standalone wheel SDK installation failed")
    return selected, "wheel"


def rest():
    sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "src")]
    from verify_environment import loopback

    from chiron.sample import initialize

    if not (DATA / "public.sqlite3").is_file():
        initialize(DATA)
    with closing(
        sqlite3.connect((DATA / "public.sqlite3").resolve().as_uri() + "?mode=ro", uri=True)
    ) as db:
        key = db.execute("SELECT id FROM opportunities ORDER BY id LIMIT 1").fetchone()[0]
    return loopback(DATA, key)


def wire():
    selected, route = sdk_program()
    (BASE / "wire-python.txt").write_text(str(selected), encoding="utf-8")
    outcomes = []
    # Each transport is exercised even if the other fails.
    for name in ("stdio", "streamable_http"):
        try:
            if name == "stdio":
                probe = json_process(
                    [
                        selected,
                        "-I",
                        "-m",
                        "chiron",
                        "--data-dir",
                        DATA,
                        "doctor",
                        "--json",
                        "--probe",
                    ]
                )["probe"]
                passed = probe.get("status") == "passed" and probe.get(
                    "same_notice_after_reconnect"
                )
                row = dict(
                    status="PASSED" if passed else "FAILED",
                    tools=len(probe.get("called_tools", [])),
                    sessions=probe.get("initialized_sessions"),
                    protocol=probe.get("protocol_version"),
                )
            else:
                probe = json_process(
                    [
                        selected,
                        "-I",
                        ROOT / "scripts/verify_remote_mcp.py",
                        "--transport",
                        "tcp",
                        "--data-dir",
                        DATA,
                    ]
                )
                row = {
                    key: probe[key]
                    for key in (
                        "status",
                        "scope",
                        "protocol_version",
                        "same_notice_after_reconnect",
                        "graceful_shutdown",
                        "initialized_clients",
                        "reason",
                        "errno",
                    )
                    if key in probe
                }
                row["tools"] = len(probe.get("tools", []))
            if row.get("status") == "PASSED" and row["tools"] != 7:
                row["status"] = "FAILED"
        except Exception as exc:
            row = {"status": "FAILED", "reason": type(exc).__name__}
        outcomes.append(emit(name, dict(row, install_route=route)))
    return dict(
        status="PASSED" if all(r["status"] == "PASSED" for r in outcomes) else "FAILED",
        actual_ai_client="NOT_TESTED",
        natural_language="NOT_TESTED",
    )


def snu():
    selected = program("wire") if (BASE / "wire-python.txt").exists() else sys.executable
    args = [
        selected,
        "-I",
        ROOT / "scripts/verify_environment.py",
        "--source",
        ROOT / "benchmarks/fieldwork/snu/source.json",
        "--rule",
        ROOT / "benchmarks/fieldwork/snu_validated_rule.json",
    ]
    report = json_process(args)
    live = report["direct_https"]
    stages = live["stages"]
    required = ("dns", "tls", "robots", "listing", "detail", "attachment", "sqlite", "mcp_stdio")
    counts = {k: stages[k]["status"] for k in required}
    done = (
        all(s == "PASSED" for s in counts.values())
        and report["rest_loopback"]["status"] == "PASSED"
    )
    return dict(
        status="PASSED" if done else "PARTIAL",
        stages=counts,
        rest=report["rest_loopback"]["status"],
        rest_same_live_id=report["rest_loopback"]
        .get("requests", {})
        .get("live_detail_id", {})
        .get("matched"),
        requests=live["requests"],
        failure=live.get("failure"),
        cause=live.get("cause"),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "stage", choices=("prepare", "core", "mcp", "rest", "wire", "schools", "snu")
    )
    stage = parser.parse_args().stage
    try:
        if stage in ("core", "mcp"):
            report = install(stage)
        elif stage == "schools":
            sys.path[:0] = [str(ROOT / "benchmarks/operational"), str(ROOT / "src")]
            from schools import measure

            report = measure(emit)
        else:
            report = {"prepare": prepare, "rest": rest, "wire": wire, "snu": snu}[stage]()
    except Exception as exc:
        # Foreign pages, secrets, actual records and local paths never enter CI output.
        reason = (
            str(exc)
            if type(exc) in (RuntimeError, ValueError)
            and stage in {"prepare", "core", "mcp", "wire"}
            else type(exc).__name__
        )
        report = {"status": "FAILED", "reason": reason[:140]}
    emit(stage, report)
    raise SystemExit(0 if report["status"] == "PASSED" else 1)

"""Install the frozen development ZIP, create owner data and documents, then upgrade offline."""

import argparse
import json
import os
import platform
import stat
import subprocess
import sys
import sysconfig
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from upgrade import contents, digest, extract_archive, require, snapshot  # noqa: E402

DEV_COMMIT = "7fe10d73b2dfba644bbbfce0615ed1a69fb028f8"
DEV_SHA = "2412f37bcde46525872af56b8c42f5d247e2af444e1e15778aa50c010ecfdfb6"
RC1_COMMIT = "94a33c3032cc7bf48951e8247f6e13b74c0f9f59"
RC1_SHA = "922ed9cba600329840df42189d77b74ad4cc2eea5bc88b5d78d267197a0b69df"
NOTICE = (
    "기업명: 합성계측사\n모집 직무: 파형 점검\n주요 업무: 파형 표본 점검\n"
    "필수 자격: 재학생\nQ1: 파형 표본을 검토한 경험을 설명하세요. (350자 이내)\n"
    "공식 지원 경로: https://example.org/synthetic-application"
)
MATERIAL = (
    "이름: 합성 지원자\n## 파형 점검 실습\n역할: 점검 담당\n"
    "행동: 점검표를 사용하여 파형 표본 12건을 검토하였습니다.\n"
    "팀 성과: 팀은 점검 기준을 정리하였습니다.\n"
)


def file_identity(path):
    info = path.stat()
    require(not path.is_symlink() and (info.st_mode & 0o077) == 0, "Expected private file")
    return (digest(path), info.st_uid, info.st_gid, stat.S_IMODE(info.st_mode))


def probe(data, seed, from_rc1=False):
    # This function runs with the installed venv, never with a source-checkout import.
    import chiron
    from chiron.application_copilot import ApplicationCopilot
    from chiron.core import ChironError
    from chiron.service import Chiron

    require(
        Path(chiron.__file__)
        .resolve()
        .is_relative_to(Path(sysconfig.get_path("purelib")).resolve()),
        "Installed wheel required",
    )
    service = Chiron(data)
    owner = (data / "local-owner.token").read_text().strip()
    app = ApplicationCopilot(service, owner)
    if seed:
        require(
            chiron.__version__ == ("0.4.0rc1" if from_rc1 else "0.4.0.dev0"),
            "Incorrect seed product",
        )
        for name, perm in (
            ("writer", "read_write"),
            ("reader", "read_only"),
            ("revoked", "read_write"),
        ):
            service.memory.grant_client(owner, name, perm, data / (name + ".token"))
        if from_rc1:
            from chiron.copilot_access import set_client_access

            for scope in ("prepare", "writing"):
                service.memory.grant_client(owner, scope, "read_write", data / (scope + ".token"))
                set_client_access(service.memory, owner, scope, scope)
            set_client_access(service.memory, owner, "revoked", "writing")
        service.memory.revoke_client(owner, "revoked")
        service.memory.put_profile(owner, {"enrollment": "enrolled"})
        source = data.parent / "synthetic-portfolio.md"
        source.write_text(MATERIAL, encoding="utf-8")
        app.portfolio.import_file(owner, source, kind="portfolio")
        for fact in app.portfolio.inventory(owner)["facts"]:
            app.portfolio.review_fact(
                owner, fact["id"], status="user_confirmed", expected_version=fact["version"]
            )
        app.start("synthetic", NOTICE, synthetic=True)
        app.analyze("synthetic")
        app.select("synthetic")
        app.generate("synthetic")
        require(
            app.verify("synthetic")["state"] == "DOCUMENTS_VERIFIED", "Invalid old document packet"
        )
    state = app.status("synthetic")
    record = app.portfolio.inventory(owner)
    require(record["sources"] and record["facts"], "Old portfolio unavailable")
    paths = [Path(row["path"]) for row in state["packet"]["files"]]
    require(len(paths) == len(set(paths)) == 8, "Expected eight distinct old files")
    raw = {p.name: file_identity(p) for p in paths}
    result = {
        "files": raw,
        "facts": len(record["facts"]),
        "sources": len(record["sources"]),
        "recorded_state": state["recorded_state"],
        "version": state["version"],
        "events": state["history"],
        "private_access": {},
    }
    for name in ("writer", "reader", "revoked"):
        token = (data / (name + ".token")).read_text().strip()
        try:
            permission = service.memory.local_access(token)
        except ChironError as err:
            permission = err.code
        result["private_access"][name] = permission
        if not seed:
            from chiron.copilot_access import LocalApplicationSession, client_scope

            require(client_scope(service.memory, token) is None, "Unexpected new application scope")
            for writing in (False, True):
                try:
                    LocalApplicationSession(service, token, writing=writing).status("synthetic")
                except ChironError as err:
                    require(err.code == "ACCESS_DENIED", "Unexpected grant error")
                else:
                    raise ValueError("A previous client acquired application access")
    require(
        result["private_access"]
        == {"reader": "read_only", "writer": "read_write", "revoked": "UNAUTHORIZED"},
        "Unexpected existing access mode",
    )
    if from_rc1:
        from chiron.copilot_access import LocalApplicationSession, client_scope

        for scope in ("prepare", "writing"):
            token = (data / (scope + ".token")).read_text().strip()
            require(client_scope(service.memory, token) == scope, "Lost scoped grant")
            for writing in (False, True):
                session = LocalApplicationSession(service, token, writing=writing)
                if writing and scope == "prepare":
                    try:
                        session.status("synthetic")
                    except ChironError as err:
                        require(err.code == "ACCESS_DENIED", "Unexpected writing access error")
                    else:
                        raise ValueError("Preparation grant acquired writing access")
                else:
                    require(
                        session.status("synthetic")["version"] == state["version"], "Grant failed"
                    )
    print(json.dumps(result))


def exercise(root, dev_zip, candidate, candidate_sha, extra_wheels, *, from_rc1=False):
    baseline_sha = RC1_SHA if from_rc1 else DEV_SHA
    baseline_commit = RC1_COMMIT if from_rc1 else DEV_COMMIT
    baseline_version = "0.4.0rc1" if from_rc1 else "0.4.0.dev0"
    target_version = "0.4.0" if from_rc1 else "0.4.0rc1"
    work = root / "work"
    home = root / "home"
    data = root / "synthetic-data"
    prefix = root / "runtime"
    for folder in (work, home / ".codex", root / "tmp"):
        folder.mkdir(parents=True)
    env = {k: v for k, v in os.environ.items() if k in {"PATH", "LANG", "TZ"}}
    env.update(
        HOME=str(home),
        USERPROFILE=str(home),
        CODEX_HOME=str(home / ".codex"),
        TMPDIR=str(root / "tmp"),
        XDG_CONFIG_HOME=str(home / "config"),
        XDG_DATA_HOME=str(home / "data"),
        XDG_CACHE_HOME=str(home / "cache"),
        PIP_NO_INDEX="1",
        PIP_CONFIG_FILE=os.devnull,
        PIP_DISABLE_PIP_VERSION_CHECK="1",
        PYTHONNOUSERSITE="1",
    )

    def run(*parts):
        return subprocess.check_output(list(map(str, parts)), cwd=work, env=env, timeout=360)

    def install(scripts, action, bundle, sha):
        extra = ["--data-dir", data] if action == "install" else []
        return json.loads(
            run(
                sys.executable,
                "-B",
                scripts / "install.py",
                action,
                "--scope",
                "user",
                "--client",
                "codex",
                "--prefix",
                prefix,
                "--client-home",
                home,
                "--project-dir",
                work,
                "--source",
                bundle,
                "--sha256",
                sha,
                "--offline",
                "--yes",
                *extra,
            )
        )

    baseline, old = extract_archive(dev_zip, baseline_sha, root / "old")
    target, new = extract_archive(candidate, candidate_sha, root / "new")
    require(old["git_commit"] == baseline_commit, "Wrong baseline input")
    first = install(baseline, "install", dev_zip, baseline_sha)
    require(first["state"]["version"] == baseline_version, "Wrong installed baseline")
    python = prefix / "venv/bin/python"
    run(
        python,
        "-I",
        "-m",
        "pip",
        "--isolated",
        "install",
        "--no-index",
        "--require-hashes",
        "--find-links",
        extra_wheels,
        "-r",
        HERE.parent / "dependencies/macos-arm64-cp314.lock",
    )
    run(python, "-I", "-m", "chiron", "--data-dir", data, "local-init")

    def read(seed):
        return json.loads(
            run(
                python,
                "-IB",
                Path(__file__).resolve(),
                "seed" if seed else "read",
                data,
                *(["--from-rc1"] if from_rc1 else []),
            )
        )

    before = read(True)
    db = data / "private.sqlite3"
    oldver, rows = contents(db)
    public = snapshot(data)
    tokens = {p.name: file_identity(p) for p in data.glob("*.token")}
    config = (home / ".codex/config.toml").read_bytes()
    upgraded = install(target, "update", candidate, candidate_sha)
    require(
        upgraded["public_mcp_probe"]["ok"] and upgraded["state"]["version"] == target_version,
        "Incorrect update probe",
    )
    require(public["private_file_sha256"] == digest(db), "Installer changed private DB")
    backup = root / "migration-backup"
    run(python, "-I", "-m", "chiron", "--data-dir", data, "local-migrate", backup)
    run(python, "-I", "-m", "chiron", "--data-dir", data, "local-verify-backup", backup)
    ver, after = contents(db)
    checks = {
        f"schema_{7 if from_rc1 else 6}_to_7": (oldver, ver) == (7 if from_rc1 else 6, 7),
        "all_previous_table_definitions_and_row_digests": all(
            after.get(k) == v for k, v in rows.items()
        ),
        "backup_matches_old_tables": contents(backup / "private.sqlite3") == (oldver, rows),
        ("grants_table_retains_expected_clients" if from_rc1 else "new_grants_table_empty"): after[
            "local_copilot_access"
        ][1]
        == (2 if from_rc1 else 0),
        "existing_documents_facts_workflow_and_client_modes": before == read(False),
        "credential_bytes_owners_modes": tokens
        == {p.name: file_identity(p) for p in data.glob("*.token")},
        "client_config_bytes": config == (home / ".codex/config.toml").read_bytes(),
        "public_records_preserved": all(
            snapshot(data)[k] == public[k]
            for k in ("notice_count", "id_url_sha256", "observations", "observation_versions")
        ),
    }
    require(all(checks.values()), f"Dev upgrade failed: {[k for k, v in checks.items() if not v]}")
    return dict(
        schema="chiron.rc1-to-final-upgrade/1" if from_rc1 else "chiron.dev-to-rc-upgrade/1",
        platform=platform.platform(),
        python=platform.python_version(),
        baseline_commit=baseline_commit,
        baseline_sha256=baseline_sha,
        candidate_commit=new["git_commit"],
        candidate_sha256=candidate_sha,
        old_schema=oldver,
        new_schema=ver,
        table_count=len(rows),
        rows_checked=sum(r[1] for r in rows.values()),
        portfolio_sources=before["sources"],
        portfolio_facts=before["facts"],
        documents=len(before["files"]),
        workflow_state=before["recorded_state"],
        credential_files=len(tokens),
        repository_access_checks=(
            "prepare and writing retained independently, including denied scope elevation; "
            if from_rc1
            else ""
        )
        + "prepare and writing denied for preexisting writer, reader and revoked tokens",
        checks=checks,
    )


if __name__ == "__main__":
    if sys.argv[1:2] in (["seed"], ["read"]):
        probe(Path(sys.argv[2]), sys.argv[1] == "seed", "--from-rc1" in sys.argv[3:])
    else:
        parser = argparse.ArgumentParser(description=__doc__)
        for name in ("source", "candidate", "extra-wheels", "output"):
            parser.add_argument("--" + name, type=Path, required=True)
        parser.add_argument("--sha256", required=True)
        parser.add_argument("--from-rc1", action="store_true")
        args = parser.parse_args()
        with tempfile.TemporaryDirectory(prefix="chiron-rc-upgrade-") as tmp:
            result = exercise(
                Path(tmp),
                args.source.resolve(),
                args.candidate.resolve(),
                args.sha256,
                args.extra_wheels.resolve(),
                from_rc1=args.from_rc1,
            )
        with args.output.open("x", encoding="utf-8") as f:
            json.dump(result, f, indent=2)
            f.write("\n")

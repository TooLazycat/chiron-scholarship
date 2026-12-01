"""Exercise a verified CHIRON upgrade in a disposable Mac user environment."""

import argparse
import hashlib
import json
import os
import platform
import sqlite3
import subprocess
import sys
import tempfile
import time
import zipfile
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def snapshot(directory):
    result = {}
    for name in ("public", "private"):
        file = directory / f"{name}.sqlite3"
        with closing(sqlite3.connect(file.as_uri() + "?mode=ro", uri=True)) as db:
            require(db.execute("PRAGMA integrity_check").fetchall() == [("ok",)], name)
            if name == "public":
                rows = db.execute(
                    "SELECT id, canonical_url FROM opportunities ORDER BY id"
                ).fetchall()
                result["notice_count"] = len(rows)
                result["id_url_sha256"] = hashlib.sha256(json.dumps(rows).encode()).hexdigest()
                for table in ("observations", "observation_versions"):
                    # Stable ordering follows the notice/source/external ID and version.
                    content = hashlib.sha256()
                    count = 0
                    for row in db.execute(f"SELECT * FROM {table} ORDER BY 1, 2, 3, 4"):
                        content.update(json.dumps(row, ensure_ascii=False).encode() + b"\n")
                        count += 1
                    result[table] = {"rows": count, "sha256": content.hexdigest()}
            else:
                # SQLite online backup can legitimately change header bytes. Compare contents as well.
                dump = hashlib.sha256()
                for statement in db.iterdump():
                    dump.update(statement.encode() + b"\n")
                result["private_rows_sha256"] = dump.hexdigest()
        if name == "private":
            result["private_file_sha256"] = digest(file)
    return result


def personal_checks(data, seed):
    # This subcommand is run with the installed (old or new) release interpreter.
    from chiron.career_memory import CareerMemory
    from chiron.core import ChironError

    memory = CareerMemory(data, existing_only=True)
    owner = (data / "local-owner.token").read_text().strip()
    reader_path = data / "reader.token"
    revoked_path = data / "revoked.token"
    if seed:
        memory.grant_client(owner, "test-reader", "read_only", reader_path)
        memory.grant_client(owner, "test-revoked", "read_write", revoked_path)
        require(memory.revoke_client(owner, "test-revoked")["revoked"], "revoke failed")
        memory.put_profile(owner, {"interests": ["public alpha synthetic"]})
        memory.put_experience(
            owner, {"title": "합성 활동", "action": "합성 시험 수행", "status": "user_confirmed"}
        )
        memory.mark_application(owner, "fixture", "drafting")
    reader = reader_path.read_text().strip()
    revoked = revoked_path.read_text().strip()
    facts = {
        "owner": memory.local_access(owner) == "owner",
        "read_only": memory.client_access(reader, "test-reader") == "read_only",
        "profile": memory.profile(reader)["profile"]["interests"] == ["public alpha synthetic"],
        "confirmed_experience": memory.experiences(reader)["experiences"][0]["status"]
        == "user_confirmed",
        "application": memory.application(reader, "fixture")["status"] == "drafting",
    }
    for check, code, action in (
        (
            "read_only_write_denied",
            "ACCESS_DENIED",
            lambda: memory.put_profile(reader, {"major": "test"}),
        ),
        ("revoked_read_denied", "UNAUTHORIZED", lambda: memory.local_access(revoked)),
        ("client_bound", "ACCESS_DENIED", lambda: memory.client_access(reader, "test-revoked")),
    ):
        try:
            action()
        except ChironError as exc:
            facts[check] = exc.code == code
        else:
            facts[check] = False
    require(all(facts.values()), "Private records or access control changed")
    print(json.dumps(facts))


def extract_archive(file, sha256, directory, historical_qa=False):
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from verify_release import verify

    facts = verify(file, expected_sha256=sha256)
    if historical_qa:
        # The original rc6 QA manifest predates the distribution field.
        require(
            facts["git_commit"] == "5f521673f6cac8a7c589b3e29e54101fb37fbc8b"
            and facts["zip_sha256"]
            == "1e53af9131f7f3591df4e9f6e215c154afc623462c285fa89c1c9e169ec75bfb",
            "Use the recorded, internal rc6 QA archive",
        )
    else:
        require(
            facts.get("distribution") == "public-synthetic", "A verified public archive is required"
        )
    with zipfile.ZipFile(file) as archive:
        archive.extractall(directory)
    return directory / "project-chiron" / "scripts", facts


def exercise(args, root):
    env = {k: os.environ[k] for k in ("PATH", "LANG", "TZ") if k in os.environ}
    home = root / "합성 사용자"
    work = root / "작업 폴더"
    data = root / "커리어 자료"
    prefix = root / "런타임"
    tmp = root / "tmp"
    for path in (home / ".codex", work, tmp):
        path.mkdir(parents=True)
    env.update(
        HOME=str(home),
        USERPROFILE=str(home),
        CODEX_HOME=str(home / ".codex"),
        GEMINI_CLI_HOME=str(home),
        XDG_DATA_HOME=str(home / "data"),
        XDG_CONFIG_HOME=str(home / "config"),
        XDG_CACHE_HOME=str(home / "cache"),
        TMPDIR=str(tmp),
        PIP_NO_INDEX="1",
        PIP_CONFIG_FILE=os.devnull,
        PIP_DISABLE_PIP_VERSION_CHECK="1",
        PYTHONNOUSERSITE="1",
    )
    codex = home / ".codex/config.toml"
    original = "# preserved user configuration\n[features]\nsample_flag = true\n"
    codex.write_text(original, encoding="utf-8")
    base_dir, base = extract_archive(
        args.source, args.source_sha256, root / "prior", args.rc6_qa_source
    )
    target_dir, target = extract_archive(args.target, args.target_sha256, root / "candidate")
    bootstrap = sys.executable
    installed = prefix / "venv/bin/python"
    params = ["--prefix", prefix, "--client-home", home, "--project-dir", work]
    elapsed = {}
    checks = {}

    def run(name, *command, exit_code=0):
        start = time.monotonic()
        result = subprocess.run(
            list(map(str, command)), cwd=work, env=env, capture_output=True, text=True, timeout=450
        )
        elapsed[name] = round(time.monotonic() - start, 3)
        if result.returncode != exit_code:
            raise RuntimeError(f"{name} failed with exit {result.returncode}, expected {exit_code}")
        return json.loads(result.stdout or result.stderr)

    def manage(name, tool, action, *extra, exit_code=0):
        return run(
            name, bootstrap, "-B", tool / "install.py", action, *params, *extra, exit_code=exit_code
        )

    def check(name, value):
        require(value, f"Lifecycle check failed: {name}")
        checks[name] = True

    prior = manage(
        "install_prior",
        base_dir,
        "install",
        "--scope",
        "user",
        "--data-dir",
        data,
        "--source",
        args.source,
        "--sha256",
        args.source_sha256,
        "--offline",
        "--client",
        "codex",
        "--yes",
    )
    check("fresh_public_only", not (data / "private.sqlite3").exists())
    check("prior_public_probe", prior["public_mcp_probe"]["ok"])
    run("init_synthetic", installed, "-I", "-m", "chiron", "--data-dir", data, "local-init")
    own_script = Path(__file__).resolve()
    before = run("prior_personal", installed, "-IB", own_script, "_private", "seed", data)
    pre = snapshot(data)
    check("prior_public_notice_count", pre["notice_count"] == (218 if args.rc6_qa_source else 1))
    original_registration = codex.read_bytes()
    updated = manage(
        "upgrade",
        target_dir,
        "update",
        "--source",
        args.target,
        "--sha256",
        args.target_sha256,
        "--offline",
        "--client",
        "antigravity",
        "--scope",
        "user",
        "--yes",
    )
    current = updated["state"]
    check("version", current["version"] == args.target_version)
    check("runtime_generation", prior["state"]["generation"] != current["generation"])
    check("stable_interpreter", Path(updated["python"]).resolve() == installed.resolve())
    check("data_path", Path(current["data_dir"]).resolve() == data)
    check("codex_configuration", codex.read_bytes() == original_registration)
    check("shared_runtime", {c["client"] for c in current["clients"]} == {"antigravity", "codex"})
    check("public_backup", Path(updated["public_backup"]).is_file())
    check("new_probe", updated["public_mcp_probe"]["ok"])
    skills = ["--scope", "user", "--client", "antigravity", "--client-home", home]
    skill_cli = target_dir / "install_skill.py"
    first = run("install_skills", bootstrap, skill_cli, "install", *skills, "--yes")
    check("skill_install", first["status"] == "installed" and len(first["skills"]) == 2)
    anti = home / ".gemini/config/mcp_config.json"
    registered = anti.read_bytes()
    reinstalled = manage(
        "reinstall",
        target_dir,
        "install",
        "--source",
        args.target,
        "--sha256",
        args.target_sha256,
        "--offline",
        "--client",
        "antigravity",
        "--scope",
        "user",
        "--yes",
    )
    repeated = run("repeat_skills", bootstrap, skill_cli, "install", *skills, "--yes")
    check("generation_idempotent", reinstalled["state"]["generation"] == current["generation"])
    check(
        "registration_idempotent",
        anti.read_bytes() == registered and len(reinstalled["state"]["clients"]) == 2,
    )
    check("skill_idempotent", repeated["status"] == "already_installed" and not repeated["changed"])
    other = '{"mcpServers":{"other":{"command":"another"}},"theme":"light"}'
    anti.write_text(other, encoding="utf-8")
    broken = manage("missing_entry", target_dir, "doctor", exit_code=1)
    check("detected_missing_registration", not broken["ok"])
    fixed = manage(
        "repair", target_dir, "repair", "--client", "antigravity", "--scope", "user", "--yes"
    )
    check(
        "selected_repair", len(fixed["registrations"]) == 1 and fixed["registrations"][0]["changed"]
    )
    check("other_registration_untouched", codex.read_bytes() == original_registration)
    doctor = manage("post_repair", target_dir, "doctor")
    check("two_clients_healthy", doctor["ok"] and len(doctor["registrations"]) == 2)
    probe = doctor["diagnostic"]["probe"]
    check("all_public_tools", len(probe["called_tools"]) == 7)
    check("restart", probe["same_notice_after_reconnect"])
    after = run("post_update_personal", installed, "-IB", own_script, "_private", "read", data)
    check("all_private_checks_preserved", before == after)
    check("sqlite_integrity_and_identity", snapshot(data) == pre)
    backup, restored = root / "backup", root / "restored"
    driver = [installed, "-I", "-m", "chiron", "--data-dir", data]
    run("backup", *driver, "ops-backup", backup, "--include-personal")
    verified = run("verify_backup", *driver, "local-verify-backup", backup)
    check("backup_includes_personal", verified["ok"] and verified["includes_personal"])
    run("restore", *driver, "local-restore-backup", backup, restored)
    restored_db = snapshot(restored)
    check("restored_private_rows", restored_db["private_rows_sha256"] == pre["private_rows_sha256"])
    check("restored_public_identities", restored_db["id_url_sha256"] == pre["id_url_sha256"])
    check(
        "restored_field_evidence_and_history",
        all(restored_db[k] == pre[k] for k in ("observations", "observation_versions")),
    )
    removed = manage("uninstall", target_dir, "uninstall", "--yes")
    check("runtime_removed", removed["status"] == "uninstalled" and not installed.exists())
    check("config_restored", anti.read_text() == other and codex.read_text() == original)
    check("stores_preserved_after_remove", snapshot(data) == pre)
    status = run("skill_status", bootstrap, skill_cli, "status", *skills)
    last = run("remove_skills", bootstrap, skill_cli, "uninstall", *skills, "--yes")
    check(
        "separate_skill_lifecycle", status["status"] == "installed" and last["status"] == "removed"
    )
    return {
        "schema": "chiron.alpha-public-upgrade/1",
        "measured_at_utc": datetime.now(UTC).isoformat(),
        "os": platform.system(),
        "architecture": platform.machine(),
        "python": platform.python_version(),
        "old_version": prior["state"]["version"],
        "target_version": current["version"],
        "source": base,
        "target": target,
        "scope": "isolated native macOS, L1 and public L2",
        "synthetic_private_data": True,
        "checks": checks,
        "private_checks": after,
        "public_notice_count": pre["notice_count"],
        "public_id_url_sha256": pre["id_url_sha256"],
        "stored_observations": pre["observations"],
        "stored_history": pre["observation_versions"],
        "timings_seconds": elapsed,
        "passed": True,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for opt in ("source", "target", "output"):
        parser.add_argument("--" + opt, required=True, type=Path)
    for opt in ("source-sha256", "target-sha256", "target-version"):
        parser.add_argument("--" + opt, required=True)
    parser.add_argument(
        "--rc6-qa-source",
        action="store_true",
        help="Verify an upgrade from the historical internal 218-notice fixture",
    )
    args = parser.parse_args()
    require(platform.system() == "Darwin", "This receipt is scoped to a native Mac")
    args.source = args.source.resolve()
    args.target = args.target.resolve()
    require(not args.output.exists(), "Use a new output file")
    with tempfile.TemporaryDirectory(prefix="chiron-upgrade-") as folder:
        result = exercise(args, Path(folder).resolve())
    with args.output.open("x", encoding="utf-8") as stream:
        json.dump(result, stream, indent=2, ensure_ascii=False)
        stream.write("\n")


if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[1] == "_private":
        personal_checks(Path(sys.argv[3]), seed=sys.argv[2] == "seed")
    else:
        main()

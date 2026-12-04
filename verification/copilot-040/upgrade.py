"""Check one immutable public candidate against the independently hashed v0.3.3 ZIP on macOS."""

import argparse
import hashlib
import json
import os
import platform
import sqlite3
import subprocess
import sys
import tempfile
import tomllib
from contextlib import closing
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from verify_alpha_upgrade import digest, extract_archive, require, snapshot  # noqa: E402

CANDIDATE_VERSION = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"][
    "version"
]
OLD_SHA = "db2ded42d7afb04feb966f1137c92017aace879afa901107065371361b8f3b56"


def contents(path):
    """Compare rows and table definitions; substitute only disposable synthetic secrets with digests."""
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as con:
        require(con.execute("PRAGMA integrity_check").fetchall() == [("ok",)], "SQLite integrity")
        result = {}
        for name, sql in con.execute(
            "SELECT name,sql FROM sqlite_master WHERE type='table' ORDER BY name"
        ):
            quoted = '"' + name.replace('"', '""') + '"'

            # Hash all columns, including owner and revoked client bindings, in deterministic order.
            def row_hash(row):
                values = [
                    {"blob_sha256": hashlib.sha256(v).hexdigest()} if isinstance(v, bytes) else v
                    for v in row
                ]
                return hashlib.sha256(json.dumps(values).encode()).hexdigest()

            hashes = sorted(row_hash(row) for row in con.execute(f"SELECT * FROM {quoted}"))
            result[name] = [sql, len(hashes), hashlib.sha256("".join(hashes).encode()).hexdigest()]
        return con.execute("PRAGMA user_version").fetchone()[0], result


def exercise(root, source, candidate, candidate_sha):
    home = root / "가상 홈"
    prefix = root / "runtime"
    data = root / "개인 자료"
    project = root / "project"
    for directory in (home / ".codex", project, root / "tmp"):
        directory.mkdir(parents=True)
    env = {k: v for k, v in os.environ.items() if k in ("PATH", "LANG", "TZ")}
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
    old, old_info = extract_archive(source, OLD_SHA, root / "old")
    new, new_info = extract_archive(candidate, candidate_sha, root / "new")
    require(
        old_info["git_commit"] == "e2150661f7e24d6f969bff772c66c4f1bf302d91",
        "Unexpected published source",
    )

    def call(*command, status=0, token_file=None):
        process = subprocess.run(
            [str(x) for x in command],
            cwd=project,
            env=env | ({"CHIRON_TOKEN_FILE": str(token_file)} if token_file else {}),
            capture_output=True,
            text=True,
            timeout=360,
        )
        if process.returncode != status:
            raise RuntimeError(
                f"Step {command[2:4]} failed with status {process.returncode}: {process.stderr[-650:]}"
            )
        return json.loads(process.stdout or process.stderr)

    def install(tool, action, bundle, sha, dest, store, client_home):
        params = [
            "--scope",
            "user",
            "--client",
            "codex",
            "--prefix",
            dest,
            "--client-home",
            client_home,
            "--project-dir",
            project,
            "--source",
            bundle,
            "--sha256",
            sha,
            "--offline",
            "--yes",
        ]
        if action == "install":
            params += ["--data-dir", store]
        return call(sys.executable, "-B", tool / "install.py", action, *params)

    checks = {}

    def check(name, condition):
        checks[name] = bool(condition)
        require(checks[name], name)

    old_install = install(old, "install", source, OLD_SHA, prefix, data, home)
    check("baseline_public_mcp", old_install["public_mcp_probe"]["ok"])
    python = prefix / "venv/bin/python"

    def cli(command, *args, **kwargs):
        return call(python, "-I", "-m", "chiron", "--data-dir", data, command, *args, **kwargs)

    cli("local-init")
    helper = ROOT / "scripts/verify_alpha_upgrade.py"
    before_grants = call(python, "-IB", helper, "_private", "seed", data)
    old_public = snapshot(data)
    previous, rows = contents(data / "private.sqlite3")
    credentials = {
        name: (digest(data / name), (data / name).stat().st_mode & 0o777)
        for name in ("local-owner.token", "reader.token", "revoked.token")
    }
    codex = (home / ".codex/config.toml").read_bytes()
    launch = install(new, "update", candidate, candidate_sha, prefix, data, home)
    check("updated_version", launch["state"]["version"] == CANDIDATE_VERSION)
    check(
        "runtime_generation_advanced",
        launch["state"]["generation"] != old_install["state"]["generation"],
    )
    check("upgrade_public_mcp", launch["public_mcp_probe"]["ok"])
    check(
        "installed_copilot_discovery",
        "copilot"
        in subprocess.check_output([python, "-I", "-m", "chiron", "--help"], env=env, text=True),
    )
    check("client_configuration_preserved", codex == (home / ".codex/config.toml").read_bytes())
    check(
        "private_untouched_by_install",
        old_public["private_file_sha256"] == digest(data / "private.sqlite3"),
    )
    backup = root / "before-migration"
    migration = cli("local-migrate", backup)
    current, updated = contents(data / "private.sqlite3")
    check(
        "explicit_migration",
        previous == 3 and current == migration["private_schema_version"] and current == 7,
    )
    check("previous_tables_and_rows", all(updated.get(k) == v for k, v in rows.items()))
    check(
        "new_copilot_tables",
        {
            "portfolio_sources",
            "portfolio_facts",
            "copilot_applications",
            "copilot_events",
            "eligibility_contexts",
            "local_copilot_access",
        }
        <= updated.keys() - rows.keys(),
    )
    check(
        "added_tables_initially_empty", all(v[1] == 0 for k, v in updated.items() if k not in rows)
    )
    check("backup_of_pre_migration_rows", contents(backup / "private.sqlite3") == (previous, rows))
    check("backup_verification", cli("local-verify-backup", backup)["ok"])
    after_grants = call(python, "-IB", helper, "_private", "read", data)
    check(
        "private_profile_history_and_grants",
        before_grants == after_grants and all(after_grants.values()),
    )
    check(
        "credential_bytes_and_modes",
        all(
            (digest(data / k), (data / k).stat().st_mode & 0o777) == v
            for k, v in credentials.items()
        ),
    )
    owner_file = data / "local-owner.token"
    brief = cli("copilot", "eligibility-profile", token_file=owner_file)
    check(
        "eligibility_context_initially_optional",
        brief == {"version": 0, "provided_fields": [], "consented_fields": []},
    )
    declaration = root / "synthetic-declaration.json"
    declaration.write_text('{"citizenship":["KR"]}', encoding="utf-8")
    statement = (
        "copilot",
        "set-eligibility-profile",
        declaration,
        "--expected-version",
        "0",
        "--confirm",
    )
    denied = cli(*statement, token_file=owner_file, status=1)
    check("sensitive_declaration_requires_consent", denied["error"] == "INPUT_OR_ENVIRONMENT")
    created = cli(*statement, "--consent", "citizenship", token_file=owner_file)
    check(
        "confirmed_fields_summary_redacts_values",
        created
        == {"version": 1, "provided_fields": ["citizenship"], "consented_fields": ["citizenship"]},
    )
    check(
        "reader_cannot_access_new_declaration",
        cli("copilot", "eligibility-profile", token_file=data / "reader.token", status=1)["error"]
        == "ACCESS_DENIED",
    )
    declaration.write_text("{}", encoding="utf-8")
    removed = cli(
        "copilot",
        "set-eligibility-profile",
        declaration,
        "--expected-version",
        "1",
        "--confirm",
        token_file=owner_file,
    )
    check(
        "removing_declared_field_withdraws_consent",
        removed == {"version": 2, "provided_fields": [], "consented_fields": []},
    )
    now = snapshot(data)
    check(
        "public_identifiers_and_history",
        all(
            old_public[k] == now[k]
            for k in ("notice_count", "id_url_sha256", "observations", "observation_versions")
        ),
    )
    fresh_home = root / "fresh-home"
    (fresh_home / ".codex").mkdir(parents=True)
    fresh = install(
        new,
        "install",
        candidate,
        candidate_sha,
        root / "fresh-runtime",
        root / "fresh-data",
        fresh_home,
    )
    check(
        "fresh_public_install",
        fresh["state"]["version"] == CANDIDATE_VERSION and fresh["public_mcp_probe"]["ok"],
    )
    check(
        "public_install_does_not_create_private_store",
        not (root / "fresh-data/private.sqlite3").exists(),
    )
    return {
        "schema": "chiron.copilot-upgrade/1",
        "host": platform.platform(),
        "python": platform.python_version(),
        "candidate_commit": new_info["git_commit"],
        "candidate_sha256": candidate_sha,
        "source_sha256": OLD_SHA,
        "private_schema_before": previous,
        "private_schema_after": current,
        "legacy_table_count": len(rows),
        "legacy_table_rows_checked": sum(v[1] for v in rows.values()),
        "public_notices": now["notice_count"],
        "checks": checks,
        "private_grants_checks": after_grants,
        "installed_version": launch["state"]["version"],
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--candidate", type=Path, required=True)
    parser.add_argument("--sha256", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="chiron-candidate-upgrade-") as tmp:
        receipt = exercise(
            Path(tmp).resolve(), args.source.resolve(), args.candidate.resolve(), args.sha256
        )
    with args.output.open("x", encoding="utf-8") as out:
        out.write(json.dumps(receipt, ensure_ascii=False, indent=2) + "\n")

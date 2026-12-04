"""Migrate a disposable store seeded by the published v0.3.3 code using the installed wheel."""

import argparse
import json
import os
import platform
import subprocess
import sys
import sysconfig
import tempfile
import tomllib
from contextlib import redirect_stdout
from importlib.metadata import version
from io import StringIO
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from upgrade import contents  # noqa: E402
from verify_alpha_upgrade import digest, personal_checks, require  # noqa: E402

BASE = "e2150661f7e24d6f969bff772c66c4f1bf302d91"
PUBLIC_REPO = "https://github.com/jhchoi0309/Project-CHIRON.git"
TOKENS = ("local-owner.token", "reader.token", "revoked.token")


def old_source(root, repository):
    source = root / "v033"
    source.mkdir()

    def git(*args):
        return subprocess.check_output(
            ["git", *args],
            cwd=source,
            text=True,
            timeout=90,
            env=os.environ | {"GIT_TERMINAL_PROMPT": "0"},
        ).strip()

    git("init", "--quiet")
    git("sparse-checkout", "set", "--no-cone", "/src/chiron/")
    git("remote", "add", "origin", repository)
    options = ["--filter=blob:none"] if repository == PUBLIC_REPO else []
    git("fetch", "--quiet", "--no-tags", "--depth=1", *options, "origin", BASE)
    git("checkout", "--quiet", "--detach", "FETCH_HEAD")
    require(git("rev-parse", "HEAD") == BASE, "Incorrect v0.3.3 commit")
    require(not git("status", "--porcelain", "--", "src/chiron"), "Modified v0.3.3 source")
    return source


def grants(data, *, seed):
    recorded = StringIO()
    with redirect_stdout(recorded):
        personal_checks(data, seed)
    return json.loads(recorded.getvalue())


def seed_old(source, data):
    sys.path.insert(0, str(source / "src"))
    import chiron
    from chiron.career_memory import CareerMemory
    from chiron.infrastructure import Database

    require(
        Path(chiron.__file__).resolve() == source / "src/chiron/__init__.py"
        and chiron.__version__ == "0.3.3",
        "Seed must use the pinned v0.3.3 source",
    )
    with Database(data, "public").transaction(write=True) as db:
        db.execute(
            "INSERT INTO opportunities VALUES (?,?)",
            ("synthetic-upgrade", "https://example.invalid/fixture"),
        )
    CareerMemory(data).create_account(data / TOKENS[0], only_if_empty=True)
    print(json.dumps(grants(data, seed=True)))


def credentials(data):
    result = []
    for name in TOKENS:
        file = data / name
        if os.name == "nt":
            shell = (
                Path(os.environ["SYSTEMROOT"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
            )
            access = subprocess.check_output(
                [
                    str(shell),
                    "-NoProfile",
                    "-NonInteractive",
                    "-Command",
                    "$ErrorActionPreference = 'Stop'; "
                    "$sections = [System.Security.AccessControl.AccessControlSections]'Owner,Group,Access'; "
                    "$acl = [System.IO.File]::GetAccessControl($env:CHIRON_QA_FILE, $sections); "
                    "$acl.GetSecurityDescriptorSddlForm($sections)",
                ],
                env=os.environ | {"CHIRON_QA_FILE": str(file)},
                timeout=20,
            )
            require(bool(access.strip()), "Windows credential security descriptor unavailable")
        else:
            stat = file.stat()
            access = (stat.st_uid, stat.st_gid, stat.st_mode)
            require(
                stat.st_uid == os.getuid() and not stat.st_mode & 0o077, "Owner-only credential"
            )
        result.append((digest(file), access))
    return result


def exercise(root, repository):
    import chiron
    from chiron.career_memory import CareerMemory
    from chiron.core import ChironError
    from chiron.infrastructure import installed_schema_version
    from chiron.operations import migrate_personal, verify_backup

    require(
        Path(chiron.__file__)
        .resolve()
        .is_relative_to(Path(sysconfig.get_path("purelib")).resolve())
        and chiron.__version__ == version("project-chiron")
        and chiron.__version__
        == tomllib.loads(
            (Path(__file__).resolve().parents[2] / "pyproject.toml").read_text(encoding="utf-8")
        )["project"]["version"],
        "Use the installed v0.4.0 wheel",
    )
    data, backup = root / "synthetic-data", root / "pre-migration"
    source = old_source(root, repository)
    old_grants = json.loads(
        subprocess.check_output(
            [sys.executable, "-IB", __file__, "--seed", str(source), str(data)],
            text=True,
            timeout=120,
        )
    )
    private = data / "private.sqlite3"
    old_schema, old_rows = contents(private)
    public = contents(data / "public.sqlite3")
    before_access = credentials(data)
    before_digest = digest(private)
    require(old_schema == 3 and public[1]["opportunities"][1] == 1, "Incomplete legacy seed")
    try:
        CareerMemory(data)
    except ChironError as exc:
        require(exc.code == "PRIVATE_SCHEMA_UPGRADE", "Expected an explicit migration")
    else:
        raise RuntimeError("An old private store opened without explicit migration")
    require(digest(private) == before_digest, "Ordinary access modified the old store")

    migration = migrate_personal(data, backup)
    schema, rows = contents(private)
    require(
        schema == migration["private_schema_version"] == installed_schema_version("private")
        and schema > old_schema,
        "Unexpected target schema",
    )
    require(all(rows.get(k) == v for k, v in old_rows.items()), "Historical tables or rows changed")
    require(contents(data / "public.sqlite3") == public, "Public data changed")
    require(
        verify_backup(backup)["ok"]
        and contents(backup / private.name) == (old_schema, old_rows)
        and contents(backup / "public.sqlite3") == public,
        "Backup does not match both original databases",
    )
    require(
        grants(data, seed=False) == old_grants and all(old_grants.values()), "Old grants changed"
    )
    require(
        credentials(data) == before_access, "Credential contents, ownership or permissions changed"
    )

    memory = CareerMemory(data, existing_only=True)
    owner = (data / TOKENS[0]).read_text(encoding="ascii").strip()
    writer_file = data / "new-writer.token"
    memory.grant_client(owner, "new-writer", "read_write", writer_file)
    writer = writer_file.read_text(encoding="ascii").strip()
    require(memory.client_access(writer, "new-writer") == "read_write", "New scoped grant failed")
    current = memory.profile(writer)["profile"]["version"]
    memory.put_profile(writer, {"interests": ["new synthetic revision"]}, expected_version=current)
    require(
        memory.profile(owner)["profile"]["interests"] == ["new synthetic revision"],
        "New scoped write failed",
    )
    require(memory.revoke_client(owner, "new-writer")["revoked"], "New grant revocation failed")
    try:
        memory.local_access(writer)
    except ChironError as exc:
        require(exc.code == "UNAUTHORIZED", "Unexpected result after revocation")
    else:
        raise RuntimeError("Revoked new grant retained access")

    return {
        "platform": platform.system(),
        "python": platform.python_version(),
        "source_commit": BASE,
        "installed_version": chiron.__version__,
        "schemas": [old_schema, schema],
        "preserved_private_tables": len(old_rows),
        "preserved_private_rows": sum(v[1] for v in old_rows.values()),
        "preserved_public_notices": public[1]["opportunities"][1],
        "legacy_grant_checks": old_grants,
        "preserved_credential_files": len(before_access),
        "verified_pre_migration_backup": True,
        "new_scoped_write_and_revocation": True,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--git-source",
        default=PUBLIC_REPO,
        help="Use a local Git object store for an offline replay",
    )
    parser.add_argument("--seed", type=Path, nargs=2, help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.seed:
        seed_old(*args.seed)
    else:
        with tempfile.TemporaryDirectory(dir=os.environ.get("RUNNER_TEMP")) as temporary:
            print(json.dumps(exercise(Path(temporary).resolve(), args.git_source), indent=2))

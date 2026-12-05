"""공개 v0.4.0 wheel로 만든 합성 개인 DB의 이전과 백업 복원을 검증한다."""

import argparse
import hashlib
import json
import sqlite3
import stat
import subprocess
import sys
import tempfile
from contextlib import closing
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[2]
WHEEL = ROOT / "deploy/be-my-agent/project_chiron-0.4.0-py3-none-any.whl"
WHEEL_SHA256 = "6b6d82d637f80444c701875617593ef0f23b4516f97a48e70681794462bebb05"


def rows(database):
    with closing(sqlite3.connect(database)) as connection:
        tables = [
            name
            for (name,) in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")
            if not name.startswith("sqlite_")
        ]
        result = {}
        for table in tables:
            quoted = table.replace('"', '""')
            records = connection.execute(f'SELECT * FROM "{quoted}"').fetchall()
            result[table] = sorted(
                json.dumps(record, default=lambda value: value.hex()) for record in records
            )
        return result


def seed(folder):
    from chiron.application_copilot import ApplicationCopilot
    from chiron.master_portfolio import MasterPortfolio
    from chiron.service import Chiron

    engine = Chiron(folder / "data")
    memory = engine.memory
    memory.create_account(folder / "owner.token")
    owner = (folder / "owner.token").read_text().strip()
    memory.grant_client(owner, "reader", "read_only", folder / "reader.token")
    memory.grant_client(owner, "writer", "read_write", folder / "writer.token")
    memory.put_profile(owner, {"year": 3}, expected_version=0)
    memory.put_work_state(
        owner, "current", {"task": "합성 검토", "status": "planned"}, expected_version=0
    )
    source = folder / "portfolio.md"
    source.write_text("## 합성 점검\n행동: 검토표를 작성했다.\n", encoding="utf8")
    portfolio = MasterPortfolio(memory)
    portfolio.import_file(owner, source, kind="portfolio")
    for fact in portfolio.inventory(owner)["facts"]:
        if fact["origin"] == "extracted":
            portfolio.review_fact(
                owner, fact["id"], status="user_confirmed", expected_version=fact["version"]
            )
    ApplicationCopilot(engine, owner).start(
        "review", "기업명: 합성기관\n모집직무: 문서검토\n", synthetic=True
    )


def check_permissions(folder):
    from chiron.career_memory import CareerMemory
    from chiron.core import ChironError
    from chiron.master_portfolio import MasterPortfolio

    memory = CareerMemory(folder / "data")
    owner, reader, writer = [
        (folder / f"{actor}.token").read_text().strip() for actor in ("owner", "reader", "writer")
    ]
    before = memory.read(reader)["profile"]
    try:
        memory.put_profile(reader, {"year": 4}, expected_version=before["version"])
    except ChironError as exc:
        read_only_blocked = exc.code == "ACCESS_DENIED"
    else:
        read_only_blocked = False
    updated = memory.put_profile(writer, {"year": 4}, expected_version=before["version"])
    return {
        "profile": before["year"] == 3,
        "portfolio": bool(MasterPortfolio(memory).inventory(owner)["experiences"]),
        "work_state": memory.work_state(reader)["task"] == "합성 검토",
        "read_only_write_denied": read_only_blocked,
        "writer_write_allowed": updated["year"] == 4,
    }


def old_process(mode, folder, wheel_code):
    command = [
        sys.executable,
        "-I",
        "-B",
        str(Path(__file__).resolve()),
        mode,
        str(folder),
        str(wheel_code),
    ]
    return subprocess.run(command, check=True, capture_output=True, text=True).stdout


def evaluate():
    from chiron.career_memory import CareerMemory
    from chiron.core import ChironError
    from chiron.operations import migrate_personal, restore_backup, verify_backup
    from chiron.qualification_access import local_scope

    if hashlib.sha256(WHEEL.read_bytes()).hexdigest() != WHEEL_SHA256:
        raise ValueError("배포 wheel 해시가 사전 고정값과 다릅니다")
    with tempfile.TemporaryDirectory() as temp:
        folder = Path(temp)
        wheel_code = folder / "released"
        with ZipFile(WHEEL) as archive:
            archive.extractall(wheel_code)
        old_process("seed", folder, wheel_code)
        data = folder / "data"
        private = data / "private.sqlite3"
        old = rows(private)
        watched = [
            data,
            private,
            *(folder / f"{actor}.token" for actor in ("owner", "reader", "writer")),
        ]
        modes = {file: stat.S_IMODE(file.stat().st_mode) for file in watched}
        original = private.read_bytes()
        try:
            CareerMemory(data)
        except ChironError as exc:
            migrate_explicit = exc.code == "PRIVATE_SCHEMA_UPGRADE"
        else:
            migrate_explicit = False
        untouched = private.read_bytes() == original
        snapshot = folder / "backup"
        migrated = migrate_personal(data, snapshot)
        checked = verify_backup(snapshot)
        refreshed = rows(private)
        preserved = sum(refreshed.get(table) == records for table, records in old.items())
        same_modes = sum(stat.S_IMODE(file.stat().st_mode) == mode for file, mode in modes.items())
        after = check_permissions(folder)
        memory = CareerMemory(data)
        for client in ("reader", "writer"):
            token = (folder / f"{client}.token").read_text().strip()
            after[f"{client}_no_implicit_new_scope"] = local_scope(memory, token) is None
            try:
                memory.qualification_records(token)
            except ChironError as error:
                after[f"{client}_new_records_private"] = error.code == "ACCESS_DENIED"
            else:
                after[f"{client}_new_records_private"] = False
        rollback_root = folder / "rollback"
        rollback_root.mkdir()
        restore_backup(snapshot, rollback_root / "data")
        for key in ("owner", "reader", "writer"):
            (rollback_root / f"{key}.token").write_bytes((folder / f"{key}.token").read_bytes())
        restored_exact = rows(rollback_root / "data/private.sqlite3") == old
        rollback = json.loads(old_process("permissions", rollback_root, wheel_code))
        return {
            "wheel_sha256": WHEEL_SHA256,
            "old_schema": next(
                row["schema_version"]
                for row in checked["files"]
                if row["filename"] == "private.sqlite3"
            ),
            "new_schema": migrated["private_schema_version"],
            "ordinary_open_requires_migration": migrate_explicit,
            "ordinary_open_kept_original_bytes": untouched,
            "backup_verified": checked["ok"],
            "unchanged_original_private_tables": [preserved, len(old)],
            "nonempty_original_tables": sum(bool(records) for records in old.values()),
            "unchanged_file_modes": [same_modes, len(modes)],
            "private_database_mode": oct(modes[private]),
            "current_client_and_data_checks": after,
            "restored_original_rows": restored_exact,
            "released_wheel_reopened_restored_database": rollback,
        }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=["run", "seed", "permissions"], default="run", nargs="?")
    parser.add_argument("folder", type=Path, nargs="?")
    parser.add_argument("wheel_code", type=Path, nargs="?")
    args = parser.parse_args()
    if args.mode == "run":
        sys.path.insert(0, str(ROOT / "src"))
        result = evaluate()
        print(json.dumps(result, ensure_ascii=False, indent=2))
        if (
            not all(
                result[key]
                for key in (
                    "ordinary_open_requires_migration",
                    "ordinary_open_kept_original_bytes",
                    "backup_verified",
                    "restored_original_rows",
                )
            )
            or not all(result["current_client_and_data_checks"].values())
            or not all(result["released_wheel_reopened_restored_database"].values())
            or any(
                result[key][0] != result[key][1]
                for key in ("unchanged_original_private_tables", "unchanged_file_modes")
            )
        ):
            sys.exit(1)
    else:
        sys.path.insert(0, str(args.wheel_code))
        if args.mode == "seed":
            seed(args.folder)
        else:
            print(json.dumps(check_permissions(args.folder)))

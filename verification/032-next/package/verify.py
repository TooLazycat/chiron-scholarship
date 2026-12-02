"""Test offline archives, rc1 owner records, historical diagnostics and installed entry points."""

import argparse
import hashlib
import json
import os
import runpy
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
RC1 = "966489024e0f5d098838cb825de0829ece8d6045"


def seed_rc1(data, token_path):
    # This branch runs with -I in the venv containing the authenticated rc1 wheel.
    from chiron.core import Health, Scan
    from chiron.scholarship_demo import SOURCE, seed_scholarship_demo
    from chiron.service import Chiron

    service = Chiron(data)
    key = seed_scholarship_demo(service)["living"]
    service.memory.create_account(token_path)
    owner = token_path.read_text().strip()
    service.memory.put_profile(owner, {"major": "합성 전공", "year": 2})
    values = {
        "title": "가상 회로",
        "action": "합성 신호를 기록했습니다.",
        "status": "user_confirmed",
    }
    exp = service.memory.put_experience(owner, values)
    draft = service.prepare(owner, key, question_id="study", experience_ids=[exp["id"]])
    service.approve_draft(owner, key, draft["id"])
    scan = Scan(
        SOURCE,
        Health.PARTIAL,
        "2026-12-01T10:00:00+00:00",
        failure_code="ATTACHMENT_FAILED",
        mode="fixture",
    )
    applied = service.public.apply([scan])[0]
    print(json.dumps({"opportunity": key, "draft": draft["id"], "scan": applied["run_id"]}))


def snapshot(path):
    with sqlite3.connect(path.as_uri() + "?mode=ro", uri=True) as db:
        names = db.execute(
            "SELECT name FROM sqlite_schema WHERE type='table' AND name NOT GLOB 'sqlite_*'"
        )
        tables = {}
        for (name,) in names:
            quoted = '"' + name.replace('"', '""') + '"'
            rows = db.execute("SELECT * FROM " + quoted)
            encoded = sorted(repr(tuple(row)) for row in rows)
            tables[name] = hashlib.sha256(json.dumps(encoded).encode()).hexdigest()
        if db.execute("PRAGMA integrity_check").fetchone() != ("ok",):
            raise ValueError("SQLite integrity check failed")
        if db.execute("PRAGMA foreign_key_check").fetchall():
            raise ValueError("SQLite foreign key check failed")
        return db.execute("PRAGMA user_version").fetchone()[0], tables


def upgrade(opts, work):
    legacy = runpy.run_path(str(ROOT / "verification/prebuilder-oss/package/verify.py"))
    require = legacy["require"]
    receipt = legacy["verify"](opts, work)
    previous = subprocess.check_output(
        [
            "git",
            "-C",
            opts.checkout,
            "show",
            RC1 + ":verification/prebuilder-oss/package/receipt.json",
        ]
    )
    wheel_digest = hashlib.sha256(opts.rc1_wheel.read_bytes()).hexdigest()
    require(
        wheel_digest == json.loads(previous)["build"][opts.rc1_wheel.name]["sha256"],
        "rc1 wheel does not match recorded product",
    )
    py, cli = work / "venv/bin/python", work / "venv/bin/chiron-core"
    data = work / "rc1-data"
    token_path = work / "synthetic-owner.token"
    env = {k: os.environ[k] for k in ("PATH", "TMPDIR", "LANG") if k in os.environ}
    env.update(HOME=str(work / "empty-home"), CHIRON_TOKEN_FILE=str(token_path))

    def run(*args, structured=True):
        out = subprocess.check_output(
            [str(v) for v in args], env=env, cwd=work, timeout=180, text=True
        )
        return json.loads(out) if structured else out

    def install(wheel):
        run(
            py,
            "-I",
            "-m",
            "pip",
            "--isolated",
            "--disable-pip-version-check",
            "install",
            "--no-deps",
            "--no-index",
            "--force-reinstall",
            wheel,
            structured=False,
        )

    def cli_call(*args):
        return run(cli, "--data-dir", data, *args)

    install(opts.rc1_wheel)
    seed = run(py, "-I", Path(__file__).resolve(), "seed-rc1", data, token_path)
    old_public, old_private = snapshot(data / "public.sqlite3"), snapshot(data / "private.sqlite3")
    install(next((work / "build").glob("*.whl")))
    profile = cli_call("profile")
    require(
        profile["profile"]["major"] == "합성 전공" and len(profile["experiences"]) == 1,
        "Synthetic owner profile not preserved",
    )
    public, private = snapshot(data / "public.sqlite3"), snapshot(data / "private.sqlite3")
    require(
        old_public[0] == 8
        and public[0] >= 9
        and all(public[1].get(table) == rows for table, rows in old_public[1].items()),
        "rc1 public rows changed during migration",
    )
    require(private == old_private, "rc1 private rows changed during migration")
    app = cli_call("application", seed["opportunity"])["application"]
    require(
        len(app["drafts"]) == 1
        and app["drafts"][0]["id"] == seed["draft"]
        and app["drafts"][0]["review_status"] == "approved",
        "Historical draft lost",
    )
    with sqlite3.connect((data / "public.sqlite3").as_uri() + "?mode=ro", uri=True) as db:
        relevant = db.execute(
            "SELECT scan_id FROM skill_scan_queue WHERE mode='fixture'"
        ).fetchall()
        require(
            relevant == [(seed["scan"],)], "Migration did not queue only the failed fixture scan"
        )
    builder = cli_call("builder-preflight")
    require(
        builder["public_db_unchanged"] and len(builder["matching_operations"]) == 7,
        "Installed builder contract parity failed",
    )
    args = ("skill-monitor", "--mode", "fixture", "--max-evaluations", "1")
    first, again = cli_call(*args), cli_call(*args)
    reviewed = next((r for r in first["runs"] if r["name"] == "pypdf"), {})
    require(
        first["scans_processed"] == 1
        and first["evaluations_started"] == 1
        and reviewed.get("status") == "IMPROVED_ON_SAMPLE",
        "Installed monitor did not evaluate the historical diagnostic",
    )
    require(
        again["scans_processed"] == 0 and again["evaluations_started"] == 0,
        "Installed monitor repeated completed work",
    )
    require(snapshot(data / "private.sqlite3") == old_private, "Public tools changed private rows")
    receipt["public_only_gate_created_private_db"] = receipt.pop("private_db_created")
    return receipt | {
        "schema": "chiron.032.installed-upgrade/1",
        "rc1_upgrade": {
            "synthetic_private_db_created": True,
            "baseline_product_commit": json.loads(previous)["git_commit"],
            "baseline_wheel_sha256": wheel_digest,
            "public_schema_before": old_public[0],
            "public_schema_after": public[0],
            "preexisting_public_tables_unchanged": len(old_public[1]),
            "private_schema_before": old_private[0],
            "private_schema_after": private[0],
            "private_tables_unchanged": len(private[1]),
            "approved_draft_preserved": True,
            "sqlite_integrity_and_foreign_keys": True,
        },
        "installed_builder_preflight": builder,
        "installed_skill_monitor": {
            "mode": "fixture",
            "scans_backfilled": len(relevant),
            "initial_evaluations": first["evaluations_started"],
            "rerun_evaluations": again["evaluations_started"],
            "result": reviewed,
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--checkout", type=Path, default=ROOT)
    parser.add_argument("--revision", required=True)
    parser.add_argument(
        "--rebuilt-dir",
        type=Path,
        help="Compare the independent wheel and ZIP to the tested artifacts",
    )
    parser.add_argument(
        "--input-kind", choices=("git-commit", "temporary-snapshot"), default="git-commit"
    )
    for name in (
        "build-python",
        "runtime-python",
        "wheelhouse",
        "baseline-wheel",
        "rc1-wheel",
        "output",
    ):
        parser.add_argument("--" + name, required=True, type=lambda s: Path(s).absolute())
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="chiron-032-installed-") as tmp:
        result = upgrade(args, Path(tmp).resolve())
    if args.rebuilt_dir:
        matched = {}
        for name, expected in result["build"].items():
            artifact = args.rebuilt_dir / name
            observed = {
                "bytes": artifact.stat().st_size,
                "sha256": hashlib.sha256(artifact.read_bytes()).hexdigest(),
            }
            if observed != expected:
                raise ValueError(f"Rebuilt artifact differs from tested installation: {name}")
            matched[name] = observed
        result["independent_rebuild"] = {"matches_tested_artifacts": True, "files": matched}
    args.output.write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    if sys.argv[1:2] == ["seed-rc1"]:
        seed_rc1(Path(sys.argv[2]), Path(sys.argv[3]))
    else:
        main()

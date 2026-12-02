"""Build from a Git commit, install offline and compare synthetic 0.3.2 owner rows on upgrade."""

import argparse
import hashlib
import json
import os
import runpy
import sqlite3
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
BASE = "7a23d3e95772a2e22136f342083484d20dd66a17"
CHECKPOINT = "951d887eadee9b90a6a8ff8401e2c6f641de1a65"
LEGACY = ROOT / "verification/032-next/package/verify.py"


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def measure(opts, work):
    old = runpy.run_path(str(LEGACY))
    common = runpy.run_path(str(ROOT / "verification/prebuilder-oss/package/verify.py"))
    require = common["require"]
    snapshot = old["snapshot"]
    pinned = json.loads(
        subprocess.check_output(
            ["git", "-C", ROOT, "show", CHECKPOINT + ":verification/032-next/package/receipt.json"]
        )
    )
    expected = pinned["build"][opts.stable_wheel.name]
    require(
        pinned["git_commit"] == BASE and expected["sha256"] == digest(opts.stable_wheel),
        "Stable wheel does not match the authenticated 0.3.2 receipt",
    )
    receipt = common["verify"](opts, work)
    require(receipt["version"] == "0.3.3", "Unexpected candidate package version")
    retained = {}
    for name, info in receipt["build"].items():
        path = opts.retained / name
        observed = {"bytes": path.stat().st_size, "sha256": digest(path)}
        require(observed == info, "Independent build mismatch for " + name)
        retained[name] = observed
    python = work / "venv/bin/python"
    cli = work / "venv/bin/chiron-core"
    token = work / "synthetic.token"
    data = work / "stable-seed"
    env = {key: os.environ[key] for key in ("PATH", "TMPDIR", "LANG") if key in os.environ}
    env.update(HOME=str(work / "empty-home"), CHIRON_TOKEN_FILE=str(token))

    def run(*args, as_json=True):
        output = subprocess.check_output(
            [str(item) for item in args], cwd=work, env=env, text=True, timeout=180
        )
        return json.loads(output) if as_json else output.strip()

    def install(path):
        run(
            python,
            "-I",
            "-m",
            "pip",
            "--isolated",
            "--disable-pip-version-check",
            "install",
            "--no-cache-dir",
            "--no-index",
            "--no-deps",
            "--force-reinstall",
            path,
            as_json=False,
        )

    def call(*args):
        return run(cli, "--data-dir", data, *args)

    install(opts.stable_wheel)
    seeded = run(python, "-I", LEGACY, "seed-rc1", data, token)
    old_public = snapshot(data / "public.sqlite3")
    old_private = snapshot(data / "private.sqlite3")
    require(old_public[0] == 9 and old_private[0] == 3, "Unexpected stable schemas")
    install(opts.retained / "project_chiron-0.3.3-py3-none-any.whl")
    profile = call("profile")
    app = call("application", seeded["opportunity"])["application"]
    require(
        profile["profile"]["major"] == "합성 전공" and len(profile["experiences"]) == 1,
        "Installed owner profile or experience changed",
    )
    require(
        len(app["drafts"]) == 1
        and app["drafts"][0]["id"] == seeded["draft"]
        and app["drafts"][0]["review_status"] == "approved",
        "Draft lost on upgrade",
    )
    public = snapshot(data / "public.sqlite3")
    private = snapshot(data / "private.sqlite3")
    require(
        all(public[1].get(k) == v for k, v in old_public[1].items()),
        "Preexisting public table rows changed on upgrade",
    )
    require(private == old_private, "Private rows or schema changed on upgrade")
    added = sorted(set(public[1]) - set(old_public[1]))
    require(
        public[0] == 10 and added == ["skill_advisory_reviews"], "Unexpected migrated public schema"
    )
    with sqlite3.connect((data / "public.sqlite3").as_uri() + "?mode=ro", uri=True) as db:
        require(
            db.execute("SELECT count(*) FROM skill_advisory_reviews").fetchone() == (0,),
            "Upgrade manufactured a security review",
        )
    preflight = call("builder-preflight")
    require(
        preflight["version"] == receipt["version"]
        and preflight["public_db_unchanged"]
        and set(preflight["matching_operations"]) == set(receipt["builder_operations_called"])
        and len(preflight["rejected_calls"]) == 3,
        "Installed builder preflight failed",
    )
    require(
        public == snapshot(data / "public.sqlite3")
        and private == snapshot(data / "private.sqlite3"),
        "Builder rehearsal changed the upgraded user's databases",
    )
    return receipt | {
        "schema": "chiron.033.installed-upgrade/1",
        "public_only_gate_created_private_db": receipt.pop("private_db_created"),
        "stable_upgrade": {
            "baseline_product_commit": BASE,
            "baseline_wheel_sha256": expected["sha256"],
            "previous_public_schema": old_public[0],
            "new_public_schema": public[0],
            "unchanged_previous_public_tables": sorted(old_public[1]),
            "public_tables_added_empty": added,
            "private_schema": private[0],
            "unchanged_private_tables": sorted(private[1]),
            "approved_draft_preserved": True,
            "owner_profile_and_experience_read": True,
            "sqlite_integrity_and_foreign_keys": True,
            "public_and_private_rows_equal_after_builder_rehearsal": True,
        },
        "installed_builder_preflight": preflight,
        "second_build_equal": retained,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--revision", required=True)
    for key in (
        "build-python",
        "runtime-python",
        "wheelhouse",
        "baseline-wheel",
        "stable-wheel",
        "retained",
        "output",
    ):
        parser.add_argument("--" + key, required=True, type=lambda raw: Path(raw).absolute())
    opts = parser.parse_args()
    opts.checkout, opts.input_kind = ROOT, "git-commit"
    with tempfile.TemporaryDirectory(prefix="chiron-033-install-") as tmp:
        result = measure(opts, Path(tmp).resolve())
    opts.output.write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    main()

"""Build a fixed Git revision, inspect its public ZIP and test only the installed wheel."""

import argparse
import hashlib
import json
import os
import platform
import sqlite3
import subprocess
import sys
import tempfile
import zipfile
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
TARGET = "macos-arm64-cp314"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def sha(content):
    return hashlib.sha256(content).hexdigest()


def schema(data):
    with sqlite3.connect((data / "public.sqlite3").as_uri() + "?mode=ro", uri=True) as db:
        return {
            "version": db.execute("PRAGMA user_version").fetchone()[0],
            "comparison_column": "comparison"
            in {row[1] for row in db.execute("PRAGMA table_info(skill_reviews)")},
        }


def verify(opts, work):
    checkout = opts.checkout.resolve()
    baseline = opts.baseline_wheel.resolve()
    house = opts.wheelhouse.resolve()
    home = work / "empty-home"
    home.mkdir()
    data = work / "public"
    env = {key: os.environ[key] for key in ("PATH", "TMPDIR", "LANG") if key in os.environ}
    env.update(
        HOME=str(home), XDG_CONFIG_HOME=str(home / "config"), XDG_DATA_HOME=str(home / "data")
    )

    def run(args, *, json_result=False):
        result = subprocess.run(
            [str(v) for v in args],
            cwd=work,
            env=env,
            check=True,
            stdout=subprocess.PIPE,
            text=True,
            timeout=180,
        )
        return json.loads(result.stdout) if json_result else result.stdout.strip()

    def git_file(revision, name):
        return subprocess.check_output(
            ["git", "-C", str(checkout), "show", f"{revision}:{name}"], cwd=work, env=env
        )

    original = json.loads((checkout / "verification/v031/published-downloads.json").read_bytes())
    require(
        original["assets"][baseline.name]["sha256"] == sha(baseline.read_bytes()),
        "Unverified baseline wheel",
    )
    build = work / "build"
    meta = run(
        [
            opts.build_python,
            checkout / "scripts/build_distribution.py",
            "--revision",
            opts.revision,
            "--output",
            build,
            "--public",
            "--wheelhouse",
            f"{TARGET}={house}",
        ],
        json_result=True,
    )
    rev = meta["commit"]
    version = meta["version"]
    archive = build / f"project-chiron-v{version}.zip"
    wheel = build / f"project_chiron-{version}-py3-none-any.whl"
    verified = run(
        [
            opts.build_python,
            checkout / "scripts/verify_release.py",
            archive,
            "--sha256",
            meta["files"][archive.name]["sha256"],
        ],
        json_result=True,
    )
    require(
        verified["git_commit"] == rev and verified["distribution"] == "public-synthetic",
        "Unexpected release manifest",
    )
    extract = work / "extracted"
    with zipfile.ZipFile(archive) as z:
        names = set(z.namelist())
        require(
            not any(
                n.startswith(("project-chiron/verification/", "project-chiron/benchmarks/"))
                for n in names
            ),
            "QA dataset in public archive",
        )
        require(
            z.read("project-chiron/dist/" + wheel.name) == wheel.read_bytes(),
            "Archive embeds a different wheel",
        )
        z.extractall(extract)
    package = extract / "project-chiron"
    locked = package / "wheelhouses" / TARGET
    venv = work / "venv"
    run([opts.runtime_python, "-I", "-m", "venv", venv])
    py = venv / "bin/python"
    cli = venv / "bin/chiron-core"

    def pip(*args):
        run(
            [
                py,
                "-I",
                "-m",
                "pip",
                "--isolated",
                "--disable-pip-version-check",
                "install",
                "--no-cache-dir",
                "--no-index",
                *args,
            ]
        )

    def call(*args):
        return run([cli, "--data-dir", data, *args], json_result=True)

    pip("--find-links", locked, "--require-hashes", "-r", locked / "requirements.lock")
    pip("--no-deps", baseline)
    old = call("init-sample")
    old_item = call("search", "--keyword", "장학", "--source-id", "fixture:install")["items"][0]
    old_schema = schema(data)
    pip("--no-deps", wheel)
    run([py, "-I", "-m", "pip", "--isolated", "--disable-pip-version-check", "check"])
    installed = run(
        [
            py,
            "-I",
            "-c",
            "import chiron,sysconfig,json,importlib.metadata as m,sys; print(json.dumps([chiron.__file__,sysconfig.get_path('data'),m.version('project-chiron'),sys.version.split()[0]]))",
        ],
        json_result=True,
    )
    require(
        Path(installed[0]).is_relative_to(venv) and installed[2] == version,
        "Installed module did not resolve inside venv",
    )
    packaged_registry = Path(installed[1]) / "share/project-chiron/configs/skill_registry.json"
    require(
        packaged_registry.read_bytes() == git_file(rev, "configs/skill_registry.json"),
        "Registry snapshot mismatch",
    )
    fresh = work / "fresh"
    manifest = run([cli, "--data-dir", fresh, "builder-contract"], json_result=True)
    require(
        not fresh.exists() and manifest["access"] == "public_read_only", "Contract created storage"
    )
    expected = {
        "search_opportunities",
        "get_opportunity",
        "get_coverage",
        "get_source_status",
        "list_sources",
        "get_opportunity_evidence",
        "get_opportunity_history",
    }
    require(
        {op["name"] for op in manifest["operations"]} == expected, "Unexpected builder operations"
    )
    seed = run([cli, "--data-dir", fresh, "init-sample"], json_result=True)
    require(
        seed["created"]
        and seed["sample_mode"] == "fixture"
        and seed["stored_unique_opportunities"] == 1
        and seed["direct_https_requests"] == 0,
        "Fresh install fixture mismatch",
    )
    # The service's public builder is intentionally read-only. Migrate an older DB via the operator entry point first.
    upgraded = call("init-sample")
    after = call("search", "--keyword", "장학", "--source-id", "fixture:install")["items"][0]
    require(
        old["stored_unique_opportunities"] == 1 and not upgraded["created"] and old_item == after,
        "Upgrade changed the public item",
    )
    current = schema(data)
    require(
        not old_schema["comparison_column"]
        and current["comparison_column"]
        and current["version"] > old_schema["version"]
        and current == schema(fresh),
        "Public migration failed",
    )
    request = work / "request.json"

    def builder(operation, arguments):
        request.write_text(
            json.dumps(
                {"contract": manifest["contract"], "operation": operation, "arguments": arguments},
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        return run([cli, "--data-dir", fresh, "builder-call", request], json_result=True)["result"]

    found = builder("search_opportunities", {"source_id": "fixture:install", "keyword": "장학"})[
        "items"
    ]
    require(len(found) == 1 and found[0]["id"] == after["id"], "Fresh installation search mismatch")
    key = found[0]["id"]
    for operation, args in (
        ("get_opportunity", {"opportunity_id": key}),
        ("get_opportunity_evidence", {"opportunity_id": key}),
        ("get_opportunity_history", {"opportunity_id": key}),
        ("list_sources", {}),
        ("get_source_status", {"source_id": "fixture:install"}),
        ("get_coverage", {}),
    ):
        require(bool(builder(operation, args)), f"No result from {operation}")
    result = call("skill-discover", "ATTACHMENT_FAILED", "--evaluate")
    pdf = next(r for r in result["evaluation"]["results"] if r["name"] == "pypdf")
    require(
        pdf.get("total") == 2 and pdf.get("candidate_passed") == 2,
        "Packaged evaluation could not run the two PDF samples",
    )
    root = Path(installed[0]).parent
    for case in pdf["cases"]:
        require(
            sha((root / "skill_samples" / case["case"]).read_bytes()) == case["input_sha256"],
            "Sample digest mismatch",
        )
    require(
        not any((d / "private.sqlite3").exists() for d in (fresh, data)), "Unexpected private DB"
    )
    return {
        "schema": "chiron.prebuilder-package/1",
        "observed_at": datetime.now(UTC).isoformat(),
        "input_kind": opts.input_kind,
        "git_commit": rev,
        "git_tree": run(["git", "-C", checkout, "rev-parse", rev + "^{tree}"]),
        "version": version,
        "python": installed[3],
        "platform": platform.platform(),
        "build": meta["files"],
        "zip_verified_members": verified["verified_files"],
        "offline_target": TARGET,
        "installed_from_wheel": True,
        "pip_check": True,
        "archived_wheel_identical": True,
        "fresh_public_records": seed["stored_unique_opportunities"],
        "builder_operations_called": sorted(expected),
        "source_id": "fixture:install",
        "fixture_id": key,
        "public_upgrade": {
            "baseline": original["tag"],
            "before": old_schema,
            "after": current,
            "full_item_identical": True,
        },
        "registry_sha256": sha(packaged_registry.read_bytes()),
        "pdf_evaluation": {
            k: pdf[k]
            for k in ("installed_version", "total", "baseline_passed", "candidate_passed", "status")
        },
        "private_db_created": False,
        "external_release_created": False,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--checkout", type=Path, default=ROOT)
    parser.add_argument("--revision", default="HEAD")
    parser.add_argument(
        "--input-kind", choices=("git-commit", "temporary-snapshot"), default="git-commit"
    )
    parser.add_argument("--build-python", required=True, type=Path)
    parser.add_argument("--runtime-python", required=True, type=Path)
    parser.add_argument("--wheelhouse", required=True, type=Path)
    parser.add_argument("--baseline-wheel", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    # Keep the supplied virtual environment (resolving a venv's Python symlink changes its packages).
    args.build_python = args.build_python.absolute()
    args.runtime_python = args.runtime_python.absolute()
    if sys.platform != "darwin" or platform.machine() != "arm64":
        parser.error("This profile uses the reviewed macOS arm64 CPython 3.14 wheelhouse")
    with tempfile.TemporaryDirectory(prefix="chiron-package-gate-") as folder:
        receipt = verify(args, Path(folder).resolve())
    args.output.write_text(
        json.dumps(receipt, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    main()

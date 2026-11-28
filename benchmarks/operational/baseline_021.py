"""Verify and summarize independent baseline measurements from a detached v0.2.1rc1 checkout."""

import argparse
import hashlib
import json
import subprocess
from datetime import UTC, datetime
from pathlib import Path

BASELINE = "1540673b00f0582e6dbb913e3a0755a72d8d836e"
RELEASE_SHA = "831b69a81f669166d8e072aed1ce3272152d8d7588bbe51782a7df0966eb4a07"
WHEEL_SHA = "60cf0276b304d37e1a0515eee29caf887ba65ba01b11418c481b898f8349966f"
IDENTITY = "95d591a202f47514676c342a0904b262b93d08509ffd2d9f228a8010e58a22a8"


def read(path):
    return json.loads(path.read_bytes())


def file_hash(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def require(condition, message):
    if not condition:
        raise ValueError(message)


def verify(tree, evidence):
    commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=tree, text=True).strip()
    require(commit == BASELINE, "Unexpected source revision")
    require(
        not subprocess.check_output(["git", "status", "--porcelain"], cwd=tree),
        "The baseline checkout must be clean",
    )
    suites = {}
    for abi in ("312", "314", "315"):
        result = read(evidence / f"gate-{abi}.json")
        reference = read(tree / f"benchmarks/compatibility/candidate_macos_{abi}.json")
        require(
            result["source_version"] == "0.2.1rc1"
            and result["source_mode"] == "supplied_source_tree",
            "Expected an independent candidate-tree run",
        )
        require(
            result["measured_sources"]["before"]
            == result["measured_sources"]["after"]
            == reference["measured_sources"]["after"],
            "Measured sources differ from the verified release",
        )
        require(
            len(result["local_gates"]) == 9 and set(result["local_gates"].values()) == {"PASSED"},
            "An independent compatibility gate failed",
        )
        require(
            all(result["mcp_sdk_stdio"]["successful_calls"].values())
            and len(result["mcp_sdk_stdio"]["successful_calls"]) == 7,
            "Live SDK calls incomplete",
        )
        for profile, passed in [("core", 234), ("sdk", 246)]:
            unit = result["unit_tests"][profile]
            require(
                unit["successful"]
                and unit["ran"] == 248
                and unit["passed"] == passed
                and not unit["failed"]
                and len(unit["skips"]) == 248 - passed,
                "Suite totals differ from release",
            )
        suites[abi] = {
            "platforms": result["platforms"],
            "tests": result["unit_tests"],
            "local_gates": result["local_gates"],
            "mcp_public_tool_calls": result["mcp_sdk_stdio"]["successful_calls"],
        }
    source_fingerprints = result["measured_sources"]["before"]
    projected = read(evidence / "public.json")
    public = projected["reference"]
    require(
        projected["candidate"] == public
        and not any(projected["difference"]["regressions"].values())
        and projected["difference"]["whole_records_differ"] == 0,
        "Independently initialized public stores disagree",
    )
    require(
        public["identity_sha256"] == IDENTITY
        and public["counts"]["opportunities"] == 218
        and public["counts"]["observation_versions"] == 221
        and public["supplied_field_claims"] == 376
        and public["preserved_on_reinitialization"]
        and not public["private_db_created"],
        "Public field and history inventory failed",
    )
    lifecycle = read(evidence / "lifecycle/installed-lifecycle.json")
    expected = [f"S{i:02d}" for i in range(1, 17)]
    require(
        lifecycle["scenario_ids_verified"] == expected
        and lifecycle["sources"]["updated"]["artifact_sha256"] == RELEASE_SHA
        and lifecycle["sources"]["updated"]["wheel_sha256"] == WHEEL_SHA
        and lifecycle["kit"]["updated_kit_origin"] == "embedded release kit",
        "Incorrect native release or lifecycle coverage",
    )
    for name, digest in lifecycle["sidecar_sha256"].items():
        require(
            file_hash(evidence / "lifecycle" / name) == digest, "Lifecycle sidecar hash mismatch"
        )
    require(
        lifecycle["paid_api_calls"] == 0 and lifecycle["model_turns_requested"] == 0,
        "Expected a local protocol probe",
    )
    upgrades = {}
    for route in ("core312", "sdk312", "sdk314", "sdk315"):
        taken = read(evidence / f"upgrade-{route}.json")
        old = taken["before"]
        new = taken["after"]
        require(
            taken["wheel_sha256"] == WHEEL_SHA
            and old["public_schema"] == 1
            and new["public_schema"] == 6
            and old | {"public_schema": 6} == new
            and taken["doctor_passed"]
            and taken["same_generation_on_reinstall"],
            "A legacy DB migration failed",
        )
        upgrades[route] = {
            k: taken[k]
            for k in (
                "python",
                "profile",
                "historical_revision",
                "before",
                "after",
                "backup_public_schema",
                "doctor_passed",
                "same_generation_on_reinstall",
                "mcp_tools_called",
            )
        }
    build = read(evidence / "build.json")
    require(
        build["commit"] == BASELINE
        and build["original_release"]["zip_sha256"] == RELEASE_SHA
        and build["both_match_distributed_release"]
        and len(build["independent_builds"]) == 2,
        "Offline double-build differs from release",
    )
    direct = read(evidence / "direct.json")
    live = direct["direct_https"].get("mode") == "live" and "stages" in direct["direct_https"]
    offline = all(
        direct[stage].get("status") == "NOT_ATTEMPTED"
        for stage in ("direct_https", "rest_loopback")
    )
    require(
        (live or offline) and "rest_loopback" in direct,
        "Missing network observation or an explicit offline status",
    )
    return {
        "schema_version": 1,
        "observed_at_utc": datetime.now(UTC).isoformat(timespec="seconds"),
        "release": "0.2.1rc1",
        "source_commit": commit,
        "checkout": "new detached local Git clone; clean after verification",
        "measured_source_fingerprints": source_fingerprints,
        "suites": suites,
        "public_sample": public,
        "two_virgin_databases_difference": projected["difference"],
        "legacy_migrations": upgrades,
        "installation_lifecycle": {
            k: lifecycle[k]
            for k in (
                "platform",
                "installer_python",
                "native_client",
                "sources",
                "kit",
                "scenario_ids_verified",
                "scenarios",
                "sidecar_sha256",
                "model_turns_requested",
                "paid_api_calls",
                "elapsed_total_seconds",
            )
        },
        "reproducible_release": build,
        "engine_network_single_run": direct,
        "status": {
            "local_baseline": "PASSED",
            "network_measured_separately": live,
            "remote_ci_executed": False,
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tree", type=Path, required=True)
    parser.add_argument("--evidence", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    report = verify(args.tree.resolve(), args.evidence.resolve())
    args.output.write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    main()

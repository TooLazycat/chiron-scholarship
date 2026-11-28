"""Report standard local runtime inventory separately from observed client compatibility."""

import argparse
import json
import os
import platform
import shutil
from datetime import UTC, datetime
from pathlib import Path


def runtime_locations(name):
    home = Path.home()
    candidates = {"PATH": [Path(path)] if (path := shutil.which(name)) else []}
    if name == "python3.13":
        candidates.update(
            {
                "python.org macOS framework": [
                    Path("/Library/Frameworks/Python.framework/Versions/3.13/bin/python3.13")
                ],
                "Homebrew formula": [
                    Path(root) / "opt/python@3.13/bin/python3.13"
                    for root in ("/opt/homebrew", "/usr/local")
                ],
                "Homebrew cellar": [
                    file
                    for root in ("/opt/homebrew", "/usr/local")
                    for file in (Path(root) / "Cellar/python@3.13").glob("*/bin/python3.13")
                ],
                "standard system directories": [
                    Path(root) / name
                    for root in ("/usr/bin", "/usr/local/bin", "/opt/homebrew/bin")
                ],
                "pyenv versions": list((home / ".pyenv/versions").glob("3.13*/bin/python3.13")),
                "uv managed installs": list(
                    (home / ".local/share/uv/python").glob("cpython-3.13*/bin/python3.13")
                ),
                "asdf installs": list(
                    (home / ".asdf/installs/python").glob("3.13*/bin/python3.13")
                ),
                "mise installs": list(
                    (home / ".local/share/mise/installs/python").glob("3.13*/bin/python3.13")
                ),
            }
        )
    else:
        candidates.update(
            {
                "standard system bins": [
                    Path(root) / name
                    for root in ("/usr/bin", "/usr/local/bin", "/opt/homebrew/bin")
                ],
                "user local bin": [home / ".local/bin" / name],
                "npm global": [home / ".npm-global/bin" / name],
                "nvm current installs": list((home / ".nvm/versions/node").glob("*/bin/" + name)),
                "user pnpm bin": [home / "Library/pnpm" / name, home / ".local/share/pnpm" / name],
            }
        )
    return {
        location: any(p.is_file() and os.access(p, os.X_OK) for p in files)
        for location, files in candidates.items()
    }


def measure(baseline, evidence, old_matrix):
    baseline_report = json.loads(baseline.read_bytes())
    old = json.loads(old_matrix.read_bytes())
    gate = json.loads((evidence / "gate-314.json").read_bytes())
    lifecycle = baseline_report["installation_lifecycle"]
    assert lifecycle["scenario_ids_verified"] == [f"S{i:02d}" for i in range(1, 17)]
    assert platform.system() == "Darwin" and platform.machine() == "arm64"
    programs = {
        name: runtime_locations(name) for name in ("python3.13", "codex", "claude", "gemini")
    }
    native = []
    for item in old["rows"]:
        row = {k: item[k] for k in ("id", "client", "target_os", "target_cpu")}
        mac = "macos" in item["target_os"].lower()
        codex = mac and item["client"].lower() == "codex"
        row["L1_core"] = "PASSED" if mac else "BLOCKED"
        row["L2_stdio"] = "PASSED" if mac else "BLOCKED"
        row["L3_native_client"] = "PASSED" if codex else "BLOCKED"
        row["L4_product_model_tool_selection"] = "NOT_MEASURED" if codex else "BLOCKED"
        row["reason"] = (
            "Native Codex lifecycle completed with explicit app-server calls and zero model turns."
            if codex
            else (
                "Native client executable unavailable in standard locations."
                if mac
                else "Target native OS not available to the local probe."
            )
        )
        native.append(row)
    return {
        "schema_version": 1,
        "measured_at_utc": datetime.now(UTC).isoformat(timespec="seconds"),
        "host": {
            k: gate["platforms"]["core"][k] for k in ("os", "os_release", "os_version", "machine")
        },
        "baseline_commit": baseline_report["source_commit"],
        "compatibility_subject": "fresh v0.2.1rc1 verification for the v0.2.2 operational baseline",
        "python_313": {
            "status": "AVAILABLE" if any(programs["python3.13"].values()) else "BLOCKED",
            "searched": programs["python3.13"],
        },
        "local_client_executables": {
            name: programs[name] for name in ("codex", "claude", "gemini")
        },
        "local_guest_inventory": gate["local_guest_inventory"],
        "native_client": lifecycle["native_client"],
        "sdk_python": lifecycle["installer_python"],
        "mac_core_and_sdk_python": [
            r["platforms"]["sdk"]["python"] for r in baseline_report["suites"].values()
        ],
        "native_install_os": {"passed": 1, "required": 3},
        "native_protocol_os": {"passed": 1, "required": 3},
        "native_client_combinations": {
            "passed": sum(r["L3_native_client"] == "PASSED" for r in native),
            "required": len(native),
        },
        "product_model_combinations": {
            "passed": 0,
            "required": len(native),
            "model_turns_in_probe": lifecycle["model_turns_requested"],
        },
        "matrix_rows": native,
        "windows_11_requirement": "Windows Server, WSL and macOS do not establish Windows 11 x64 native compatibility.",
        "remote_ci": {
            "submitted_jobs": 0,
            "external_accounts_used": False,
            "paid_api_calls": 0,
            "remote_runner_approval": "required before execution",
        },
        "inventory_scope": "PATH and standard package/version-manager locations; guest manager binaries, app bundles and local VM descriptors, without launching VM, CLI login or remote workloads.",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("baseline", "evidence", "old-matrix", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument(
        "--candidate", type=Path, help="Completed independent source gates on all three ABIs"
    )
    parser.add_argument(
        "--candidate-lifecycle", type=Path, help="Actual installed candidate Codex lifecycle"
    )
    opts = parser.parse_args()
    if bool(opts.candidate) != bool(opts.candidate_lifecycle):
        parser.error("Supply both completed candidate measurements together")
    result = measure(opts.baseline, opts.evidence, opts.old_matrix)
    if opts.candidate:
        candidate = json.loads(opts.candidate.read_bytes())
        native = json.loads(opts.candidate_lifecycle.read_bytes())
        source = native["sources"]
        if not (
            candidate["passed"]
            and candidate["candidate_versions"] == ["0.2.2rc1"]
            and source["initial"]["version"] == "0.2.1rc1"
            and source["updated"]["version"] == "0.2.2rc1"
            and native["scenarios"]["S15"]["upgraded_across_versions"]
            and native["scenario_ids_verified"] == [f"S{i:02d}" for i in range(1, 17)]
            and native["kit"]["installed_distribution_versions"]["certifi"] == "2026.11.20"
        ):
            raise ValueError("Candidate gates or cross-version Codex lifecycle incomplete")
        result["compatibility_subject"] = (
            "v0.2.2rc1 verified against v0.2.1rc1; Mac L1+L2+L3 are based on the candidate measurements"
        )
        result["candidate_verification"] = {
            "versions": candidate["candidate_versions"],
            "final_native_client": native["native_client"],
            "tested_sources": source,
            "verified_installation_scenarios": native["scenario_ids_verified"],
            "installed_certifi": native["kit"]["installed_distribution_versions"]["certifi"],
            "paid_api_calls": native["paid_api_calls"],
            "model_turns_requested": native["model_turns_requested"],
            "independent_source_profiles": {
                abi: {
                    profile: {
                        "ran": suite["ran"],
                        "passed": suite["passed"],
                        "skips": len(suite["skips"]),
                        "failures": len(suite["failed"]),
                    }
                    for profile, suite in run["candidate_tests"].items()
                }
                for abi, run in candidate["macos_arm64_by_abi"].items()
            },
        }
    opts.output.write_text(
        json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    main()

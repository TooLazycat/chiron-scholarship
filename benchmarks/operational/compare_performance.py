"""Compare like-for-like installed macOS stdio samples and keep the archived release values visible."""

import argparse
import json
from datetime import UTC, datetime
from pathlib import Path


def read(path):
    return json.loads(path.read_bytes())


def public_metrics(result):
    if (
        result["stored_records"] != 218
        or result["process_spawn_through_initialize"]["n"] != 5
        or result["korean_search_three_results"]["n"] != 25
    ):
        raise ValueError("Unexpected public benchmark sample size")
    return {
        "init_median_ms": result["process_spawn_through_initialize"]["median_ms"],
        "init_p95_ms": result["process_spawn_through_initialize"]["p95_nearest_rank_ms"],
        "search_median_ms": result["korean_search_three_results"]["median_ms"],
        "search_p95_ms": result["korean_search_three_results"]["p95_nearest_rank_ms"],
        "peak_server_child_rss_bytes": result["peak_server_child_rss_bytes"],
    }


def personal_metrics(result):
    if (
        result["samples"] != 25
        or result["stored_opportunities"] != 218
        or not result["all_calls_validated"]
    ):
        raise ValueError("Unexpected private benchmark sample size")
    return {
        "recommend_median_ms": result["median_ms"],
        "recommend_p95_ms": result["p95_nearest_rank_ms"],
    }


def run(archived, prior_public, current_public, prior_personal, current_personal):
    for item in (archived, prior_public, current_public):
        if any(
            item[key] != archived[key]
            for key in ("os", "machine", "probe_python", "sdk", "protocol")
        ):
            raise ValueError("Incompatible reference platform, SDK or protocol")
    if any(
        item["server_version"] != "0.2.1rc1" for item in (archived, prior_public, prior_personal)
    ) or any(item["server_version"] != "0.2.2rc1" for item in (current_public, current_personal)):
        raise ValueError("Benchmark server version differs from the requested releases")
    if any(
        item["os"] != archived["os"]
        or item["python"] != archived["probe_python"]
        or item["protocol"] != archived["protocol"]
        for item in (prior_personal, current_personal)
    ):
        raise ValueError("Private benchmark Python, host or protocol differs")
    old = public_metrics(prior_public) | personal_metrics(prior_personal)
    new = public_metrics(current_public) | personal_metrics(current_personal)
    return {
        "checked_at_utc": datetime.now(UTC).isoformat(timespec="seconds"),
        "host": archived["os"],
        "python": archived["probe_python"],
        "sdk": archived["sdk"],
        "archived_public_021": archived,
        "remeasured_021": {"public": prior_public, "personal": prior_personal},
        "candidate_022": {"public": current_public, "personal": current_personal},
        "relative_change_percent_from_remeasured_021": {
            key: round(100 * (new[key] / value - 1), 2) for key, value in old.items()
        },
        "scope": "One Mac, five real stdio child processes and 25 validated calls per task. Query measurements follow a get_coverage or get_profile warmup in each process. Peak RSS uses RUSAGE_CHILDREN; values are not multi-host estimates.",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    keys = ("archived", "prior-public", "current-public", "prior-personal", "current-personal")
    for key in (*keys, "prior-install", "current-install", "output"):
        parser.add_argument("--" + key, required=True, type=Path)
    args = parser.parse_args()
    values = [read(getattr(args, k.replace("-", "_"))) for k in keys]
    report = run(*values)
    artifacts = {}
    for path, expected in ((args.prior_install, "0.2.1rc1"), (args.current_install, "0.2.2rc1")):
        state = read(path)["state"]
        if state["version"] != expected or state["profile"] != "mcp" or not state["offline"]:
            raise ValueError("Installed profile does not match the recorded benchmark")
        artifacts[expected] = {
            "wheel_sha256": state["sha256"],
            "kit_lock_sha256": state["lock_sha256"],
        }
    report["installed_artifacts"] = artifacts
    args.output.write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    main()

"""Run rc1 and the monitor against the same authored diagnoses in disposable public databases."""

import argparse
import hashlib
import io
import json
import platform
import subprocess
import sys
import tarfile
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "src"))

from chiron.core import Health, Scan, Source  # noqa: E402
from chiron.opportunities import OpportunityStore  # noqa: E402
from chiron.skill_evaluation import PACKAGE_TREES, _package_tree, distribution  # noqa: E402

BASE = "966489024e0f5d098838cb825de0829ece8d6045"
PANEL = (
    "ATTACHMENT_FAILED",
    "FEED_PARSE_FAILED",
    "ATTACHMENT_FAILED",
    "ROBOTS_UNVERIFIED",
    "FEED_PARSE_FAILED",
    "ATTACHMENT_FAILED",
)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def cli(repo, data, *args):
    process = subprocess.run(
        [sys.executable, "-I", "-B", repo / "run_chiron.py", "--data-dir", data, *args],
        env={"HOME": str(data.parent), "TMPDIR": str(data.parent)},
        cwd=data.parent,
        capture_output=True,
        check=True,
        timeout=60,
        text=True,
    )
    return json.loads(process.stdout)


def compare():
    for name, expected in PACKAGE_TREES.items():
        package = distribution(name)
        if _package_tree(Path(package.locate_file(name))) != expected:
            raise ValueError(f"Required installed pinned source tree for {name}")
    with TemporaryDirectory(prefix="chiron-monitor-study-") as tmp:
        work = Path(tmp)
        archive = subprocess.check_output(
            ["git", "archive", BASE, "src", "configs", "run_chiron.py"], cwd=ROOT
        )
        baseline = work / "baseline"
        with tarfile.open(fileobj=io.BytesIO(archive)) as source_tree:
            source_tree.extractall(baseline, filter="data")
        store = OpportunityStore(work / "study")
        source = Source(
            "study", "연구 표본", "external", "https://example.org/notices", "board-rule"
        )
        store.apply(
            [
                Scan(
                    source,
                    Health.PARTIAL,
                    f"2026-12-01T05:00:{i:02d}+00:00",
                    failure_code=code,
                    mode="fixture",
                )
                for i, code in enumerate(PANEL)
            ]
        )
        historic = ROOT / "verification/prebuilder-oss/collection/onboarding.json"
        archived = json.loads(historic.read_bytes())["reviewed_board_direct_https"]
        diagnostics = dict(archived["diagnostics"], mode="live_snapshot")
        archived_source = Source(
            archived["source_id"],
            "서울대 지구환경과학부",
            "university",
            archived["listing_url"],
            "board-rule",
            "snu",
            True,
        )
        store.apply(
            [
                Scan(
                    archived_source,
                    Health(archived["status"]),
                    archived["observed_at"],
                    stages=diagnostics,
                    failure_code=diagnostics["failure_code"],
                    mode="live_snapshot",
                )
            ]
        )
        before = []
        began = perf_counter()
        for code in PANEL:
            rows = cli(baseline, work / "rc1", "skill-discover", code, "--evaluate")["evaluation"][
                "results"
            ]
            before.extend(row for row in rows if row["name"] in PACKAGE_TREES)
        baseline_seconds = perf_counter() - began
        began = perf_counter()
        after = cli(ROOT, store.db.path.parent, "skill-monitor", "--mode", "fixture")
        first_seconds = perf_counter() - began
        began = perf_counter()
        repeat = cli(ROOT, store.db.path.parent, "skill-monitor", "--mode", "fixture")
        repeat_seconds = perf_counter() - began
        archive_result = cli(ROOT, store.db.path.parent, "skill-monitor", "--mode", "live_snapshot")
        assets = {}
        for name in PACKAGE_TREES:
            info = cli(ROOT, store.db.path.parent, "skill-inspect", name)
            (receipt,) = info["recent_monitor_runs"]
            if not all(row == receipt["result"] for row in before if row["name"] == name):
                raise AssertionError("Per-case comparison diverged from rc1")
            if info["state"] != "REVIEWED" or info["recent_reviews"]:
                raise AssertionError("Unattended evaluation changed a review")
            assets[name] = receipt
        assert (
            len(before) == 5
            and after["evaluations_started"] == 2
            and repeat["evaluations_started"] == 0
        )
        assert (
            archive_result["evaluations_started"] == 0
            and archive_result["signals"][0]["code"] == "ROBOTS_UNVERIFIED"
        )
        assert all(
            r["result"]["status"] in ("IMPROVED_ON_SAMPLE", "NO_MEASURED_GAIN")
            for r in assets.values()
        )
        hashes = {
            p: sha((ROOT / p).read_bytes())
            for p in (
                "src/chiron/skill_monitor.py",
                "src/chiron/skill_evaluation.py",
                "src/chiron/migrations/public_009.sql",
                "configs/skill_registry.json",
            )
        }
        product = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
        if any(
            sha(subprocess.check_output(["git", "show", f"{product}:{p}"], cwd=ROOT)) != h
            for p, h in hashes.items()
        ):
            raise ValueError("Commit the product sources before issuing a comparison receipt")
        return {
            "product_commit": product,
            "baseline_commit": BASE,
            "measured_at": datetime.now(UTC).isoformat(),
            "python": platform.python_version(),
            "os": platform.system(),
            "arch": platform.machine(),
            "scope": "Six authored diagnostic records, fixed PDF/XML panels, one archived direct HTTPS diagnostic replay.",
            "development_codes": list(PANEL),
            "source_files_sha256": hashes,
            "rc1_manual_runs": [
                {"name": r["name"], "benchmark": r["benchmark"], "status": r["status"]}
                for r in before
            ],
            "rc1_manual_seconds": round(baseline_seconds, 3),
            "monitor_seconds": round(first_seconds, 3),
            "cached_seconds": round(repeat_seconds, 3),
            "first": after,
            "repeat": repeat,
            "archived_diagnostic": {
                "path": historic.relative_to(ROOT).as_posix(),
                "sha256": sha(historic.read_bytes()),
                "original_scan_id": archived["run_id"],
                "replay": archive_result,
            },
            "recorded_comparisons": assets,
        }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = compare()
    with args.output.open("x", encoding="utf-8") as out:
        json.dump(result, out, ensure_ascii=False, indent=2)
        out.write("\n")

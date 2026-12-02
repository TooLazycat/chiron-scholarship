"""Check pinned wheels against a local checkout of the public PyPA advisory database.

Developer tool only. Requires packaging and PyYAML. Uses no network.
"""

import argparse
import json
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def evaluate(entry, name, installed):
    from packaging.version import Version

    outcomes = []
    for affected in entry["affected"]:
        package = affected["package"]
        if package["ecosystem"] != "PyPI" or re.sub("[-_.]+", "-", package["name"]).lower() != name:
            continue
        versions = affected.get("versions", [])
        if any(Version(v) == installed for v in versions):
            return "AFFECTED"
        assessed = False
        for interval in affected.get("ranges", []):
            if interval["type"] != "ECOSYSTEM":
                continue
            lower = None
            open_interval = False
            for event in interval["events"]:
                ((kind, value),) = event.items()
                if kind == "introduced":
                    if open_interval:
                        raise ValueError("Overlapping ranges in advisory")
                    lower = Version(value) if value != "0" else None
                    open_interval = True
                elif kind in {"fixed", "last_affected", "limit"} and open_interval:
                    upper = Version(value)
                    if (lower is None or installed >= lower) and (
                        installed < upper or (kind == "last_affected" and installed == upper)
                    ):
                        return "AFFECTED"
                    open_interval = False
                else:
                    raise ValueError("Unrecognized advisory interval")
            if open_interval and (lower is None or installed >= lower):
                return "AFFECTED"
            assessed = True
        outcomes.append("OUTSIDE_RANGES" if assessed else "UNRESOLVED")
    if not outcomes or "UNRESOLVED" in outcomes:
        return "UNRESOLVED"
    return "OUTSIDE_RANGES"


def inventory():
    pins = set()
    for index in sorted((ROOT / "configs/wheelhouses").glob("*.json")):
        for row in json.loads(index.read_bytes())["wheels"]:
            pins.add((re.sub("[-_.]+", "-", row["name"]).lower(), row["version"]))
    return sorted(pins)


def check(directory, revision, extra_pins=()):
    import yaml
    from packaging.version import Version

    if not re.fullmatch(r"[0-9a-f]{40}", revision):
        raise ValueError("Use a full advisory database revision")
    reviewed = []
    for name, version in sorted(set(inventory()).union(extra_pins)):
        folder = directory / "vulns" / name
        files = sorted(folder.glob("*.yaml"))
        results = {}
        for path in files:
            record = yaml.safe_load(path.read_text(encoding="utf-8"))
            status = (
                "WITHDRAWN" if record.get("withdrawn") else evaluate(record, name, Version(version))
            )
            results[record["id"]] = status
        reviewed.append(
            {
                "name": name,
                "version": version,
                "directory_present": folder.is_dir(),
                "records": results,
            }
        )
    counts = {}
    for item in reviewed:
        for status in item["records"].values():
            counts[status] = counts.get(status, 0) + 1
    return {
        "database": "https://github.com/pypa/advisory-database",
        "revision": revision,
        "method": "PyPI version membership and PEP 440 ecosystem ranges for release wheel pins",
        "wheel_inventory": "configs/release-sbom.cdx.json",
        "packages": reviewed,
        "packages_reviewed": len(reviewed),
        "advisory_records": sum(counts.values()),
        "range_results": counts,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument(
        "--include-probes", action="store_true", help="Include the pinned M16 probes"
    )
    options = parser.parse_args()
    revision = subprocess.check_output(
        ["git", "rev-parse", "HEAD"], cwd=options.database, text=True
    ).strip()
    if subprocess.check_output(["git", "status", "--porcelain"], cwd=options.database):
        parser.error("Expected a clean advisory database checkout")
    extra = []
    if options.include_probes:
        import sys

        sys.path.insert(0, str(ROOT / "src"))
        from chiron.skill_evaluation import PINS

        extra = [(name, pin[1]) for name, pin in PINS.items()]
    report = check(options.database, revision, extra)
    report["includes_pinned_probe_inventory"] = options.include_probes
    options.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    raise SystemExit(int(any(k in report["range_results"] for k in ("AFFECTED", "UNRESOLVED"))))

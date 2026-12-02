"""Verify named local distributions against the pinned, read-only upstream catalog."""

import argparse
import hashlib
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent
HASH = re.compile("[a-f0-9]{64}")
OBJECT = re.compile("[a-f0-9]{40}")


def checksum(path):
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def verify(catalog_path, archive_directory):
    data = json.loads(catalog_path.read_text(encoding="utf-8"))
    if data["schema"] != "chiron.oss-catalog/v1":
        raise ValueError("Unknown catalog")
    records = data["candidates"]
    if len({r["id"] for r in records}) != len(records):
        raise ValueError("Duplicate catalog ID")
    artifacts = {}
    for candidate in records:
        if not OBJECT.fullmatch(candidate["commit"]):
            raise ValueError(f"Invalid source revision for {candidate['id']}")
        for artifact in candidate["release_artifacts"]:
            artifacts[artifact["filename"]] = (candidate["id"], artifact)
    for artifact in data["supplementary_artifacts"]:
        artifacts[artifact["filename"]] = (artifact["name"], artifact)

    checked = []
    for filename, (package, record) in sorted(artifacts.items()):
        if (
            not filename
            or Path(filename).name != filename
            or not HASH.fullmatch(record["sha256"])
            or record["size"] <= 0
        ):
            raise ValueError("Invalid artifact metadata")
        if archive_directory is None:
            continue
        file = archive_directory / filename
        if not file.is_file() or file.is_symlink():
            continue
        size = file.stat().st_size
        actual = checksum(file)
        checked.append(
            {
                "package": package,
                "filename": filename,
                "observed_bytes": size,
                "observed_sha256": actual,
                "matches": size == record["size"] and actual == record["sha256"],
            }
        )
    candidate_ids = {r["id"] for r in records}
    matched = {r["package"] for r in checked if r["matches"]}
    return {
        "catalog_sha256": checksum(catalog_path),
        "source_commits": len(records),
        "expected_distribution_files": len(artifacts),
        "verified_named_candidates": sorted(candidate_ids & matched),
        "unverified_named_candidates": sorted(candidate_ids - matched),
        "unobserved_distribution_files": len(artifacts) - len(checked),
        "checked_files": checked,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archives", type=Path)
    parser.add_argument("--require-all-candidates", action="store_true")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.archives and not args.archives.is_dir():
        parser.error("Archive directory does not exist")
    if args.require_all_candidates and args.archives is None:
        parser.error("--require-all-candidates needs --archives")
    result = verify(ROOT / "candidates.json", args.archives)
    report = json.dumps(result, indent=2) + "\n"
    if args.output is None:
        print(report, end="")
    else:
        args.output.write_text(report, encoding="utf-8")
    matches = all(row["matches"] for row in result["checked_files"])
    complete = not args.require_all_candidates or not result["unverified_named_candidates"]
    return 0 if matches and complete else 1


if __name__ == "__main__":
    raise SystemExit(main())

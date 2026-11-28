"""Fingerprint all exposed public fields and version histories from a virgin sample DB."""

import argparse
import hashlib
import json
import sqlite3
import subprocess
import sys
import tempfile
from collections import Counter
from contextlib import closing
from pathlib import Path


def encoded(value):
    return (
        json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n"
    ).encode()


def sha(value):
    return hashlib.sha256(encoded(value)).hexdigest()


def observe(tree, data):
    sys.path[:0] = [str(tree / "src"), str(tree)]
    from chiron.sample import initialize
    from chiron.service import Chiron

    first = initialize(data)
    store = Chiron(data).public
    by_id = {}
    offset = 0
    pages = []
    while True:
        cards = store.search(limit=100, offset=offset)["items"]
        if not cards:
            break
        pages.append(len(cards))
        for card in cards:
            key = card["id"]
            if key in by_id:
                raise ValueError("Repeated public search result")
            detail = store.get(key, history=True)
            plain = store.get(key)
            if plain != {k: v for k, v in detail.items() if k != "versions"}:
                raise ValueError("Public detail and history disagree")
            by_id[key] = detail
        offset += len(cards)
    database = data / "public.sqlite3"
    with closing(sqlite3.connect(database.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        raw = db.execute("SELECT id,canonical_url FROM opportunities ORDER BY id").fetchall()
        versions = db.execute("SELECT count(*) FROM observation_versions").fetchone()[0]
        if raw != sorted((i, d["canonical_url"]) for i, d in by_id.items()):
            raise ValueError("Public reads and SQL identities differ")
        if sum(len(d["versions"]) for d in by_id.values()) != versions:
            raise ValueError("Public reads and SQL history counts differ")
        integrity = db.execute("PRAGMA integrity_check").fetchone()[0]
        foreign_key_issues = len(db.execute("PRAGMA foreign_key_check").fetchall())
        counts = {
            table: db.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
            for table in (
                "opportunities",
                "observations",
                "observation_versions",
                "sources",
                "scans",
            )
        }
    prior = hashlib.sha256(database.read_bytes()).digest()
    again = initialize(data)
    return {
        "records": by_id,
        "counts": counts,
        "search_page_sizes": pages,
        "integrity": integrity,
        "foreign_key_issues": foreign_key_issues,
        "preserved_on_reinitialization": bool(
            first["created"]
            and not again["created"]
            and prior == hashlib.sha256(database.read_bytes()).digest()
        ),
        "private_db_created": (data / "private.sqlite3").exists(),
    }


def collect(tree):
    with tempfile.TemporaryDirectory(prefix="chiron-public-contract-") as directory:
        child = subprocess.run(
            [
                sys.executable,
                "-I",
                "-B",
                str(Path(__file__).resolve()),
                "--tree",
                str(tree.resolve()),
                "--worker-dir",
                directory,
            ],
            capture_output=True,
            check=True,
            timeout=75,
        )
        return json.loads(child.stdout)


def summarize(observation):
    rows = observation["records"]
    sorted_rows = sorted(rows.items())
    fields = {i: d["evidence"] for i, d in sorted_rows}
    history = {i: d["versions"] for i, d in sorted_rows}
    field_status = {}
    for name in ("deadline_at", "eligibility"):
        values = [entry[name] for entry in fields.values()]
        field_status[name] = {
            "supplied": sum(v.get("value") is not None for v in values),
            "status": dict(sorted(Counter(v["status"] for v in values).items())),
        }
    return {
        **{k: v for k, v in observation.items() if k != "records"},
        "identity_sha256": hashlib.sha256(
            "".join(f"{i}\t{d['canonical_url']}\n" for i, d in sorted_rows).encode()
        ).hexdigest(),
        "public_details_and_history_sha256": sha(rows),
        "field_evidence_sha256": sha(fields),
        "public_version_histories_sha256": sha(history),
        "nonnull_official_urls": sum(bool(d["official_url"]) for _, d in sorted_rows),
        "supplied_field_claims": sum(
            v.get("value") is not None for d in fields.values() for v in d.values()
        ),
        "field_status": field_status,
    }


def field_changes(previous, current, path, changed, added):
    if isinstance(previous, dict) and isinstance(current, dict):
        for key in sorted(previous.keys() - current.keys()):
            changed.add(".".join((*path, key)))
        for key in sorted(current.keys() - previous.keys()):
            added.add(".".join((*path, key)))
        for key in sorted(previous.keys() & current.keys()):
            field_changes(previous[key], current[key], (*path, key), changed, added)
    elif isinstance(previous, list) and isinstance(current, list) and len(previous) == len(current):
        for left, right in zip(previous, current, strict=True):
            field_changes(left, right, (*path, "[]"), changed, added)
    elif type(previous) is not type(current) or previous != current:
        changed.add(".".join(path))


def compare(reference, candidate):
    prior = reference["records"]
    current = candidate["records"]
    regressions = {
        "missing_ids": sorted(prior.keys() - current.keys()),
        "new_ids_in_fixed_sample": sorted(current.keys() - prior.keys()),
        "modified_old_field_paths": {},
        "modified_canonical_or_official_urls": [],
        "modified_preexisting_nonempty_evidence": [],
        "lost_historical_versions": [],
    }
    added_fields = Counter()
    changed_records = 0
    for notice_id in sorted(prior.keys() & current.keys()):
        old, new = prior[notice_id], current[notice_id]
        changed, added = set(), set()
        field_changes(old, new, (), changed, added)
        if old != new:
            changed_records += 1
        if changed:
            regressions["modified_old_field_paths"][notice_id] = sorted(changed)
        added_fields.update(added)
        if any(old[k] != new.get(k) for k in ("canonical_url", "official_url")):
            regressions["modified_canonical_or_official_urls"].append(notice_id)
        for key, claim in old["evidence"].items():
            if claim.get("value") is not None and any(
                path == "evidence"
                or path == "evidence." + key
                or path.startswith("evidence." + key + ".")
                for path in changed
            ):
                regressions["modified_preexisting_nonempty_evidence"].append([notice_id, key])
        for index, version in enumerate(old["versions"]):
            if version not in new.get("versions", []):
                regressions["lost_historical_versions"].append([notice_id, index])
    return {
        "regressions": regressions,
        "whole_records_differ": changed_records,
        "additive_key_counts": dict(sorted(added_fields.items())),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tree", type=Path, required=True)
    parser.add_argument(
        "--compare-tree",
        type=Path,
        help="Defaults to a second independent initialized DB on the same tree",
    )
    parser.add_argument("--worker-dir", type=Path, help=argparse.SUPPRESS)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.worker_dir:
        print(json.dumps(observe(args.tree, args.worker_dir), ensure_ascii=False))
        return
    before, after = collect(args.tree), collect(args.compare_tree or args.tree)
    out = {
        "method": "Read all public store details, field evidence objects and ordered version rows. Sorted compact UTF-8 JSON with LF is used for content fingerprints.",
        "reference": summarize(before),
        "candidate": summarize(after),
        "difference": compare(before, after),
    }
    result = json.dumps(out, ensure_ascii=False, indent=2) + "\n"
    if args.output:
        args.output.write_text(result, encoding="utf-8")
    else:
        print(result, end="")
    if any(out["difference"]["regressions"].values()):
        raise SystemExit(1)


if __name__ == "__main__":
    main()

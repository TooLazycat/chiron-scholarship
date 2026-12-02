"""Reproduce A–F on the two development panels. Run with --baseline PATH --output FILE."""

import argparse
import hashlib
import importlib.util
import json
import platform
import re
import sqlite3
import subprocess
import sys
import tempfile
import time
from argparse import Namespace
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
PANEL = ROOT / "verification/v030rc6/experiment"
BASELINE = "951d887"
ARM = {
    "A": "v0.3.2 deterministic rules",
    "B": "v0.3.2 recorded proposal reviewer",
    "C": "B plus independently verified notice-wide replacement",
    "D": "C plus document structure, exclusion and closure verification",
    "E": "D plus discrete integer constraint equivalence",
    "F": "E plus potential match triage, same definitive decisions",
}


def read(path):
    return json.loads(path.read_bytes())


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def peak_rss():
    try:
        import resource
    except ImportError:
        return None
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * (
        1 if sys.platform == "darwin" else 1024
    )


def transfer(arm, adaptive):
    from chiron.hybrid_extraction import PROPOSAL, extraction_task, review_proposal
    from chiron.matching import eligibility
    from chiron.opportunities import OpportunityStore

    panel = read(HERE / "transfer.json")
    subjects = panel["profiles"]
    notices = []
    for case in panel["cases"]:
        title = "[합성] 전이평가 " + case["id"]
        html = "html" in case
        body = (
            f"<article><h1>{title}</h1>{case['html']}</article>"
            if html
            else title + "\n" + case["text"]
        )
        notices.append(
            {
                "id": case["id"],
                "official_url": "https://example.edu/transfer/" + case["id"],
                "body": body,
                "title": title,
                "content_type": "text/html" if html else "text/plain",
            }
        )
    rows, counts = {}, Counter()
    with tempfile.TemporaryDirectory() as tmp:
        db = OpportunityStore(Path(tmp))
        keys = adaptive.load_notices({"cases": notices}, db)
        for case in panel["cases"]:
            name = case["id"]
            row = db.get(keys[name])
            if arm != "A" and name in {"update", "partial_update"}:
                task = extraction_task(row)
                proposal = {
                    "schema": PROPOSAL,
                    **{k: task[k] for k in ("task_sha256", "notice_id", "official_url")},
                    "claims": [
                        {
                            k: segment[k]
                            for k in ("segment_id", "role", "program", "locator", "quote")
                        }
                        | {"rule": {"kind": "enrollment", "value": "leave"}}
                        for segment in task["segments"]
                    ],
                }
                if (
                    task["supplement_requested"]
                    and review_proposal(row, proposal)["status"] == "CORROBORATED"
                ):
                    db.apply_eligibility_proposal(keys[name], proposal)
                    row = db.get(keys[name])
            rows[name] = {}
            for (person, facts), expected in zip(subjects.items(), case["expected"], strict=True):
                verdict = eligibility(row, facts)["decision"]
                rows[name][person] = verdict
                counts["decisions"] += 1
                counts["right"] += verdict == expected
                counts["eligible"] += expected == "ELIGIBLE"
                counts["eligible_right"] += expected == verdict == "ELIGIBLE"
                counts["ineligible"] += expected == "INELIGIBLE"
                for label in ("ELIGIBLE", "INELIGIBLE"):
                    counts["wrong_" + label] += expected != label and verdict == label
        # Product triage probe, scored separately from the frozen transfer panel.
        probe = {
            "id": "potential",
            "title": "[합성] 열린 지원 요건",
            "official_url": "https://example.edu/transfer/potential",
            "body": "[합성] 열린 지원 요건\n지원 자격: 재학생",
        }
        pk = adaptive.load_notices({"cases": [probe]}, db)["potential"]
        triage = []
        for profile in ({"enrollment": "enrolled"}, {}):
            verdict = eligibility(db.get(pk), profile)
            triage.append(
                {
                    "decision": verdict["decision"],
                    "candidate_status": verdict.get("candidate_status", verdict["decision"])
                    if arm == "F"
                    else verdict["decision"],
                }
            )
        return {"counts": counts, "decisions": rows, "separate_open_scope_probe": triage}


def integer_oracle(equivalent):
    """Compare proof acceptance with SQLite truth values at every supported credit count plus NULL."""
    base = {"kind": "credits", "period": "previous_term"}
    matched, total = 0, 0
    con = sqlite3.connect(":memory:")
    try:
        con.execute("CREATE TABLE domain(x INTEGER)")
        con.executemany("INSERT INTO domain VALUES (?)", [(None,), *((n,) for n in range(501))])
        for boundary in range(1, 500, 7):
            for left, symbol, right, inclusive, shift in (
                ("gt", ">", "gte", ">=", 1),
                ("lt", "<", "lte", "<=", -1),
            ):
                for offset in (0, shift):
                    # Operator spellings come only from the two internal constant tuples above.
                    query = (
                        f"SELECT COUNT(*) FROM domain WHERE (x {symbol} ?) IS NOT (x {inclusive} ?)"
                    )
                    same = con.execute(query, (boundary, boundary + offset)).fetchone()[0] == 0
                    observed = equivalent(
                        base | {"op": left, "value": boundary},
                        base | {"op": right, "value": boundary + offset},
                    )
                    total += 1
                    matched += observed is same
    finally:
        con.close()
    return {
        "correct": matched,
        "pairs": total,
        "credit_values_per_pair": 502,
        "sqlite_version": sqlite3.sqlite_version,
    }


def worker(arm, baseline):
    engine = baseline if arm in "AB" else ROOT
    sys.path[:0] = [str(engine / "src"), str(ROOT / "benchmarks/scholarship")]
    import adaptive_study
    import rc6_study

    from chiron import reviewed_nodes
    from chiron.collectors import extraction
    from chiron.core import json_text

    if arm == "C":
        spec = importlib.util.spec_from_file_location(
            "chiron._baseline_composition", baseline / "src/chiron/compositional_requirements.py"
        )
        old = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = old
        spec.loader.exec_module(old)
        extraction.compose_requirements = old.compose_requirements
        extraction.NO_EXTRA_EXCEPTIONS = re.compile(r"(?!)")
    if arm in "CD":
        reviewed_nodes._constraint_atom = json_text
    start = time.perf_counter()
    captured = rc6_study.capture(
        Namespace(
            engine=engine,
            input=PANEL / "development.inputs.json",
            proposals=PANEL / "proposals.json" if arm != "A" else None,
            packet=None,
        )
    )
    channel = "rules" if arm == "A" else "hybrid"
    states = {k: v[channel] for k, v in captured["rows"].items()}
    gold = read(PANEL / "development.gold.json")
    metrics = rc6_study.score(
        read(PANEL / "development.inputs.json"), gold, read(PANEL / "structure.gold.json"), states
    )
    credit = {"kind": "credits", "period": "previous_term", "op": "gte", "value": 15}
    probes = [
        (credit, credit | {"op": "gt", "value": 14}, True),
        (credit, credit | {"op": "gt", "value": 15}, False),
        (credit, credit | {"period": "cumulative", "op": "gt", "value": 14}, False),
        (credit | {"op": "eq"}, credit | {"op": "between", "value": [15, 15]}, True),
        (
            {"kind": "age", "op": "lt", "value": 24, "as_of": "2026-11-01"},
            {"kind": "age", "op": "lte", "value": 23, "as_of": "2026-11-01"},
            True,
        ),
        (
            {"kind": "gpa", "op": "gt", "value": 3, "period": "previous_term", "scale": 4.5},
            {"kind": "gpa", "op": "gte", "value": 4, "period": "previous_term", "scale": 4.5},
            False,
        ),
    ]
    checked = [reviewed_nodes.equivalent_meaning(a, b) is expected for a, b, expected in probes]
    additional = transfer(arm, adaptive_study)
    misses = [
        {"case": case["id"], "profile": k, "gold": v, "actual": states[case["id"]]["decisions"][k]}
        for case in gold["cases"]
        for k, v in case["decisions"].items()
        if states[case["id"]]["decisions"][k] != v
    ]
    return {
        "method": ARM[arm],
        "development": metrics,
        "development_errors": misses,
        "transfer": additional,
        "constraint_probes": checked,
        "sqlite_integer_oracle": integer_oracle(reviewed_nodes.equivalent_meaning),
        "captured_task_hashes_enforced": True,
        "model_calls": 0,
        "elapsed_seconds": round(time.perf_counter() - start, 4),
        "peak_rss_bytes": peak_rss(),
    }


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--baseline", type=Path, required=True)
    cli.add_argument("--output", type=Path)
    cli.add_argument("--arm", choices=tuple(ARM))
    args = cli.parse_args()
    base = args.baseline.resolve()
    rev = subprocess.check_output(["git", "-C", str(base), "rev-parse", "HEAD"], text=True).strip()
    if not rev.startswith(BASELINE) or subprocess.check_output(
        ["git", "-C", str(base), "status", "--porcelain", "--", "src/chiron"]
    ):
        cli.error("supply a clean v0.3.2 checkpoint 951d887")
    if args.arm:
        print(json.dumps(worker(args.arm, base), ensure_ascii=False))
        return
    if not args.output:
        cli.error("--output is required")
    hashes = {
        p.name: sha(p)
        for p in (
            PANEL / "development.inputs.json",
            PANEL / "development.gold.json",
            PANEL / "structure.gold.json",
            PANEL / "proposals.json",
            PANEL / "neutral.response.json",
            HERE / "transfer.json",
            ROOT / "benchmarks/scholarship/rc6_study.py",
            ROOT / "benchmarks/scholarship/rc4_measures.py",
            Path(__file__),
        )
    }
    results = {
        arm: json.loads(
            subprocess.check_output(
                [sys.executable, "-I", __file__, "--baseline", str(base), "--arm", arm]
            )
        )
        for arm in ARM
    }
    files = [
        "collectors/extraction.py",
        "compositional_requirements.py",
        "completeness.py",
        "hybrid_extraction.py",
        "matching.py",
        "opportunities.py",
        "proposal_scope.py",
        "reviewed_nodes.py",
    ]
    report = {
        "baseline_commit": rev,
        "candidate_parent_at_measurement": subprocess.check_output(
            ["git", "-C", str(ROOT), "rev-parse", "HEAD"], text=True
        ).strip(),
        "candidate_source_files_sha256": {k: sha(ROOT / "src/chiron" / k) for k in files},
        "files_sha256": hashes,
        "environment": {
            "python": platform.python_version(),
            "system": platform.platform(),
            "machine": platform.machine(),
        },
        "development_execution": "Archived exact task hash bound proposals. No live model calls.",
        "transfer_execution": "New developer-authored synthetic data frozen before implementation; two scripted correction proposals. No model output.",
        "measurement": "One sequential isolated process per arm; whole benchmark peak RSS and wall time include fixture creation, scoring and database IO.",
        "arms": results,
    }
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")


if __name__ == "__main__":
    main()

"""Run one local arm in a fresh process using only the adjacent synthetic inputs."""

import argparse
import hashlib
import json
import platform
import re
import sqlite3
import statistics
import sys
import time
from datetime import UTC
from difflib import SequenceMatcher
from pathlib import Path


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def peak_bytes():
    if sys.platform == "win32":
        return None
    import resource

    value = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return value if sys.platform == "darwin" else value * 1024


def timed(fn):
    samples = []
    for _ in range(15):
        start = time.perf_counter_ns()
        result = fn()
        samples.append((time.perf_counter_ns() - start) / 1000)
    return result, round(statistics.median(samples), 2)


def retrieval(data, mode):
    from chiron.applications import draft
    from chiron.core import Question

    exps = [e | {"tags": [], "version": 1, "status": "user_confirmed"} for e in data["experiences"]]
    opportunity = {"id": "dev", "title": "합성 모집"}
    index = sqlite3.connect(":memory:")
    if mode == "fts5":
        start = time.perf_counter_ns()
        index.execute(
            "CREATE VIRTUAL TABLE materials USING fts5(id UNINDEXED, body, tokenize='trigram')"
        )
        for exp in exps:
            body = " ".join(
                [
                    *(
                        v
                        for k, v in exp.items()
                        if k not in {"id", "status"} and isinstance(v, str)
                    ),
                    *exp.get("competencies", []),
                ]
            )
            index.execute("INSERT INTO materials VALUES (?,?)", (exp["id"], body))
        index_us = round((time.perf_counter_ns() - start) / 1000, 2)

    def run(prompt):
        if mode != "fts5":
            answer = draft(opportunity, Question("q", prompt, basis="user"), exps)
        else:
            words = re.findall(r"\w{3,}", prompt)
            grams = sorted({word[i : i + 3] for word in words for i in range(len(word) - 2)})
            expr = " OR ".join(f'"{g}"' for g in grams)
            top = (
                index.execute(
                    "SELECT id FROM materials WHERE materials MATCH ? ORDER BY rank,id LIMIT 1",
                    (expr,),
                ).fetchone()
                if expr
                else None
            )
            if top is None:
                return None, None
            answer = draft(opportunity, Question("q", prompt, basis="user"), exps, list(top))
        claim = next(iter(answer["claims"]), {})
        return claim.get("experience_id"), claim.get("field")

    panels = {}
    for group, items in data["panels"].items():
        cases = []
        for prompt, expected, field in items:
            (found, first), latency = timed(lambda prompt=prompt: run(prompt))
            cases.append(
                {
                    "prompt": prompt,
                    "expected": expected,
                    "hit": found,
                    "expected_first_field": field,
                    "first_field": first,
                    "warm_median_us": latency,
                }
            )
        panels[group] = {
            "positive": sum(c["expected"] is not None for c in cases),
            "top1_hits": sum(
                c["expected"] is not None and c["expected"] == c["hit"] for c in cases
            ),
            "field_and_experience_hits": sum(
                c["expected"] is not None
                and (c["expected"], c["expected_first_field"]) == (c["hit"], c["first_field"])
                for c in cases
            ),
            "unrelated": sum(c["expected"] is None for c in cases),
            "false_retrievals": sum(c["expected"] is None and c["hit"] is not None for c in cases),
            "cases": cases,
        }
    index.close()
    return {"panels": panels, "index_build_us": index_us if mode == "fts5" else None}


def claims(data, mode):
    from chiron.applications import revised_draft
    from chiron.core import Question

    exps = [e | {"tags": [], "version": 1, "status": "user_confirmed"} for e in data["experiences"]]
    opportunity = {
        "id": "dev",
        "title": "합성 모집",
        "canonical_url": "https://example.org/notice",
        "questions": [],
        "evidence": {},
    }
    question = Question("q", "합성 문항", basis="user")
    cases = []
    for sentence, key, field, supported in data["claim_cases"]:
        exp = next((e for e in exps if e["id"] == key), {})

        def check(sentence=sentence):
            if mode == "difflib":
                strengths = [
                    (SequenceMatcher(None, sentence, exp[f], autojunk=False).ratio(), exp["id"], f)
                    for exp in exps
                    for f in ("action", "individual_result", "team_result")
                    if f in exp
                ]
                best = max(strengths)
                return best[0] >= 0.90, None
            result = revised_draft(opportunity, question, exps, sentence)
            return bool(result["claims"]), result["claim_reviews"][0].get(
                "conflicting_quantity_fact_ids"
            )

        (accepted, conflicts), latency = timed(check)
        cases.append(
            {
                "sentence": sentence,
                "supported": supported,
                "accepted": accepted,
                "quantity_source_flag": bool(conflicts and exp and f"{key}@1:{field}" in conflicts),
                "warm_median_us": latency,
            }
        )
    return {
        "supported": sum(c["supported"] for c in cases),
        "accepted_supported": sum(c["supported"] and c["accepted"] for c in cases),
        "unsupported_as_written": sum(not c["supported"] for c in cases),
        "accepted_unsupported": sum(not c["supported"] and c["accepted"] for c in cases),
        "quantity_source_flags": sum(c["quantity_source_flag"] for c in cases),
        "cases": cases,
    }


def timestamps(data, mode):
    from chiron.scheduler import _instant

    parse = _instant
    backend = {}
    if mode == "dateutil":
        import dateutil
        from dateutil.parser import isoparse

        def parse(value):
            stamp = isoparse(value)
            if stamp.tzinfo is None:
                raise ValueError("Offset required")
            return stamp.astimezone(UTC)

        path = Path(sys.modules["dateutil.parser.isoparser"].__file__)
        blob = f"blob {path.stat().st_size}\0".encode() + path.read_bytes()
        if (
            dateutil.__version__ != "4.0.0"
            or hashlib.sha1(blob).hexdigest() != "3f3d597b8bd9287d3aab6e8e526ea732717e338e"
        ):
            raise ValueError("This experiment requires the reviewed dateutil 4.0.0 parser")
        backend = {"version": dateutil.__version__, "isoparser_sha256": sha(path)}

    def evaluate():
        rows = []
        for value in data["timestamps"]:
            try:
                result = parse(value).isoformat()
            except ValueError:
                result = None
            rows.append([value, result])
        return rows

    rows, latency = timed(evaluate)
    return {"rows": rows, "warm_median_us_per_panel": latency, **backend}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("src", type=Path)
    parser.add_argument("mode", choices=("chiron", "fts5", "difflib", "dateutil"))
    opts = parser.parse_args()
    sys.path.insert(0, str(opts.src.resolve(strict=True)))
    path = Path(__file__).with_name("cases.json")
    data = json.loads(path.read_text(encoding="utf-8"))
    report = {
        "mode": opts.mode,
        "python": platform.python_version(),
        "platform": platform.platform(),
        "architecture": platform.machine(),
        "input_sha256": sha(path),
        "source_sha256": {
            name: sha(opts.src / "chiron" / (name + ".py"))
            for name in ("applications", "scheduler")
        },
    }
    if opts.mode in {"chiron", "fts5"}:
        report["retrieval"] = retrieval(data, opts.mode)
    if opts.mode == "fts5":
        with sqlite3.connect(":memory:") as db:
            report["sqlite_source_id"] = db.execute("SELECT sqlite_source_id()").fetchone()[0]
    if opts.mode in {"chiron", "difflib"}:
        report["claims"] = claims(data, opts.mode)
    if opts.mode == "difflib":
        report["difflib_sha256"] = sha(Path(sys.modules["difflib"].__file__))
    if opts.mode in {"chiron", "dateutil"}:
        report["timestamps"] = timestamps(data, opts.mode)
    report["peak_process_rss_bytes"] = peak_bytes()
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

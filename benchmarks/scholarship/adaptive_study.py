"""Replay frozen synthetic notices through the public store, review boundary and eligibility API."""

import argparse
import base64
import hashlib
import json
import platform
import sqlite3
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path
from time import perf_counter
from urllib.parse import urlsplit

if __package__:
    from . import evaluate, neutral_packet, rc4_measures
else:
    import evaluate
    import neutral_packet
    import rc4_measures

OBSERVED = "2026-12-01T12:00:00+00:00"


def source_digest(engine):
    tree = hashlib.sha256()
    for path in sorted((engine / "src/chiron").rglob("*.py")):
        tree.update(str(path.relative_to(engine)).replace("\\", "/").encode() + b"\0")
        tree.update(hashlib.sha256(path.read_bytes()).digest())
    return tree.hexdigest()


def load_notices(data, store):
    from chiron.collectors.attachments import parse_attachment
    from chiron.collectors.extraction import extract_attachment, extract_detail
    from chiron.core import Health, Record, Scan, Source, digest

    keys = {}
    for case in data["cases"]:
        url, title = case["official_url"], case["title"]
        source = Source(
            f"eval:{digest(url)[:12]}",
            "합성 개발 표본",
            "external",
            f"https://{urlsplit(url).hostname}/",
            "scholarship-evaluation",
            official=True,
        )
        record = Record(case["id"], url, title, ("scholarship",), url)
        result = extract_detail(
            record, case["body"], source=source, content_type=case.get("content_type", "text/plain")
        )
        if not result.identity_confirmed:
            raise ValueError("Frozen synthetic notice failed identity validation")
        record = result.record
        for item in case.get("attachments", []):
            doc = parse_attachment(
                base64.b64decode(item["bytes_b64"], validate=True), filename=item["filename"]
            )
            record = extract_attachment(record, doc, url=item["url"], source=source).record
        store.apply(
            [
                Scan(
                    source,
                    Health.WORKING,
                    OBSERVED,
                    (record,),
                    listing_parsed=True,
                    details_checked=1,
                    mode="fixture",
                )
            ]
        )
        keys[case["id"]] = record.key
    return keys


def product_state(row, profiles):
    from chiron.hybrid_extraction import extraction_task
    from chiron.matching import eligibility

    task = extraction_task(row)
    decisions = {}
    questions = {}
    reasons = {}
    complete = task.get("completeness", {}).get("complete", row["requirements_complete"])
    for name, profile in profiles.items():
        answer = eligibility(row, profile)
        if answer.get("completeness", {}).get("complete", complete) != complete:
            raise ValueError(
                "Public extraction and personal decision disagree on source completeness"
            )
        decisions[name] = answer["decision"]
        clarification = answer.get("clarification")
        questions[name] = (
            None
            if clarification is None
            else [question["field"] for question in clarification["user_questions"]]
        )
        reasons[name] = answer.get("uncertainty_reasons")
    return (
        {
            "decisions": decisions,
            "user_question_fields": questions,
            "uncertainty_reasons": reasons,
            "requirements_complete": complete,
            "completeness_state": task.get("completeness", {}).get("state"),
            "supplement_requested": task["supplement_requested"],
            "supplement_reasons": task["reasons"],
            "supplement_blockers": task["blockers"],
        },
        task,
    )


def capture(args):
    engine = args.engine_root.resolve()
    sys.path.insert(0, str(engine / "src"))
    from chiron.core import ChironError
    from chiron.hybrid_extraction import review_proposal
    from chiron.opportunities import OpportunityStore

    data, fingerprint = evaluate.read_snapshot(args.input)
    evaluate.metrics.validate_input(data)
    docs = neutral_packet.prepare(args.input)["notices"]
    proposals = evaluate.read(args.proposals) if args.proposals else {}
    packet, results = {}, {}
    rule_seconds = review_seconds = 0.0
    start = perf_counter()
    with tempfile.TemporaryDirectory(prefix="chiron-adaptive-synthetic-") as temp:
        store = OpportunityStore(Path(temp))
        write_start = perf_counter()
        keys = load_notices(data, store)
        extraction_seconds = perf_counter() - write_start
        for doc in docs:
            key = doc["id"]
            rule_start = perf_counter()
            row = store.get(keys[key])
            before, task = product_state(row, data["synthetic_profiles"])
            rule_seconds += perf_counter() - rule_start
            review_status = None
            after = before
            applied = False
            if task["supplement_requested"]:
                segments = [
                    {
                        k: segment[k]
                        for k in ("segment_id", "role", "program", "quote", "locator", "url")
                    }
                    for segment in task["segments"]
                ]
                packet[key] = doc | {
                    "notice_id": task["notice_id"],
                    "task_sha256": task["task_sha256"],
                    "segments": segments,
                    "request_reasons": task["reasons"],
                }
                if args.proposals:
                    review_start = perf_counter()
                    if key not in proposals:
                        raise ValueError("Missing requested proposal in recorded batch")
                    proposal = proposals[key]
                    if proposal.get("task_sha256") != task["task_sha256"]:
                        raise ValueError("Recorded proposal belongs to different source evidence")
                    try:
                        review = review_proposal(row, proposal)
                        review_status = review["status"]
                    except ChironError as exc:
                        # A rejected host proposal cannot mutate the stored source or profile.
                        review_status = exc.code
                    if review_status == "CORROBORATED":
                        receipt = store.apply_eligibility_proposal(keys[key], proposal)
                        applied = receipt["status"] in {"stored", "already_stored"}
                        if not applied:
                            raise ValueError("Verified proposal failed to reach public storage")
                    after, _ = product_state(store.get(keys[key]), data["synthetic_profiles"])
                    review_seconds += perf_counter() - review_start
            results[key] = {
                "rules": before,
                "post_review": after,
                "review": review_status,
                "stored": applied,
            }
    elapsed = perf_counter() - start
    if args.proposals and proposals.keys() != packet.keys():
        raise ValueError("Recorded proposal batch must cover exactly the product's requests")
    if args.packet:
        save(args.packet, packet)
    return {
        "input_sha256": fingerprint,
        "engine_source_sha256": source_digest(engine),
        "engine_checkout": subprocess.check_output(
            ["git", "-C", str(engine), "rev-parse", "HEAD"], text=True
        ).strip(),
        "engine_uncommitted": bool(
            subprocess.check_output(
                ["git", "-C", str(engine), "status", "--porcelain", "--", "src/chiron"], text=True
            ).strip()
        ),
        "runtime": {
            "os": platform.system(),
            "os_version": platform.mac_ver()[0] or platform.release(),
            "architecture": platform.machine(),
            "python": platform.python_version(),
            "sqlite": sqlite3.sqlite_version,
        },
        "clock": OBSERVED,
        "elapsed_seconds": round(elapsed, 6),
        "local_wall_seconds": {
            "extract_and_store": round(extraction_seconds, 6),
            "rules_and_profiles": round(rule_seconds, 6),
            "review_and_reassess": round(review_seconds, 6),
        },
        "rules_and_post_review": results,
        "proposals_sha256": evaluate.sha(args.proposals) if args.proposals else None,
    }


def grade(data, gold, quality, records, key):
    hits = Counter()
    for case in gold["cases"]:
        notice = case["id"]
        observation = records[notice][key]
        requested = records[notice]["rules"]["supplement_requested"]
        if quality:
            label = quality["cases"][notice]
            hits["complete_count"] += 1
            hits["complete_right"] += (
                label["source_condition_list_complete"] == observation["requirements_complete"]
            )
            tier = label["supplement_reference"]
            hits[tier + "_count"] += 1
            hits[tier + "_requested"] += requested
            for name, reference in label["any_profile_question_appropriate"].items():
                asked = observation["user_question_fields"][name]
                if asked is None:
                    continue
                hits["question_evaluated"] += 1
                hits["should_ask"] += reference
                hits["correct_ask"] += bool(asked) and reference
                hits["unnecessary_questions"] += bool(asked) and not reference
                hits["question_presence_match"] += bool(asked) == reference
        hits["requested"] += requested
    prediction = {
        "records": {notice: {"decisions": rec[key]["decisions"]} for notice, rec in records.items()}
    }
    scores = rc4_measures.score(prediction, data, gold)
    out = {
        k: scores[k]
        for k in (
            "decision_accuracy",
            "eligible_notice_profile_recall",
            "incorrect_eligible_rate",
            "unknown_rate",
            "confusion",
        )
    }
    rate = rc4_measures.rate
    out["request_rate"] = rate(hits["requested"], len(gold["cases"]))
    if quality:
        out["source_completeness_accuracy"] = rate(hits["complete_right"], hits["complete_count"])
        out["user_question_presence_accuracy"] = rate(
            hits["question_presence_match"], hits["question_evaluated"]
        )
        out["necessary_questions_asked"] = rate(hits["correct_ask"], hits["should_ask"])
        out["unnecessary_questions"] = rate(
            hits["unnecessary_questions"], hits["question_evaluated"] - hits["should_ask"]
        )
        out["requests_by_reference"] = {
            tier: rate(hits[tier + "_requested"], hits[tier + "_count"])
            for tier in ("may_help", "unnecessary", "external_only")
        }
    return out


def compare(args):
    data, digest = evaluate.read_snapshot(args.input)
    gold, gold_digest = evaluate.load_gold(args.gold)
    if gold["partition"] != "synthetic":
        raise ValueError("This study accepts only authored synthetic development labels")
    evaluate.verified_inputs(data, digest, {"input_sha256": digest, "records": {}}, gold, None)
    quality = evaluate.read(args.quality) if args.quality else None
    if args.freeze:
        frozen = evaluate.read(args.freeze)["files"]
        for path in [args.input, args.gold, args.quality]:
            if path is None or frozen.get(path.name) != evaluate.sha(path):
                raise ValueError("Development panel differs from the predeclared freeze")
    baseline, candidate = (evaluate.read(p) for p in (args.baseline, args.candidate))
    if baseline["input_sha256"] != digest or candidate["input_sha256"] != digest:
        raise ValueError("Input digest mismatch across product runs")
    arms = {}
    source = candidate["rules_and_post_review"]
    for arm, records, key in (
        ("rc4_rules", baseline["rules_and_post_review"], "rules"),
        ("rc5_rules", source, "rules"),
        ("rc5_hybrid", source, "post_review"),
    ):
        if (
            arm == "rc5_hybrid"
            and not candidate["proposals_sha256"]
            and any(r["rules"]["supplement_requested"] for r in source.values())
        ):
            arms[arm] = None
        else:
            arms[arm] = grade(data, gold, quality, records, key)
    if args.model:
        model = evaluate.read(args.model)
        evaluate.validate_recording(data, digest, model)
        if model["provenance"] not in {"host_model", "provider_api"}:
            raise ValueError("The LLM-only comparison requires an actual model recording")
        allowed = {
            "ELIGIBLE",
            "INELIGIBLE",
            "NEEDS_VERIFICATION",
            "CONFLICTING_EVIDENCE",
            "NOT_APPLICABLE",
        }
        for rec in model["records"].values():
            if (
                rec["decisions"].keys() != data["synthetic_profiles"].keys()
                or not set(rec["decisions"].values()) <= allowed
            ):
                raise ValueError("Every profile must have exactly one recognized recorded decision")
        scores = rc4_measures.score({"records": model["records"]}, data, gold)
        arms["llm_only"] = {
            k: scores[k]
            for k in (
                "decision_accuracy",
                "eligible_notice_profile_recall",
                "incorrect_eligible_rate",
                "unknown_rate",
                "confusion",
            )
        }
    changed, better, worse = [], [], []
    for case in gold["cases"]:
        record = source[case["id"]]
        for name, truth in case["decisions"].items():
            old, new = (record[k]["decisions"][name] for k in ("rules", "post_review"))
            if old != new:
                cell = [case["id"], name, old, new]
                changed.append(cell)
                if new == truth:
                    better.append(cell)
                if old == truth:
                    worse.append(cell)
    return {
        "input_sha256": digest,
        "synthetic_gold_sha256": gold_digest,
        "arms": arms,
        "changed_after_review": changed,
        "improved_after_review": better,
        "worsened_after_review": worse,
        "model_proposals_reviewed": sum(r["review"] is not None for r in source.values()),
        "proposals_actually_replayed": any(r["review"] is not None for r in source.values()),
    }


def save(path, data):
    with path.open("x", encoding="utf-8") as stream:
        json.dump(data, stream, indent=2, ensure_ascii=False)
        stream.write("\n")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="command", required=True)
    c = sub.add_parser("capture")
    c.add_argument("--engine-root", type=Path, required=True)
    c.add_argument("--proposals", type=Path)
    c.add_argument("--packet", type=Path)
    g = sub.add_parser("compare")
    for name in ("gold", "baseline", "candidate"):
        g.add_argument("--" + name, type=Path, required=True)
    g.add_argument("--model", type=Path)
    g.add_argument("--quality", type=Path)
    g.add_argument("--freeze", type=Path)
    for cmd in (c, g):
        cmd.add_argument("--input", type=Path, required=True)
        cmd.add_argument("--output", type=Path, required=True)
    args = p.parse_args()
    save(args.output, capture(args) if args.command == "capture" else compare(args))

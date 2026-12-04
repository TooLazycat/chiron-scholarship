"""Read the decisive field and exact source quote using the same public product entry points."""

import hashlib
import json
import sys
from pathlib import Path
from urllib.parse import urlsplit


def inspect(engine, inputs, predictions, recordings):
    sys.path.insert(0, str(engine / "src"))
    from chiron.collectors.extraction import extract_detail
    from chiron.core import Record, Source, digest
    from chiron.hybrid_extraction import review_proposal
    from chiron.matching import eligibility

    out = {}
    for c in inputs["cases"]:
        key, url, title = c["id"], c["official_url"], c["title"]
        if c.get("attachments"):
            raise ValueError("Expected the preregistered body-only development capture")
        src = Source(
            f"eval:{digest(url)[:12]}",
            "공식 평가 출처",
            "external",
            f"https://{urlsplit(url).hostname}/",
            "scholarship-evaluation",
            official=True,
        )
        record = Record(key, url, title, ("scholarship",), url)
        native = extract_detail(
            record, c["body"], source=src, content_type=c["content_type"]
        ).record
        store = native.storage()
        op = {
            "id": record.key,
            "official_url": url,
            "title": title,
            "evidence": store["evidence"],
            "requirements": store["requirements"],
            "requirements_complete": native.requirements_complete,
        }
        decisions = {}
        for profile, facts in inputs["synthetic_profiles"].items():
            ans = eligibility(op, facts)
            if ans["decision"] != predictions["records"][key]["decisions"][profile]:
                raise ValueError("Diagnostic path produced a different decision")
            if ans["decision"] not in {"ELIGIBLE", "INELIGIBLE"}:
                continue
            name = ans["rule_source_field"]
            field = op["evidence"].get(name, {})
            quote = field.get("quote") or ""
            decisions[profile] = {
                "decision": ans["decision"],
                "rule_source_field": name,
                "failed_checks": [x for x in ans["checks"] if x.get("status") == "unmet"],
                "quote": quote,
                "locator": field.get("locator"),
                "official_url_and_body_hash_match": field.get("url") == url
                and field.get("content_sha256") == hashlib.sha256(c["body"].encode()).hexdigest(),
                "literal_quote_present": bool(quote) and quote in c["body"],
                "requirements_complete": ans["requirements_complete"],
            }
        task = predictions["records"][key]["extraction_task"]
        replay = {}
        if key in recordings:
            proposal = recordings[key]["proposal"]
            replay["matches_original_task"] = task["task_sha256"] == proposal["task_sha256"]
            if not task["supplement_requested"] or task["next_action"] != "ANALYZE_BOUND_EXCERPTS":
                replay["outcome"] = "not_requested"
            elif not replay["matches_original_task"]:
                replay["outcome"] = "different_task"
            else:
                review = review_proposal(op, proposal)
                replay.update(outcome="replayed", status=review["status"], claims=review["claims"])
        out[key] = {"decisions": decisions, "D2_replay": replay or None}
    return out


if __name__ == "__main__":
    product, input_path, predictions_path, recording_path = map(Path, sys.argv[1:])
    print(
        json.dumps(
            inspect(
                product,
                json.loads(input_path.read_bytes()),
                json.loads(predictions_path.read_bytes()),
                json.loads(recording_path.read_bytes()),
            ),
            ensure_ascii=False,
        )
    )

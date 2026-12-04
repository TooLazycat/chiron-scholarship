"""Recreate selected synthetic writing requests, or verify recorded edits on a fresh packet."""

import argparse
import json
import tempfile
from pathlib import Path

from chiron.adaptive_writing import review_writing, writing_request
from chiron.application_copilot import ApplicationCopilot
from chiron.application_documents import KINDS
from chiron.application_render import readback
from chiron.applications import _measure
from chiron.core import digest, json_text
from chiron.service import Chiron

HERE = Path(__file__).resolve().parent
FIXTURE = json.loads((HERE.parent / "tasks.json").read_bytes())
SKILLS = ["im-poet", "k-humanizer", "humanize-korean"]


def notice(task):
    return "\n".join(
        [
            f"기업명: {task['company']}",
            f"모집 직무: {task['role']}",
            f"주요 업무: {task['duties']}",
            "필수 자격: 재학생",
            f"공식 지원 경로: https://example.org/{task['key']}",
        ]
        + [f"Q{index}: {q}" for index, q in enumerate(task["questions"], 1)]
    )


def projections(request):
    return {k: request[k] for k in ("instruction", "role", "tasks")}


def evaluate(app, task, recorded, rating_pairs=None):
    key = task["key"]
    app.start(key, notice(task), synthetic=True)
    app.analyze(key)
    app.select(key)
    old = app.generate(key)["packet"]
    req = writing_request(app, key, kinds=list(KINDS), available_skills=SKILLS, confirmed=True)
    if not recorded:
        return req
    fixed = json.loads((HERE / "request.json").read_bytes())[key]
    assert projections(req) == projections(fixed), (
        "Source, routing, original text or limits changed"
    )
    raw = recorded[key]
    assert raw["scope"] == fixed["proposal_template"]["scope"]
    assert raw["base_sha256"] == fixed["proposal_template"]["base_sha256"]
    assert raw["schema"] == fixed["proposal_template"]["schema"]
    # A fresh installation always binds edits to its own live packet, after checking visible inputs.
    pending = req["proposal_template"] | {"edits": raw["edits"]}
    report = review_writing(app, key, pending)
    valid = [e for e in report["edits"] if e["disposition"] == "verified"]
    accepted = req["proposal_template"] | {
        "edits": [{"id": e["id"], "text": e["proposed"]} for e in valid]
    }
    outcome = review_writing(app, key, accepted, apply_verified=True, confirmed=True)
    packet = app.status(key)["packet"]
    verify = app.verify(key)
    if rating_pairs is not None:
        for kind in KINDS:
            versions = []
            for current in (old, packet):
                item = next(
                    f for f in current["files"] if (f["kind"], f["format"]) == (kind, "docx")
                )
                versions.append(readback(Path(item["path"])))
            rating_pairs.append(
                {
                    "id": key + "-" + kind,
                    "company": task["company"],
                    "role": task["role"],
                    "duties": task["duties"],
                    "kind": kind,
                    "questions": task["questions"],
                    "versions": versions,
                }
            )
    rows = []
    for doc in packet["files"]:
        path = Path(doc["path"])
        body = "".join(readback(path).split())
        expected = [e["proposed"] for e in valid if e["id"].split("/")[0] == doc["kind"]]
        rows.append(
            {
                "kind": doc["kind"],
                "format": doc["format"],
                "company_role": all(
                    "".join(x.split()) in body for x in (task["company"], task["role"])
                ),
                "revised_phrases_all_present": all("".join(x.split()) in body for x in expected),
                "revised_phrase_count": len(expected),
                "file_hash_matches_manifest": digest(path.read_bytes()) == doc["sha256"],
            }
        )
    responses = {}
    for q in app.status(key)["job"]["questions"]:
        qid = q["id"]
        responses[qid] = {
            "before": old["answers"][qid],
            "after": packet["answers"][qid],
            "limits": q["limits"],
            "minimums": q["minimums"],
            "observed": {
                u: _measure(packet["answers"][qid], u) for u in (*q["limits"], *q["minimums"])
            },
        }
    return {
        "role": req["role"],
        "source_presentation_sha256": digest(json_text(projections(req))),
        "wording_report": report["edits"],
        "verified_subset_applied": outcome["applied"],
        "verification_state": verify["state"],
        "issues": verify["issues"],
        "question_answers": responses,
        "files": rows,
        "original_files_preserved": sum(
            digest(Path(f["path"]).read_bytes()) == f["sha256"] for f in old["files"]
        ),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["request", "replay"])
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--blind-input", type=Path)
    args = parser.parse_args()
    rating_pairs = [] if args.blind_input else None
    raw = None if args.mode == "request" else json.loads((HERE / "response.json").read_bytes())
    with tempfile.TemporaryDirectory() as temp:
        chiron = Chiron(Path(temp) / "data")
        owner = chiron.memory.create_account()["token"]
        chiron.memory.put_profile(owner, FIXTURE["eligibility_profile"])
        app = ApplicationCopilot(chiron, owner)
        app.portfolio.import_file(owner, HERE / "portfolio.md", kind="portfolio")
        for fact in app.portfolio.inventory(owner)["facts"]:
            app.portfolio.review_fact(
                owner, fact["id"], status="user_confirmed", expected_version=fact["version"]
            )
        outcomes = {t["key"]: evaluate(app, t, raw, rating_pairs) for t in FIXTURE["tasks"]}
        if raw:
            for result in outcomes.values():
                assert result["verification_state"] == "DOCUMENTS_VERIFIED" and not result["issues"]
                assert result["original_files_preserved"] == 8
                assert all(
                    f["file_hash_matches_manifest"]
                    and f["company_role"]
                    and f["revised_phrases_all_present"]
                    for f in result["files"]
                )
    if args.blind_input:
        if args.mode != "replay":
            raise ValueError("Form paired documents with replay")
        order = sorted(rating_pairs, key=lambda pair: digest("order:" + pair["id"]))
        for index, pair in enumerate(order):
            versions = pair.pop("versions")
            pair["X"], pair["Y"] = versions if index % 2 else versions[::-1]
        with args.blind_input.open("x", encoding="utf-8") as out:
            json.dump(order, out, ensure_ascii=False, indent=2)
            out.write("\n")
    with args.output.open("x", encoding="utf-8") as out:
        json.dump(outcomes, out, ensure_ascii=False, indent=2)
        out.write("\n")


if __name__ == "__main__":
    main()

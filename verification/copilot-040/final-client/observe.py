"""Summarize a private synthetic trial without publishing contents, credentials or local paths."""

import argparse
import hashlib
import json
import sqlite3
import unicodedata
from html.parser import HTMLParser
from pathlib import Path

HERE = Path(__file__).resolve().parent
PROTOCOL = json.loads((HERE / "protocol.json").read_text(encoding="utf-8"))


def sha(data):
    return hashlib.sha256(data).hexdigest()


def signature(payload):
    return sha(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode())


def compact(text):
    return "".join(unicodedata.normalize("NFC", text).split())


class Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.targets = set()

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            self.targets.add(dict(attrs).get("href"))


def document(path):
    if path.suffix == ".docx":
        from docx import Document
        from docx.oxml.ns import qn

        doc = Document(path)
        return "\n".join(p.text for p in doc.element.body.iter(qn("w:p")))
    from pypdf import PdfReader

    return "\n".join(p.extract_text() or "" for p in PdfReader(path).pages)


def packet(state, result):
    with sqlite3.connect(
        (state / "data" / "private.sqlite3").as_uri() + "?mode=ro", uri=True
    ) as db:
        row = db.execute(
            "SELECT fields FROM copilot_applications WHERE id=?", (result["id"],)
        ).fetchone()
    fields = json.loads(row[0])
    job = fields["job"]
    review = Path(result["review_file"])
    links = Links()
    links.feed(review.read_text(encoding="utf-8"))
    artifacts = []
    for item in result["documents"]:
        p = Path(item["path"])
        txt = compact(document(p))
        artifacts.append(
            {
                "kind": item["kind"],
                "format": item["format"],
                "size": p.stat().st_size,
                "sha256": sha(p.read_bytes()),
                "matches_manifest": item["sha256"] == sha(p.read_bytes()),
                "linked_in_review": p.as_uri() in links.targets,
                "official_company_in_body": compact(PROTOCOL["expected_official_company"]) in txt,
                "official_role_in_body": compact(PROTOCOL["expected_official_role"]) in txt,
                "regression_action_in_body": compact("Python으로 결제 API의 회귀 테스트를 작성하고")
                in txt,
                "reproduction_action_in_body": compact("테스트 환경에서 재현하였습니다") in txt,
                "12_cases_in_body": compact("오류 사례 12건") in txt,
                "3_scripts_in_body": compact("테스트 자동화 스크립트 3개") in txt,
                "unrelated_book_club": compact("독서 모임") in txt,
            }
        )
    return {
        "state": result["state"],
        "eligibility": result["eligibility"],
        "issues": result["issues"],
        "form_preparation": result["form_preparation"],
        "transitions": [s["state"] for s in result["steps"]],
        "employer": job["company"],
        "role": job["role"],
        "captured": fields["notice_capture"],
        "job_section_counts": {
            key: len(job[key])
            for key in ("duties", "required", "preferred", "process", "questions")
        },
        "review_sha256": sha(review.read_bytes()),
        "artifacts": artifacts,
    }


def summarize(state):
    result = {"setup": json.loads((state / "start.json").read_text()), "calls": []}
    for line in (state / "transport.jsonl").read_text().splitlines():
        event = json.loads(line)
        route, args, reply = event["tool"], event["arguments"], event["result"]
        row = {
            "operation": event["action"],
            "tool": route,
            "seconds": round(event["seconds"], 4),
            "arguments_sha256": signature(args),
            "reply_sha256": signature(reply),
        }
        if event["action"] == "list":
            row["listed_tools"] = len(reply)
        else:
            row["argument_keys"] = sorted(args)
            row["error"] = reply["isError"]
            if set(args) == {"source_url"} and args["source_url"] == PROTOCOL["official_url"]:
                row["only_supplied_official_url"] = True
            if reply["isError"]:
                row["error_codes"] = [
                    b["text"]
                    for b in reply["result"]
                    if b.get("type") == "text" and b.get("text", "").replace("_", "").isupper()
                ]
            elif route == "prepare_application_packet":
                result["packet"] = packet(state, reply["result"])
            elif route == "request_application_writing":
                response = reply["result"]
                row["routes"] = [
                    {
                        key: r[key]
                        for key in ("kind", "skill", "catalog_name", "intensity")
                        if key in r
                    }
                    for r in response.get("routes", [])
                    if isinstance(r, dict)
                ]
                row["available_skills"] = args.get("available_skills")
                row["tasks_returned"] = len(response.get("tasks", []))
            elif route == "review_application_writing":
                response = reply["result"]
                row["applied"] = response["applied"]
                row["edit_dispositions"] = [
                    {
                        "kind": edit["id"].split("/")[0],
                        "disposition": edit["disposition"],
                        "reason": edit["reason"],
                    }
                    for edit in response["edits"]
                ]
        result["calls"].append(row)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("state", type=Path)
    parser.add_argument("destination", type=Path)
    params = parser.parse_args()
    receipt = summarize(params.state.resolve())
    with params.destination.open("x", encoding="utf-8") as out:
        out.write(json.dumps(receipt, ensure_ascii=False, indent=2) + "\n")

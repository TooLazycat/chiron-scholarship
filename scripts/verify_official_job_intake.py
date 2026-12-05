"""Measure one public detail URL with a disposable, synthetic applicant and local files."""

import json
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic

from chiron.application_copilot import ApplicationCopilot
from chiron.application_documents import KINDS
from chiron.application_render import readback
from chiron.application_workflow import prepare_application
from chiron.core import ChironError, digest
from chiron.service import Chiron

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "verification" / "copilot-040" / "final-client"
URL = "https://careers.linecorp.com/ko/jobs/3165/"
SOURCE_ERRORS = {
    "BLOCKED",
    "BUDGET",
    "CONNECTION_ERROR",
    "DNS_ERROR",
    "HTTP_ERROR",
    "NOT_FOUND",
    "RATE_LIMITED",
    "ROBOTS_DISALLOWED",
    "ROBOTS_UNVERIFIED",
    "SERVER_ERROR",
    "TIMEOUT",
    "TLS_ERROR",
}


def cover_evidence(path, body, facts):
    manifest = json.loads((path.parent / "manifest.json").read_text(encoding="utf-8"))
    paragraphs = {}
    for claim in manifest["claims"]:
        if claim["kind"] != "cover_letter" or claim["field"] not in {"action", "individual_result"}:
            continue
        for origin in claim["sources"]:
            fact = facts.get(origin["id"])
            if (
                fact
                and fact["field"] == claim["field"]
                and origin.get("locator")
                and all(origin[key] == fact[key] for key in origin)
                and "".join(fact["value"].split()) in body
            ):
                paragraphs.setdefault((claim["paragraph"], claim["experience_id"]), set()).add(
                    fact["field"]
                )
    return sum(fields == {"action", "individual_result"} for fields in paragraphs.values())


def run(directory):
    protocol = json.loads((FIXTURES / "protocol.json").read_text(encoding="utf-8"))
    service = Chiron(directory / "data")
    owner = service.memory.create_account(only_if_empty=True)["token"]
    app = ApplicationCopilot(service, owner)
    app.portfolio.import_file(owner, FIXTURES / "portfolio.md", kind="portfolio")
    for fact in app.portfolio.inventory(owner)["facts"]:
        app.portfolio.review_fact(
            owner, fact["id"], status="user_confirmed", expected_version=fact["version"]
        )
    target_experiences = {"API 릴리스 점검", "장애 재현 자동화"}
    facts = {
        fact["id"]: fact
        for fact in app.portfolio.inventory(owner)["facts"]
        if fact["usable"] and fact["subject"] in target_experiences
    }
    try:
        result = prepare_application(app, source_url=URL)
    except ChironError as exc:
        return {
            "status": "source_unavailable" if exc.code in SOURCE_ERRORS else "product_failed",
            "code": exc.code,
            "cause": getattr(exc.__cause__, "code", None),
        }

    record = app.status(result["id"])
    job = record["job"]
    receipt = record["notice_capture"]
    company = protocol["expected_official_company"]
    role = protocol["expected_official_role"]
    review = Path(result["review_file"]).read_text(encoding="utf-8")
    checks = []
    for artifact in result["documents"]:
        path = Path(artifact["path"])
        raw = path.read_bytes()
        body = "".join(readback(path, data=raw).split())
        checks.append(
            {
                "kind": artifact["kind"],
                "format": artifact["format"],
                "sha256": digest(raw),
                "hash_ok": digest(raw) == artifact["sha256"],
                "identity_ok": all("".join(label.split()) in body for label in (company, role)),
                "confirmed_experience_read_back": any(
                    f["field"] == "action" and "".join(f["value"].split()) in body
                    for f in facts.values()
                ),
                **(
                    {"sourced_action_result_paragraphs": cover_evidence(path, body, facts)}
                    if artifact["kind"] == "cover_letter"
                    else {}
                ),
                "in_review": path.as_uri() in review,
            }
        )
    valid_documents = {(c["kind"], c["format"]) for c in checks} == {
        (k, fmt) for k in KINDS for fmt in ("pdf", "docx")
    } and all(
        c["hash_ok"] and c["identity_ok"] and c["in_review"] and c["confirmed_experience_read_back"]
        for c in checks
    )
    resumed = prepare_application(app, key=result["id"])
    measurements = {
        "same_as_frozen_input": receipt["decoded_html_sha256"] == protocol["snapshot_sha256"],
        "decoded_html_sha256": receipt["decoded_html_sha256"],
        "text_sha256": receipt["text_sha256"],
        "resolved_url": receipt["resolved_url"],
        "review_flags": receipt["review"],
        "expected_company_found": job["company"] == company,
        "expected_role_found": job["role"] == role,
        "job_field_counts": {
            k: len(job[k])
            for k in (
                "duties",
                "required",
                "preferred",
                "process",
                "questions",
                "attachments",
                "unclassified",
            )
        },
        "eligibility": result["eligibility"],
        "workflow_state": result["state"],
        "issues": result["issues"],
        "files": checks,
        "local_review": result["form_preparation"] == "LOCAL_REVIEW" and "<form" not in review,
        "resumed_identically": result == resumed,
    }
    passed = (
        valid_documents
        and all(
            c["sourced_action_result_paragraphs"] >= 1
            for c in checks
            if c["kind"] == "cover_letter"
        )
        and len(checks) == 8
        and measurements["expected_company_found"]
        and measurements["expected_role_found"]
        and job["required"]
        and job["preferred"]
        and job["duties"]
        and measurements["local_review"]
        and measurements["resumed_identically"]
        and result["state"] == "VERIFICATION_REQUIRED"
        and result["eligibility"] == "NEEDS_VERIFICATION"
    )
    return {"status": "passed" if passed else "product_failed", **measurements}


def main():
    started = monotonic()
    receipt = {
        "observed_at": datetime.now(UTC).isoformat(),
        "transport": "live_public_https",
        "source_url": URL,
        "portfolio": "synthetic",
    }
    with TemporaryDirectory() as tmp:
        receipt.update(run(Path(tmp)))
    receipt["elapsed_seconds"] = round(monotonic() - started, 3)
    print(json.dumps(receipt, ensure_ascii=False, indent=2))
    return int(receipt["status"] == "product_failed")


if __name__ == "__main__":
    raise SystemExit(main())

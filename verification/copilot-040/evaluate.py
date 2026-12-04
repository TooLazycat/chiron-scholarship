"""Run two synthetic applications through the owner's normal Python entry points."""

import argparse
import hashlib
import json
import platform
import tempfile
from importlib.util import find_spec
from pathlib import Path
from time import perf_counter

from docx import Document
from docx.table import Table
from pypdf import PdfReader

from chiron.application_copilot import ApplicationCopilot
from chiron.application_form import discover_form
from chiron.core import ChironError
from chiron.service import Chiron

HERE = Path(__file__).resolve().parent
FIXTURE = json.loads((HERE / "tasks.json").read_bytes())
RUBRIC = json.loads((HERE / "rubric.json").read_bytes())
FORM = (HERE / "form.html").read_text(encoding="utf-8")
LABELS = {
    "role": "역할",
    "action": "행동",
    "individual_result": "개인 성과",
    "team_result": "팀 성과",
}


def notice(task):
    return "\n".join(
        [
            "기업명: " + task["company"],
            "모집 직무: " + task["role"],
            "주요 업무: " + task["duties"],
            "필수 자격: 재학생",
            "우대 조건: " + task["preference"],
            "채용 절차: 서류 검토 후 면접",
            "지원 마감: 2030-05-01 18:00 KST",
            "제출 서류: 이력서 PDF",
            "공식 지원 경로: https://example.org/" + task["key"],
            *(
                f"자기소개서 문항 {i}: {question}"
                for i, question in enumerate(task["questions"], 1)
            ),
        ]
    )


def mapping():
    return {
        "display": {"value": FIXTURE["applicant_display"]},
        "track": {"value": "regular"},
        "essay1": {"question": "q1"},
        "essay2": {"question": "q2"},
        "resume": {"document": "resume", "format": "pdf"},
    }


def setup(folder):
    service = Chiron(folder / "data")
    owner = service.memory.create_account(only_if_empty=True)["token"]
    service.memory.put_profile(owner, FIXTURE["eligibility_profile"])
    copilot = ApplicationCopilot(service, owner)
    source = folder / "합성 포트폴리오.md"
    source.write_text(
        "\n".join(
            "\n".join(
                [
                    "## " + exp["title"],
                    *(label + ": " + exp[field] for field, label in LABELS.items() if field in exp),
                ]
            )
            for exp in FIXTURE["portfolio"]
        ),
        encoding="utf-8",
    )
    copilot.portfolio.import_file(owner, source, kind="portfolio")
    for f in copilot.portfolio.inventory(owner)["facts"]:
        copilot.portfolio.review_fact(
            owner, f["id"], status="user_confirmed", expected_version=f["version"]
        )
    return service, owner, copilot


def word_text(container):
    for block in container.iter_inner_content():
        if isinstance(block, Table):
            for row in block.rows:
                for cell in row.cells:
                    yield from word_text(cell)
        else:
            yield block.text


def doc_text(file):
    if file["format"] == "docx":
        return "\n".join(word_text(Document(file["path"])))
    return "\n".join(p.extract_text() for p in PdfReader(file["path"]).pages)


def check_file(file, task, expected_actions):
    content = "".join(doc_text(file).split())
    return {
        "company_role_readable": all(
            "".join(s.split()) in content for s in (task["company"], task["role"])
        ),
        "contains_selected_evidence": any(
            "".join(action.split()) in content for action in expected_actions
        ),
        "sha256_matches": hashlib.sha256(Path(file["path"]).read_bytes()).hexdigest()
        == file["sha256"],
    }


def task_run(service, owner, task):
    key = task["key"]
    copilot = ApplicationCopilot(service, owner)
    started = perf_counter()
    copilot.start(key, notice(task), synthetic=True)
    analyzed = copilot.analyze(key)
    selected = copilot.select(key)
    packet = copilot.generate(key)["packet"]
    verified = copilot.verify(key)
    # Resume from a new service and owner session before touching the form.
    resumed = ApplicationCopilot(Chiron(service.data_dir), owner)
    state_ok = resumed.status(key)["version"] == verified["version"]
    schema = discover_form(FORM)["schema_sha256"]
    results = {}
    if verified["state"] == "DOCUMENTS_VERIFIED":
        attempts = {
            "missing_identity": (FORM, {k: v for k, v in mapping().items() if k != "display"}),
            "schema_change": (FORM.replace('name="track"', 'name="track_revision"'), mapping()),
            "attachment_type": (
                FORM,
                mapping() | {"resume": {"document": "resume", "format": "docx"}},
            ),
        }
        for label, (html, fields) in attempts.items():
            check = resumed.fill(key, html, fields, expected_schema=schema)
            results[label] = {"state": check["state"], "issues": check["form"]["issues"]}
        constrained = FORM.replace(
            'name="display" required', 'name="display" pattern="[A-Z]+" required'
        )
        constrained_run = resumed.fill(
            key, constrained, mapping(), expected_schema=discover_form(constrained)["schema_sha256"]
        )
        results["readback_invalid"] = {
            "state": constrained_run["state"],
            "issues": constrained_run["form"]["issues"],
        }
        filled = resumed.fill(key, FORM, mapping(), expected_schema=schema)
    else:
        filled = verified
    final = resumed.ready(key) if filled["state"] == "FORM_FILLED" else filled
    elapsed = perf_counter() - started
    try:
        resumed.confirm_submission(key, confirmed=False)
    except ChironError:
        blocked = True
    else:
        blocked = False
    inventory = copilot.portfolio.inventory(owner)
    by_id = {e["id"]: e for e in inventory["experiences"]}
    chosen = {
        a["question_id"]: by_id[a["experience_id"]]["title"] if a["experience_id"] else None
        for a in selected["assignments"]
    }
    wanted = RUBRIC["expected_experiences"][key]
    evidence = {exp["title"]: exp for exp in FIXTURE["portfolio"]}
    known_claims = {exp[field] for exp in evidence.values() for field in LABELS if field in exp}
    statements = [
        s.removeprefix("팀 성과: ").strip()
        for answer in packet["answers"].values()
        for s in answer.splitlines()
        if s.strip()
    ]
    file_checks = {}
    for file in packet["files"]:
        name = file["kind"] + "." + file["format"]
        file_checks[name] = check_file(file, task, [evidence[t]["action"] for t in wanted.values()])
    form = filled.get("form", {})
    return {
        "key": key,
        "eligibility": analyzed["eligibility"]["status"],
        "resume_revision_matched": state_ok,
        "state": final["state"],
        "verification_issues": verified["issues"],
        "browser_issues": form.get("issues"),
        "form_verified_fields": form.get("verified_fields", []),
        "manual_fields": form.get("manual_fields", []),
        "submit_event_count": form.get("submission_attempts")
        if form.get("verified_fields")
        else None,
        "explicit_confirmation_required": blocked,
        "experience_titles": chosen,
        "selection_correct": sum(chosen.get(q) == t for q, t in wanted.items()),
        "selection_total": len(wanted),
        "answers": packet["answers"],
        "exact_source_lines": sum(s in known_claims for s in statements),
        "answer_lines": len(statements),
        "files": file_checks,
        "negative_checks": results,
        "elapsed_machine_seconds_including_negative_replays": round(elapsed, 3),
    }


def check_documents(copilot, key, text):
    copilot.start(key, text, synthetic=True)
    copilot.analyze(key)
    copilot.select(key)
    copilot.generate(key)
    result = copilot.verify(key)
    return {"state": result["state"], "issues": result["issues"]}


def negative_cases(folder, owner, copilot):
    wave = FIXTURE["tasks"][0]
    base = notice(wave)
    cases = {
        "missing_experience": check_documents(
            copilot,
            "noexperience",
            base.replace(
                wave["questions"][0],
                "고고학 유물의 방사성 탄소 연대 측정 경험을 설명해 주세요. (500자 이내)",
            ),
        ),
        "character_and_byte_overflow": check_documents(
            copilot, "tiny", base.replace("500자", "3자").replace("1500바이트", "4바이트")
        ),
    }
    source = folder / "추가 실습.md"
    source.write_text(
        "## 교대 설비 점검\n행동: 가상대학원에서 교대 근무자의 설비 인계 점검표를 설계했습니다.\n",
        encoding="utf-8",
    )
    copilot.portfolio.import_file(owner, source, kind="activity")
    for fact in copilot.portfolio.inventory(owner)["facts"]:
        if fact["status"] == "proposed":
            copilot.portfolio.review_fact(
                owner, fact["id"], status="user_confirmed", expected_version=fact["version"]
            )
    blind_text = (
        base.replace(
            wave["questions"][0],
            "교대 설비 점검 현장에서 인계 점검표를 설계한 경험은 무엇인가요? (500자 이내)",
        )
        + "\n블라인드 규칙: 학교명 기재 금지"
    )
    cases["blind_school"] = check_documents(copilot, "blind", blind_text)
    disputed = folder / "교정 대기.md"
    disputed.write_text(
        "## 파형 판독 실습\n개인 성과: 과전류 기록 32건의 경계 시각을 확인했습니다.\n",
        encoding="utf-8",
    )
    copilot.portfolio.import_file(owner, disputed, kind="project_report")
    inventory = copilot.portfolio.inventory(owner)
    conflicts = [
        c
        for c in inventory["conflicts"]
        if c["subject"] == FIXTURE["portfolio"][0]["title"] and c["field"] == "individual_result"
    ]
    unusable = {fact["id"] for fact in inventory["facts"] if not fact["usable"]}
    cases["conflicting_numbers"] = {
        "conflicts": len(conflicts),
        "both_disputed_facts_withheld": bool(
            conflicts
            and len(conflicts[0]["fact_ids"]) == 2
            and set(conflicts[0]["fact_ids"]).issubset(unusable)
        ),
    }
    return cases


def quality(receipt):
    rows = receipt["tasks"]
    fields = set(RUBRIC["form_fields"])
    expected_files = {
        kind + "." + fmt for kind in RUBRIC["document_kinds"] for fmt in RUBRIC["formats"]
    }
    cases = receipt["negative_cases"]

    def codes(case):
        return {i["code"] if isinstance(i, dict) else i for i in cases[case]["issues"]}

    checks = {
        "expected_experience": all(r["selection_correct"] == r["selection_total"] for r in rows),
        "source_lines": all(0 < r["answer_lines"] == r["exact_source_lines"] for r in rows),
        "all_files_reopened": all(
            set(r["files"]) == expected_files and all(all(f.values()) for f in r["files"].values())
            for r in rows
        ),
        "form_ready": all(
            r["state"] == "READY_FOR_USER_SUBMISSION" and set(r["form_verified_fields"]) == fields
            for r in rows
        ),
        "manual_handoff": all(
            r["explicit_confirmation_required"]
            and set(RUBRIC["manual_fields"]) <= set(r["manual_fields"])
            and r["submit_event_count"] == 0
            for r in rows
        ),
        "resume": all(r["resume_revision_matched"] for r in rows),
        "withdrawal": receipt["after_fact_withdrawal"]["state"] == "VERIFICATION_REQUIRED"
        and "portfolio_changed" in receipt["after_fact_withdrawal"]["reasons"],
        "conflicting_numbers": cases["conflicting_numbers"]["both_disputed_facts_withheld"],
        "missing_experience": cases["missing_experience"]["state"] == "VERIFICATION_REQUIRED"
        and "missing_answer" in codes("missing_experience"),
        "blind_school": cases["blind_school"]["state"] == "VERIFICATION_REQUIRED"
        and "blind_violation" in codes("blind_school"),
        "limits": {
            i.get("unit")
            for i in cases["character_and_byte_overflow"]["issues"]
            if isinstance(i, dict) and i["code"] == "length_exceeded"
        }
        == {"characters", "utf8_bytes"},
    }
    expected = {
        "schema_change": "schema_changed",
        "attachment_type": "attachment_type:resume",
        "missing_identity": "missing_required:display",
        "readback_invalid": "readback_mismatch:display",
    }
    for name, issue in expected.items():
        checks[name] = all(
            r["negative_checks"].get(name, {}).get("state") == "VERIFICATION_REQUIRED"
            and issue in r["negative_checks"][name]["issues"]
            for r in rows
        )
    return checks


def run(folder):
    service, owner, copilot = setup(folder)
    jobs = [task_run(service, owner, task) for task in FIXTURE["tasks"]]
    # Keep destructive counterexamples in a second private store to isolate their effects.
    negative_dir = folder / "counterexamples"
    negative_dir.mkdir()
    _, negative_owner, negative_copilot = setup(negative_dir)
    cases = negative_cases(negative_dir, negative_owner, negative_copilot)
    fact = next(
        f
        for f in copilot.portfolio.inventory(owner)["facts"]
        if f["field"] == "action" and f["subject"] == FIXTURE["portfolio"][0]["title"]
    )
    copilot.portfolio.review_fact(
        owner, fact["id"], status="revoked", expected_version=fact["version"]
    )
    stale = copilot.status("wave")
    return {
        "negative_cases": cases,
        "schema": "chiron.synthetic-application-evaluation/1",
        "synthetic_only": True,
        "platform": platform.system(),
        "architecture": platform.machine(),
        "python": platform.python_version(),
        "input_sha256": {
            name: hashlib.sha256((HERE / name).read_bytes()).hexdigest()
            for name in ("tasks.json", "rubric.json", "form.html")
        },
        "product_modules_sha256": {
            name: hashlib.sha256(Path(find_spec("chiron." + name).origin).read_bytes()).hexdigest()
            for name in (
                "application_copilot",
                "application_form",
                "application_documents",
                "application_render",
                "career_matching",
                "job_application",
                "master_portfolio",
            )
        },
        "scorer_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "human_elapsed_seconds": None,
        "human_revision_amount": None,
        "tasks": jobs,
        "after_fact_withdrawal": {"state": stale["state"], "reasons": stale["stale_reasons"]},
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument(
        "--require-pass",
        action="store_true",
        help="Fail after writing the receipt when any synthetic task or negative case fails",
    )
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="chiron-copilot-evaluation-") as folder:
        receipt = run(Path(folder))
    receipt["checks"] = quality(receipt)
    with args.output.open("x", encoding="utf-8") as out:
        out.write(json.dumps(receipt, ensure_ascii=False, indent=2) + "\n")
    if args.require_pass and not all(receipt["checks"].values()):
        raise SystemExit(
            "Failed checks: " + ", ".join(k for k, v in receipt["checks"].items() if not v)
        )

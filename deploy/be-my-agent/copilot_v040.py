"""Stateless MCP preparation and writing review for the contest's synthetic applicant."""

from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from typing import Literal

from chiron.adaptive_writing import _review_changes, writing_plan
from chiron.application_copilot import ApplicationCopilot
from chiron.application_documents import KINDS, _compose
from chiron.application_polish import handoff
from chiron.application_workflow import prepare_application
from chiron.career_memory import CareerMemory
from chiron.core import digest, json_text

Scenario = Literal["quality_engineer", "customer_support"]

# Trusted source: the application section of the MIT-licensed im-poet SKILL.md
# read in verification/copilot-040/final-client/final-2d0d301.json.
# This adaptation provides only editing guidance, never executes skill files.
IM_POET_VERSION = "0.8.2.3"
IM_POET_COMMIT = "8a4059164c9750c55cdde4848d67f71640e7bec7"
IM_POET_SOURCE_SHA256 = "7f146a90eccfd1084e498a41c2b1b93e5691e5ef531cc3c7c793b95eee633fe6"
IM_POET_GUIDANCE = (
    "문항에 답하는 경험부터 읽으세요. 문항마다 지원자가 직접 맡은 일을 알 수 있게 쓰고 "
    "팀 결과와 개인의 판단을 구분하세요. 수치의 기간, 단위, 비교 기준을 보존하세요. "
    "지원동기는 확인한 행동과 직무를 연결하고 지원자의 동기나 기업 사정을 추측하지 마세요. "
    "이미 잘 읽히는 문장은 두고 걸리는 표현을 다듬으세요."
)
GUIDANCE_SHA256 = digest(IM_POET_GUIDANCE)
EDIT_LIMIT = 12
EDIT_TEXT_LIMIT = 500

_PORTFOLIO = """## 결제 API 릴리스 점검
역할: 서버 품질 확인 담당
기간: 2025년 7월부터 2025년 8월까지
행동: Python으로 결제 API의 회귀 테스트를 작성하였습니다.
개인 성과: 오류 사례 12건을 분류해 회귀 테스트에 추가하였습니다.
팀 성과: 팀은 릴리스 전 API 품질 점검 순서를 합의하였습니다.

## 장애 재현 자동화
역할: 테스트 도구 개발 담당
행동: 서버 로그에서 오류가 발생한 순서를 찾아 테스트 환경에서 재현하였습니다.
개인 성과: 장애 재현 스크립트 3개를 작성하였습니다.

## 지원 창구 분류
역할: 문의 운영 담당
기간: 2025년 9월부터 2025년 10월까지
행동: 고객 문의 원문을 주제별로 분류하고 상담 분류표를 작성하였습니다.
개인 성과: 문의 유형 9개에 접수 기준을 붙였습니다.

## 이용 안내문 접근성 점검
역할: 콘텐츠 편집 담당
행동: 이용자 인터뷰로 안내문의 어려운 표현을 찾아 쉬운 문장으로 교정하였습니다.
팀 성과: 팀은 안내문 시안 3편을 게시하였습니다.
"""
_NOTICES = {
    "quality_engineer": """기업명: 가상온결제연구소
모집 직무: 결제 API 품질 엔지니어
주요 업무: 결제 API 회귀 테스트와 서버 장애 재현
필수 자격: 재학생
우대 조건: Python 경험
채용 절차: 서류 검토 후 면접
지원 마감: 2030-05-01 18:00 KST
제출 서류: 이력서 PDF
자기소개서 문항 1: 결제 API 회귀 테스트를 작성한 경험을 설명해 주세요. (500자 이내)
자기소개서 문항 2: 서버 로그로 장애를 재현한 경험을 설명해 주세요. (UTF-8 1500바이트 이내)
""",
    "customer_support": """기업명: 가상물결서비스
모집 직무: 고객지원 운영 실습생
주요 업무: 고객 문의 분류와 이용 안내문 편집
필수 자격: 재학생
우대 조건: 이용자 인터뷰 경험
채용 절차: 서류 검토 후 면접
지원 마감: 2030-05-01 18:00 KST
제출 서류: 이력서 PDF
자기소개서 문항 1: 고객 문의 유형을 관리하고 상담 분류표를 만든 경험을 설명해 주세요. (500자 이내)
자기소개서 문항 2: 이용자 인터뷰와 안내문 교정에서 맡은 역할을 설명해 주세요. (UTF-8 1500바이트 이내)
""",
}


def _open(folder, scenario):
    # The Core sees no public store, supplied paths or real owner data.
    # No user/profile input enters this private temporary workspace.
    memory = CareerMemory(folder / "workspace")
    owner = memory.create_account(only_if_empty=True)["token"]
    memory.put_profile(owner, {"enrollment": "enrolled"})
    app = ApplicationCopilot(
        SimpleNamespace(data_dir=folder / "workspace", memory=memory, public=None), owner
    )
    path = folder / "synthetic-portfolio.md"
    path.write_text(_PORTFOLIO, encoding="utf-8")
    app.portfolio.import_file(owner, path, kind="portfolio", source_id="contest-synthetic")
    for fact in app.portfolio.inventory(owner)["facts"]:
        app.portfolio.review_fact(
            owner, fact["id"], status="user_confirmed", expected_version=fact["version"]
        )
    app.start(scenario, _NOTICES[scenario], synthetic=True)
    app.analyze(scenario)
    app.select(scenario)
    return app, app.portfolio.inventory(owner)


def _draft(app, scenario, inventory):
    state = app.status(scenario)
    documents, answers, _, _, _, issues = _compose(
        state["job"],
        inventory["experiences"],
        state["assignments"],
        state["role_matches"],
        [],
        False,
        inventory["facts"],
    )
    # Use the Core's scoped phrase and length verifier on the same rendered
    # content, including if optional PDF/DOCX rendering is unavailable.
    state["packet"] = {"files": [], "answers": answers}
    writing = handoff(state, inventory, kinds=list(KINDS))
    draft_sha256 = digest(
        json_text(
            [
                scenario,
                IM_POET_SOURCE_SHA256,
                GUIDANCE_SHA256,
                documents,
                writing["question_budgets"],
                [(row["id"], row["text"]) for row in writing["phrases"]],
            ]
        )
    )
    return state, documents, answers, issues, writing, draft_sha256


def _scenario(scenario):
    if not isinstance(scenario, str) or scenario not in _NOTICES:
        raise ValueError("Select a known synthetic scenario")


def _writing(writing, draft_sha256):
    plan = writing_plan(list(KINDS), ("im-poet",))
    return {
        "mode": "adapted_guidance",
        "native_skill_executed": False,
        "model_used_guidance": "unverified",
        "source_skill_version": IM_POET_VERSION,
        "source_skill_commit": IM_POET_COMMIT,
        "source_skill_sha256": IM_POET_SOURCE_SHA256,
        "guidance_sha256": GUIDANCE_SHA256,
        "guidance": IM_POET_GUIDANCE,
        "draft_sha256": draft_sha256,
        "routes": [
            {
                "kind": row["kind"],
                "skill": row["skill"] if row["intensity"] == "targeted" else None,
                "intensity": row["intensity"],
                "instruction": row["instruction"],
            }
            for row in plan["routes"]
        ],
        "editable_phrases": [
            {field: row[field] for field in ("id", "kind", "field", "text", "question_id")}
            for row in writing["phrases"]
        ],
    }


def _files(prepared, folder):
    records = []
    for file in prepared["documents"]:
        path = Path(file["path"])
        if not path.resolve().is_relative_to(folder.resolve()):
            raise ValueError("The document is outside its temporary workspace")
        data = path.read_bytes()
        if sha256(data).hexdigest() != file["sha256"]:
            raise ValueError("Generated document checksum changed")
        records.append({k: file[k] for k in ("kind", "format", "sha256", "size_bytes")})
    return records


def prepare_application_demo(scenario: Scenario) -> dict:
    """Prepare and independently verify four drafts from the fixed synthetic portfolio."""
    _scenario(scenario)
    with TemporaryDirectory(prefix="chiron-contest-application-") as temporary:
        folder = Path(temporary).resolve()
        app, inventory = _open(folder, scenario)
        state, drafts, answers, issues, writing, draft_sha256 = _draft(app, scenario, inventory)
        prepared = prepare_application(app, scenario)
        files = _files(prepared, folder)
        titles = {exp["id"]: exp["title"] for exp in inventory["experiences"]}
        job = state["job"]
        assignments = {a["question_id"]: a["experience_id"] for a in state["assignments"]}
        return {
            "scenario": scenario,
            "synthetic": True,
            "portfolio_sha256": digest(_PORTFOLIO),
            "notice_sha256": digest(_NOTICES[scenario]),
            "company": job["company"],
            "role": job["role"],
            "duties": job["duties"],
            "required": job["required"],
            "preferred": job["preferred"],
            "eligibility": prepared["eligibility"],
            "review_status": "user_review_required",
            "state": prepared["state"],
            "issues": sorted({*prepared["issues"], *(row["code"] for row in issues)}),
            "questions": [
                {
                    "id": question["id"],
                    "prompt": question["prompt"],
                    "experience": titles.get(assignments.get(question["id"])),
                    "answer": answers[question["id"]],
                    "length": writing["question_budgets"].get(question["id"], {}),
                }
                for question in job["questions"]
            ],
            "drafts": [
                {"kind": kind, "blocks": [{"style": style, "text": text} for style, text in rows]}
                for kind, rows in drafts.items()
            ],
            "files": {
                "status": "generated_ephemerally" if len(files) == 8 else "structured_drafts_only",
                "download_supported": False,
                "records": files,
            },
            "writing": _writing(writing, draft_sha256),
        }


def _check_edits(edits):
    if (
        not isinstance(edits, list)
        or len(edits) > EDIT_LIMIT
        or any(
            not isinstance(edit, dict)
            or set(edit) != {"id", "text"}
            or not isinstance(edit["id"], str)
            or len(edit["id"]) > 100
            or not isinstance(edit["text"], str)
            or not 1 <= len(edit["text"]) <= EDIT_TEXT_LIMIT
            for edit in edits
        )
    ):
        raise ValueError("Supply a bounded list of scoped edits")


def review_demo_writing(scenario: Scenario, draft_sha256: str, edits: list[dict]) -> dict:
    """Verify changes against the fixed draft. The user can review the proposal in chat."""
    _scenario(scenario)
    _check_edits(edits)
    with TemporaryDirectory(prefix="chiron-contest-writing-") as temporary:
        app, inventory = _open(Path(temporary).resolve(), scenario)
        _, _, _, _, writing, expected = _draft(app, scenario, inventory)
        if draft_sha256 != expected:
            raise ValueError("The writing proposal belongs to a different draft")
        proposal = writing["proposal_template"] | {"edits": edits}
        reviewed = _review_changes(writing, proposal)
        outcomes = [
            {k: row[k] for k in ("id", "question_id", "disposition", "reason")}
            | ({"accepted_text": row["proposed"]} if row["disposition"] == "verified" else {})
            for row in reviewed
        ]
    return {
        "scenario": scenario,
        "synthetic": True,
        "draft_sha256": draft_sha256,
        "guidance_sha256": GUIDANCE_SHA256,
        "native_skill_executed": False,
        "model_used_guidance": "unverified",
        "applied": False,
        "user_review_required": True,
        "edits": outcomes,
    }

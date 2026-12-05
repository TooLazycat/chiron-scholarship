"""Resume one owner's application preparation from the last committed Copilot transition."""

from contextlib import suppress
from html import escape
from pathlib import Path
from tempfile import TemporaryDirectory

from .application_documents import KINDS
from .application_render import ApplicationFontUnavailable, document_style
from .client_permissions import replace_config
from .core import ChironError, canonical_url, cleaned, digest, json_text
from .local_memory import _private_folder, _read_regular, _write_new

_STATE_NAMES = {
    "DISCOVERED": "공고 등록",
    "ELIGIBILITY_REVIEW": "자격 검토",
    "REQUIREMENTS_ANALYZED": "지원 요건 분석",
    "MATERIALS_SELECTED": "문항별 경험 선정",
    "DOCUMENTS_GENERATED": "서류 생성",
    "VERIFICATION_REQUIRED": "추가 확인 필요",
    "DOCUMENTS_VERIFIED": "서류 검증",
    "FORM_FILLED": "로컬 양식 입력",
    "READY_FOR_USER_SUBMISSION": "사용자 제출 전 검토",
    "SUBMITTED_CONFIRMED": "사용자 제출 확인",
}
_DECISIONS = {"ELIGIBLE": "적격", "INELIGIBLE": "부적격", "NEEDS_VERIFICATION": "추가 확인"}
_REMEDIES = {
    "DOCUMENT_RENDERERS_REQUIRED": "문서 생성 선택 기능을 설치한 뒤 같은 지원 ID로 재개하세요.",
    "APPLICATION_FONT_UNAVAILABLE": "문서의 모든 글자를 지원하는 한글 글꼴을 지정한 뒤 재개하세요.",
    "opportunity_changed": "공고의 정정 내용과 기존 지원 지침을 확인하고 같은 지원 ID에서 공고를 갱신하세요.",
    "artifact_location_changed": "로컬 서류 보관 경로를 확인하세요.",
    "qualification_access_required": "이 지원서에서 사용한 자격 기록을 검토할 수 있는 로컬 계정으로 다시 여세요.",
    "qualification_changed": "등록한 자격이나 공고별 준비 상태가 바뀌었습니다. 자격을 다시 확인하세요.",
    "application_requirement_pending": "공고의 필수 제출 서류를 확인하고 해당 항목의 준비 상태를 갱신하세요.",
    "eligibility_requires_review": "공고의 필수 자격과 확인되지 않은 정보를 대조하세요.",
    "missing_relevant_experience": "직무에 관련된 경험 원문을 등록하고 사용할 사실을 확인하세요.",
    "missing_experience": "해당 문항에서 요구하는 경험과 근거를 확인하세요.",
    "missing_profile_fact": "필수 인적 사항의 원문과 확인 상태를 점검하세요.",
    "blind_review_required": "공고의 블라인드 규칙에 따라 문서를 직접 확인하세요.",
    "blind_violation": "블라인드 규칙에 저촉되는 문구를 검토하세요.",
}
_RENDER_UNAVAILABLE = {"DOCUMENT_RENDERERS_REQUIRED", "APPLICATION_FONT_UNAVAILABLE"}


def _application_key(key, notice_text, source_url, opportunity_id, synthetic):
    if key is not None:
        return key
    if opportunity_id:
        identity = ["opportunity", opportunity_id]
    elif source_url:
        identity = ["url", canonical_url(source_url)]
    elif notice_text:
        identity = ["text", cleaned(notice_text, 1_000_000)]
    else:
        raise ValueError(
            "Supply a notice, a public detail URL, an opportunity ID or an existing application ID"
        )
    return "application-" + digest(json_text([bool(synthetic), identity]))[:32]


def _open(app, key, notice, source_url, opportunity_id, form_text, synthetic, template):
    try:
        data = app.status(key)
    except ChironError as exc:
        if exc.code != "NOT_FOUND" or not (notice or source_url or opportunity_id):
            raise
        try:
            app.start(
                key,
                notice,
                source_url=source_url,
                opportunity_id=opportunity_id,
                form_text=form_text,
                synthetic=bool(synthetic),
                workflow_template=template,
            )
        except ChironError as race:
            if race.code != "COPILOT_REVIEW":
                raise
            # Another client can create this application between the two transactions.
        data = app.status(key)
    different = (
        (opportunity_id and data["opportunity_id"] != opportunity_id)
        or (
            source_url
            and (
                not data["source_url"]
                or canonical_url(data["source_url"]) != canonical_url(source_url)
            )
        )
        or (notice and data["notice_text"] != cleaned(notice, 1_000_000))
        or (form_text and data["form_text"] != cleaned(form_text, 1_000_000))
        or (synthetic is True and not data["synthetic"])
        or (
            template is not None
            and ("packet" in data or "workflow_template" in data)
            and document_style(template) != data.get("template", data.get("workflow_template"))
        )
    )
    if different:
        raise ChironError(
            "WORKFLOW_INPUT_CHANGED",
            "This application has different inputs. Review the correction or use a new application ID",
        )
    return data


def _advance(app, key, data, template, eligibility_note, blind_reviewed):
    state = data["recorded_state"]
    stale = data["stale_reasons"]
    revision = {"expected_version": data["version"]}
    if state == "SUBMITTED_CONFIRMED" or {
        "artifact_location_changed",
        "qualification_access_required",
    }.intersection(stale):
        return False
    if "opportunity_changed" in stale:
        if data["notice_text"] or data["form_text"]:
            # Old supplemental text may refer to a superseded version of the notice.
            return False
        app.update_notice(key, **revision)
    elif state in {"DISCOVERED", "ELIGIBILITY_REVIEW"} or {
        "profile_changed",
        "qualification_changed",
    }.intersection(stale):
        app.analyze(key, **revision)
    elif state == "REQUIREMENTS_ANALYZED" or "portfolio_changed" in stale:
        app.select(key, **revision)
    elif state == "MATERIALS_SELECTED" or "artifact_changed" in stale:
        app.generate(
            key,
            template=template or data.get("workflow_template") or data.get("template"),
            **revision,
        )
    elif state == "DOCUMENTS_GENERATED" or (
        state == "VERIFICATION_REQUIRED"
        and (
            (blind_reviewed and not data.get("blind_reviewed"))
            or (
                eligibility_note
                and data.get("eligibility", {}).get("status") == "NEEDS_VERIFICATION"
                and eligibility_note != data.get("eligibility_review", {}).get("owner_note")
            )
        )
    ):
        app.verify(
            key,
            eligibility_note=eligibility_note,
            blind_reviewed=blind_reviewed
            or (state == "VERIFICATION_REQUIRED" and data.get("blind_reviewed", False)),
            **revision,
        )
    else:
        return False
    return True


def _issue_codes(data):
    issues = [*data.get("issues", []), *data["stale_reasons"]]
    return list(dict.fromkeys(i if isinstance(i, str) else i["code"] for i in issues))


def _list(items):
    return (
        "<ul>" + "".join("<li>" + escape(item) + "</li>" for item in items) + "</ul>"
        if items
        else "<p>없음</p>"
    )


def _review(app, data, result):
    job = data.get("job", {})
    company = job.get("company") or "기업 확인 필요"
    role = job.get("role") or "직무 확인 필요"
    docs = "".join(
        '<li><a href="'
        + escape(Path(doc["path"]).as_uri(), quote=True)
        + '">'
        + escape(KINDS[doc["kind"]])
        + " ("
        + doc["format"].upper()
        + ")</a></li>"
        for doc in result["documents"]
    )
    notes = [_REMEDIES.get(code, code) for code in result["issues"]]
    notes.extend(question["question"] for question in result["questions"])
    readiness = result.get("readiness")
    if readiness:
        notes.append("공고 기준 준비 상태 / " + readiness["label"])
        notes.extend(
            dict.fromkeys(
                row["action"]
                for row in readiness["requirements"]
                if row["action"] and row["status"] != "met"
            )
        )
    source = data.get("source_url") or job.get("source_url")
    source_details = [
        label + value
        for label, value in (("공고 원문 ", source), ("마감 ", job.get("deadline")))
        if value
    ]
    steps = [f"{step['version']}. {_STATE_NAMES[step['state']]}" for step in result["steps"]]
    page = (
        '<!doctype html><html lang="ko"><meta charset="utf-8">'
        "<meta http-equiv=\"Content-Security-Policy\" content=\"default-src 'none'; base-uri 'none'; form-action 'none'\">"
        "<title>지원 준비 검토</title><main>"
        f"<h1>{escape(company)} / {escape(role)}</h1>"
        f"<p>{'합성 공고' if data['synthetic'] else '지원 준비'} | {escape(data['id'])} | 판본 {data['version']}</p>"
        f"<p>지원 상태: {_STATE_NAMES[result['state']]} / 자격: {_DECISIONS.get(result['eligibility'], '검토 전')}</p>"
        "<p>이 화면은 생성 시점의 로컬 검토본입니다. 제출 전 같은 지원 ID로 다시 열어 현재 근거와 서류를 확인하세요.</p>"
        "<h2>지원 대상 공고</h2>"
        + _list(source_details)
        + "<h3>공고에서 읽은 필수 조건</h3>"
        + (
            _list(job["required"])
            if job.get("required")
            else "<p>원문에서 필수 조건을 확인하세요.</p>"
        )
        + "<h3>공고에서 읽은 우대 조건</h3>"
        + (
            _list(job["preferred"])
            if job.get("preferred")
            else "<p>확인된 우대 조건이 없습니다.</p>"
        )
        + "<h2>지원자가 확인할 사항</h2>"
        + _list(notes)
        + "<h2>작성한 지원 서류</h2><p>아래는 준비한 파일입니다. 실제 제출할 종류와 형식은 공고의 제출 안내를 확인하세요.</p>"
        + ("<ul>" + docs + "</ul>" if docs else "<p>현재 확인할 파일이 없습니다.</p>")
        + "<h2>지원 양식 준비</h2><p>공고 본문과 공식 지원 페이지에서 별도로 요구하는 문항, 필수 증빙과 파일 형식을 확인하세요. "
        "개인정보 제공 동의, 서명과 최종 제출은 지원자가 직접 진행합니다.</p>"
        + _list(
            [
                *job.get("required_fields", []),
                *(q["prompt"] for q in job.get("questions", [])),
                *(rule["text"] for rule in job.get("attachment_rules", [])),
            ]
        )
        + (
            "<h3>전형 안내 원문에서 읽은 항목</h3>" + _list(job["process"])
            if job.get("process")
            else ""
        )
        + "<h2>작업 기록</h2>"
        + _list(steps)
        + "</main></html>"
    )
    with app.memory.db.transaction(write=True) as conn:
        owner = app._owner(conn)
        current = app._read(conn, owner, data["id"])
        # A profile or portfolio change can invalidate a packet without advancing its revision.
        stale_reasons = app._current(
            conn, owner, current, app.portfolio.inventory_for_owner(conn, owner)
        )
        if (
            current["version"] != data["version"]
            or stale_reasons != data["stale_reasons"]
            or app._readiness(conn, owner, current) != result.get("readiness")
        ):
            raise ChironError(
                "VERSION_CONFLICT", "The application changed before publishing its review"
            )
        folder = app.chiron.data_dir.resolve()
        for name in ("application-reviews", owner, data["id"]):
            folder = folder / name
            _private_folder(folder)
        target = folder / f"v{data['version']}-{digest(page)[:16]}.html"
        if not target.exists():
            with TemporaryDirectory(dir=folder) as temporary:
                candidate = Path(temporary) / "review.html"
                _write_new(candidate, page)
                with suppress(FileExistsError):
                    replace_config(candidate, target, existing=False)
        if _read_regular(target, 16_000_000) != page.encode():
            raise ChironError("REVIEW_CHANGED", "The local review file has been modified")
    return str(target)


def prepare_application(
    app,
    key=None,
    *,
    notice_text="",
    source_url=None,
    opportunity_id=None,
    form_text="",
    synthetic=None,
    template=None,
    available_skills=(),
    eligibility_note=None,
    blind_reviewed=False,
):
    """Prepare or resume a local packet. Identity and optimistic revisions guard every step."""
    from .adaptive_writing import writing_plan

    key = _application_key(key, notice_text, source_url, opportunity_id, synthetic)
    data = _open(app, key, notice_text, source_url, opportunity_id, form_text, synthetic, template)
    if eligibility_note:
        eligibility_note = cleaned(eligibility_note, 1500)
    writing = writing_plan(list(KINDS), available_skills)
    for _ in range(16):  # Six normal transitions; allow a concurrent preparer to finish first.
        blocked = None
        try:
            advanced = _advance(app, key, data, template, eligibility_note, blind_reviewed)
        except ApplicationFontUnavailable:
            advanced, blocked = False, "APPLICATION_FONT_UNAVAILABLE"
        except ChironError as exc:
            if exc.code == "VERSION_CONFLICT":
                data = app.status(key)
                continue
            if exc.code not in _RENDER_UNAVAILABLE:
                raise
            advanced, blocked = False, exc.code
        if advanced:
            data = app.status(key)
            continue
        eligibility = data.get("eligibility", {})
        questions = eligibility.get("clarification", {}).get("user_questions", [])
        issues = _issue_codes(data) + ([blocked] if blocked else [])
        result = {
            "id": key,
            "version": data["version"],
            "state": data["state"],
            "recorded_state": data["recorded_state"],
            "synthetic": data["synthetic"],
            "eligibility": eligibility.get("status"),
            "readiness": data.get("readiness"),
            "questions": [
                {k: row[k] for k in ("field", "question", "requires_consent") if k in row}
                for row in questions
                if isinstance(row.get("question"), str)
            ],
            "issues": issues,
            "steps": [
                {"version": row["version"], "state": row["state"]} for row in data["history"]
            ],
            "documents": [] if data["stale_reasons"] else data.get("packet", {}).get("files", []),
            "writing": writing,
            "form_preparation": "LOCAL_REVIEW",
        }
        try:
            result["review_file"] = _review(app, data, result)
        except ChironError as exc:
            if exc.code != "VERSION_CONFLICT":
                raise
            data = app.status(key)
            continue
        return result
    raise ChironError(
        "VERSION_CONFLICT",
        "Concurrent updates prevented a stable review. Resume using the same application ID",
    )

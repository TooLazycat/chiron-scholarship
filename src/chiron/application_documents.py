"""Build and independently reopen a private, versioned application document packet."""

import errno
import hashlib
import json
import os
import re
import sys
import tempfile
from pathlib import Path

from . import application_render as render
from .application_polish import phrase
from .applications import _measure, draft, verify_draft
from .career_matching import rank_experiences
from .core import ChironError, Question, digest, json_text
from .credentials import _private_windows_acl
from .local_memory import _private_folder, _read_regular

KINDS = {
    "resume": "이력서",
    "cover_letter": "자기소개서",
    "experience": "경험 및 직무기술서",
    "portfolio": "직무 포트폴리오",
}
_FIELDS = {
    "role": "담당 역할",
    "action": "수행 내용",
    "individual_result": "개인 성과",
    "team_result": "팀 성과",
    "period": "활동 기간",
    "context": "배경",
    "task": "과제",
    "competencies": "확인한 역량",
    "project": "프로젝트",
    "public_link": "공개 링크",
    "award": "수상",
    "certifications": "보유 자격증",
    "name": "성명",
    "email": "이메일",
    "phone": "연락처",
}
_LAYOUTS = {
    "resume": ("period", "role", "action", "individual_result", "competencies"),
    "experience": (
        "period",
        "context",
        "task",
        "role",
        "action",
        "individual_result",
        "team_result",
    ),
    "portfolio": (
        "project",
        "context",
        "task",
        "action",
        "individual_result",
        "team_result",
        "competencies",
    ),
}
_ATTACHMENT_LABELS = {
    "resume": ("이력서", "resume", "résumé"),
    "cover_letter": ("자기소개서", "cover letter"),
    "experience": ("경험기술서", "직무기술서", "경력기술서", "experience description"),
    "portfolio": ("포트폴리오", "portfolio"),
}
_BLIND = (
    (
        r"학교|학력|대학|학벌",
        r"[가-힣a-zA-Z]{2,}(?:대학교|대학원|고등학교|중학교|초등학교)|[가-힣]{2,}대(?:\s|에서|학교|$)|\buniversity\b",
    ),
    (r"연령|나이|생년|생일", r"\d{2,4}\s*년생|(?:나이|만)\s*\d{1,3}\s*(?:살|세)|생년월일"),
    (r"성별", r"남성|여성|남자|여자|성별"),
    (r"출신지|출생지|지역", r"출신지|출생지|고향|[가-힣]{2,}\s*출신"),
    (r"연락처|이메일|전화", r"[\w.+-]+@[\w.-]+\.\w+|01\d[- ]?\d{3,4}[- ]?\d{4}"),
    (r"가족|부모", r"아버지|어머니|부모님|가족관계"),
)


def _issue(rows, code, **context):
    item = {"code": code, **context}
    if item not in rows:
        rows.append(item)


def _text(value):
    return ", ".join(value) if isinstance(value, list) else str(value)


def _selected(row, confirmed, issues):
    key = row.get("experience_id")
    if not key:
        return None
    exp = confirmed.get(key)
    if not exp or row.get("source_version") != exp.get("version"):
        _issue(issues, "experience_revision_changed", experience_id=key)
        return None
    return exp


def _answer(question, exp, all_experiences, issues, edit):
    qid = question["id"]
    if len(question["prompt"]) > 1000:
        _issue(issues, "review_long_question", question_id=qid)
        return "", []
    # M13 determines the facts and M14 checks their original attribution and version.
    evidence = draft(
        {"id": "application-packet", "title": "", "questions": []},
        Question(qid, question["prompt"]),
        [exp],
        experience_ids=[exp["id"]],
    )
    if not verify_draft(evidence, all_experiences):
        _issue(issues, "unverified_claim", question_id=qid)
        return "", []
    claims = sorted(evidence["claims"], key=lambda c: c["field"] != "action")
    caps = question.get("limits") or {}
    if not caps and question.get("limit") is not None:
        caps = {question.get("unit"): question["limit"]}
    parts, fields = [], []
    for claim in claims:
        value = claim["value"]
        if claim["field"] == "team_result":
            value = f"팀 성과: {value}"
        candidate = "\n".join([*parts, value])
        if not parts or all(
            (n := _measure(candidate, unit)) is not None and n <= limit
            for unit, limit in caps.items()
        ):
            parts.append(value)
            fields.append(claim["field"])
    for index, field in enumerate(fields):
        value = _text(exp[field])
        value = edit("cover_letter", qid, exp, field, value)
        parts[index] = f"팀 성과: {value}" if field == "team_result" else value
    answer = "\n".join(parts)
    if not answer:
        _issue(issues, "missing_answer", question_id=qid)
    for unit, limit in caps.items():
        observed = _measure(answer, unit)
        if observed is None:
            _issue(issues, "unknown_length_unit", question_id=qid)
        elif observed > limit:
            _issue(
                issues,
                "length_exceeded",
                question_id=qid,
                unit=unit,
                observed=observed,
                limit=limit,
            )
    for unit, limit in question.get("minimums", {}).items():
        observed = _measure(answer, unit)
        if observed is None or observed < limit:
            _issue(issues, "length_minimum_unmet", question_id=qid, unit=unit)
    return answer, fields


def _blind_review(rules, content, manual, issues):
    for rule in rules:
        for category, marker in _BLIND:
            if re.search(category, rule) and re.search(marker, content, flags=re.I):
                _issue(issues, "blind_violation", rule=rule)
        # Indirect identifiers (names, relatives, affiliations) require an owner's read-through.
        if not manual:
            _issue(issues, "blind_review_required", rule=rule)


_IDENTITY_POLICY = {
    "name": r"성명|이름|실명|인적\s*사항|개인\s*정보",
    "email": r"이메일|이메일주소|메일\s*주소|연락처|인적\s*사항|개인\s*정보",
    "phone": r"연락처|전화|휴대폰|인적\s*사항|개인\s*정보",
}


def _compose(
    job,
    experiences,
    assignments,
    role_matches,
    profile_facts,
    blind_reviewed,
    evidence_facts,
    *,
    polish=None,
    polish_rows=None,
    freeform_results=True,
):
    sources = {fact["id"]: fact for fact in evidence_facts or [] if fact.get("usable")}
    claims = []
    edits = polish or {}
    used_edits = set()

    def edit(kind, qid, exp, field, text):
        if not edits and polish_rows is None:
            return text
        return phrase(kind, qid, exp, field, text, sources, edits, used_edits, polish_rows)

    def evidence(kind, paragraph, field, exp):
        backing = [
            sources[key]
            for key in exp.get("fact_ids", [])
            if key in sources
            and sources[key]["field"] in ({field, "project"} if field == "title" else {field})
        ]
        ref = {
            "experience_id": exp["id"],
            "source_version": exp["version"],
            "field": field,
            "evidence_ref": exp.get("evidence_ref"),
        }
        ref["sources"] = [
            {key: f.get(key) for key in ("id", "version", "source_id", "source_version", "locator")}
            for f in backing
        ]
        claims.append({"kind": kind, "paragraph": paragraph, **ref})

    issues, answers, versions, profile_versions = [], {}, {}, {}
    confirmed = {exp["id"]: exp for exp in experiences if exp.get("status") == "user_confirmed"}
    matches = rank_experiences(job, experiences) if role_matches is None else role_matches
    selected = {}
    for row in [*matches[:5], *assignments]:
        if exp := _selected(row, confirmed, issues):
            selected[exp["id"]] = exp
            versions[exp["id"]] = exp["version"]
    if not selected:
        _issue(issues, "missing_relevant_experience")
    if not job.get("company") or not job.get("role"):
        _issue(issues, "missing_job_identity")
    for reason in job.get("review", []):
        _issue(issues, "job_review_required", reason=reason)
    target = " / ".join(x for x in (job.get("company"), job.get("role")) if x)
    docs = {
        kind: [("title", title)] + ([("body", target)] if target else [])
        for kind, title in KINDS.items()
    }
    owner_text = []
    personal = []
    for item in profile_facts or []:
        if (
            item.get("usable")
            and item.get("status") == "user_confirmed"
            and item.get("origin") != "inferred"
            and item["field"] in _IDENTITY_POLICY
        ):
            if any(
                re.search(_IDENTITY_POLICY[item["field"]], rule)
                for rule in job.get("blind_rules", [])
            ):
                personal.append(item)
                continue
            docs["resume"].append(("body", f"{_FIELDS[item['field']]}: {item['value']}"))
            profile_versions[item["id"]] = item["version"]
            owner_text.append(item["value"])
            claims.append(
                {
                    "kind": "resume",
                    "paragraph": len(docs["resume"]),
                    "field": item["field"],
                    "sources": [
                        {
                            key: item.get(key)
                            for key in ("id", "version", "source_id", "source_version", "locator")
                        }
                    ],
                }
            )
    for exp in selected.values():
        owner_text.append(exp["title"])
        for kind, fields in _LAYOUTS.items():
            docs[kind].append(("heading", exp["title"]))
            evidence(kind, len(docs[kind]), "title", exp)
            for field in fields:
                if exp.get(field):
                    value = edit(kind, None, exp, field, _text(exp[field]))
                    docs[kind].append(("body", f"{_FIELDS[field]}: {value}"))
                    owner_text.append(value)
                    evidence(kind, len(docs[kind]), field, exp)
    for fact in profile_facts or []:
        field = fact.get("field")
        if field not in {"award", "certifications", "public_link"} or not fact.get("usable"):
            continue
        if fact.get("origin") == "inferred" or fact.get("status") != "user_confirmed":
            continue
        value = _text(fact["value"])
        if field == "public_link" and fact["subject"] not in {
            exp["title"] for exp in selected.values()
        }:
            continue
        profile_versions[fact["id"]] = fact["version"]
        owner_text.append(value)
        kind = "portfolio" if field == "public_link" else "resume"
        docs[kind].append(("body", f"{_FIELDS[field]}: {value}"))
        claims.append(
            {
                "kind": kind,
                "paragraph": len(docs[kind]),
                "field": field,
                "sources": [
                    {
                        key: fact.get(key)
                        for key in ("id", "version", "source_id", "source_version", "locator")
                    }
                ],
            }
        )
    by_question = {row["question_id"]: row for row in assignments}
    for question in job.get("questions", []):
        qid = question["id"]
        exp = selected.get(by_question.get(qid, {}).get("experience_id"))
        answer, used_fields = _answer(question, exp, confirmed, issues, edit) if exp else ("", [])
        if not answer:
            _issue(issues, "missing_answer", question_id=qid)
        answers[qid] = answer
        docs["cover_letter"].append(("heading", question["prompt"]))
        if answer:
            docs["cover_letter"].append(("body", answer))
            owner_text.append(answer)
            for field in used_fields:
                evidence("cover_letter", len(docs["cover_letter"]), field, exp)
    if not job.get("questions") and selected:
        docs["cover_letter"].append(("heading", "직무 관련 경험"))
        for exp in selected.values():
            fields = ["action"]
            if (
                freeform_results
                and exp.get("individual_result")
                and exp["individual_result"] != exp["action"]
            ):
                fields.append("individual_result")
            paragraph = " ".join(
                edit("cover_letter", None, exp, field, exp[field]) for field in fields
            )
            docs["cover_letter"].append(("body", paragraph))
            owner_text.append(paragraph)
            for field in fields:
                evidence("cover_letter", len(docs["cover_letter"]), field, exp)
    _blind_review(job.get("blind_rules", []), "\n".join(owner_text), blind_reviewed, issues)
    for item in personal:
        if any(item["value"].casefold() in text.casefold() for text in owner_text):
            _issue(issues, "blind_identifier_in_claim", field=item["field"])
    if set(edits) != used_edits:
        raise ChironError("POLISH_EVIDENCE", "A polished phrase lost its original reviewed source")
    return docs, answers, versions, profile_versions, claims, issues


def document_kinds_in_label(label):
    """Recognize named submission documents without guessing from an upload control id."""
    text = label.casefold()
    return [
        kind
        for kind, labels in _ATTACHMENT_LABELS.items()
        if any(label in text for label in labels)
    ]


def required_document_kinds(job):
    return list(
        dict.fromkeys(
            kind for label in job.get("attachments", []) for kind in document_kinds_in_label(label)
        )
    )


def _attachment_rules(job, kind):
    for rule in job.get("attachment_rules", []):
        named = document_kinds_in_label(rule["text"])
        if kind in named or (not named and rule["text"] not in job.get("attachments", [])):
            yield rule


def _allowed_variant(rule, file_format, size_bytes):
    if rule.get("formats") and file_format not in rule["formats"]:
        return "attachment_format"
    if rule.get("max_bytes") is not None and size_bytes > rule["max_bytes"]:
        return "attachment_size"
    return None


def attachment_matches(job, binding_kind, file_format, size_bytes):
    """Check an actual attachment variant against all applicable global and named limits."""
    return (
        binding_kind in KINDS
        and file_format in {"pdf", "docx"}
        and type(size_bytes) is int
        and size_bytes > 0
        and all(
            not _allowed_variant(rule, file_format, size_bytes)
            for rule in _attachment_rules(job, binding_kind)
        )
    )


def _attachment_review(job, files, issues):
    for label in job.get("attachments", []):
        if not document_kinds_in_label(label) or re.search(
            r"증명서|증빙|자격증\s*사본|성적표|transcript|certificate|지정\s*양식", label, re.I
        ):
            _issue(issues, "additional_attachment_required", rule=label)
    for kind in KINDS:
        variants = [f for f in files if f["kind"] == kind]
        for rule in _attachment_rules(job, kind):
            if len(document_kinds_in_label(rule["text"])) > 1 and len(rule.get("formats", [])) > 1:
                _issue(issues, "attachment_mapping_review", rule=rule["text"])
            reasons = [_allowed_variant(rule, f["format"], f["size_bytes"]) for f in variants]
            variants = [f for f, reason in zip(variants, reasons, strict=True) if reason is None]
            if not variants and reasons:
                code = "attachment_size" if "attachment_size" in reasons else "attachment_format"
                _issue(issues, code, kind=kind, rule=rule["text"])


def _inventory(directory, docs, issues):
    files = []
    for kind, rows in docs.items():
        expected = "".join(text for _, text in rows)
        for fmt in ("docx", "pdf"):
            path = directory / (kind + "." + fmt)
            try:
                raw = _read_regular(path, 40_000_000)
            except (ChironError, OSError):
                _issue(issues, "missing_or_invalid_file", kind=kind, format=fmt)
                continue
            try:
                content = render.readback(path, data=raw)
            except Exception:  # Optional readers expose format-specific errors for damaged files.
                _issue(issues, "unreadable_file", kind=kind, format=fmt)
            else:
                if "".join(content.split()) != "".join(expected.split()):
                    _issue(issues, "rendered_text_mismatch", kind=kind, format=fmt)
            files.append(
                {
                    "kind": kind,
                    "format": fmt,
                    "path": path.name,
                    "size_bytes": len(raw),
                    "sha256": hashlib.sha256(raw).hexdigest(),
                }
            )
    return files


def _result(directory, files, answers, versions, profile_versions, issues):
    return {
        "directory": str(directory),
        "files": [row | {"path": str(directory / row["path"])} for row in files],
        "answers": answers,
        "fact_versions": versions,
        "profile_fact_versions": profile_versions,
        "issues": issues,
        "verified": not issues,
    }


def _publish(staging, parent):
    for n in range(1, 1_000_000):
        version = parent / f"v{n:06d}"
        try:
            version.mkdir(mode=0o700)
        except FileExistsError:
            continue
        target = version / "documents"
        try:
            _private_folder(version)
            staging.rename(target)
        except OSError:
            version.rmdir()
            raise
        return target
    raise OSError(errno.ENOSPC, "No free document revision")


def _checked_path(raw):
    path = Path(raw).expanduser().absolute()
    if ".." in path.parts:
        raise ValueError("Use an absolute local directory without parent traversal")
    for component in [*reversed(path.parents), path]:
        if component.is_symlink() or component.is_junction():
            # Standard macOS temporary directories are fixed system links.
            if (
                sys.platform == "darwin"
                and str(component) in {"/tmp", "/var"}
                and component.resolve() == Path("/private") / component.name
            ):
                continue
            raise ValueError("Application directory may not contain a symbolic link or junction")
    return path


def _private_tree(root):
    missing = []
    path = root
    while not path.exists():
        missing.append(path)
        path = path.parent
    for path in reversed(missing):
        _private_folder(path)
    # A caller may select an existing general output directory. Its ACL and
    # unrelated contents belong to the user. Only CHIRON's new subtree is private.
    if not missing and os.name != "nt":
        _private_folder(root)


def _empty_file(path):
    path.touch(mode=0o600, exist_ok=False)
    if os.name == "nt":
        _private_windows_acl(path)


def generate_packet(
    output_root,
    application_id,
    job,
    facts,
    assignments,
    *,
    role_matches=None,
    template=None,
    profile_facts=None,
    font_path=None,
    blind_reviewed=False,
    evidence_facts=None,
    polish=None,
):
    """Export four editable DOCX files and four font-embedded PDFs for one local application."""
    if not isinstance(application_id, str) or not re.fullmatch(
        r"[A-Za-z0-9][A-Za-z0-9_-]{0,95}", application_id
    ):
        raise ValueError("Use a simple application id")
    render.require_renderers()
    style = render.document_style(template)
    docs, answers, versions, profile_versions, claims, issues = _compose(
        job,
        facts,
        assignments,
        role_matches,
        profile_facts,
        blind_reviewed,
        evidence_facts,
        polish=polish,
    )
    alias, family = render.select_font(docs, font_path)
    root = _checked_path(output_root)
    _private_tree(root)
    parent = root / application_id
    _private_folder(parent)
    with tempfile.TemporaryDirectory(dir=parent, prefix=".export-") as temporary:
        staging = Path(temporary) / "documents"
        _private_folder(Path(temporary))
        _private_folder(staging)
        for kind, rows in docs.items():
            docx, pdf = staging / f"{kind}.docx", staging / f"{kind}.pdf"
            _empty_file(docx)
            _empty_file(pdf)
            render.write_docx(docx, rows, style, family)
            render.write_pdf(pdf, rows, style, alias)
        files = _inventory(staging, docs, issues)
        _attachment_review(job, files, issues)
        manifest = {
            "schema": "chiron.application-documents/1",
            "freeform_results": True,
            "job_hash": digest(json_text(job)),
            "files": files,
            "fact_versions": versions,
            "profile_fact_versions": profile_versions,
            "style": style,
            "claims": claims,
            "content_hash": digest(json_text(docs)),
        }
        if polish:
            manifest["polish_sha256"] = digest(json_text(polish))
        path = staging / "manifest.json"
        _empty_file(path)
        path.write_text(json_text(manifest), encoding="utf8")
        directory = _publish(staging, parent)
    return _result(directory, files, answers, versions, profile_versions, issues) | {
        "freeform_results": True
    }


def verify_packet(
    directory,
    job,
    facts,
    assignments,
    *,
    role_matches=None,
    template=None,
    profile_facts=None,
    blind_reviewed=False,
    evidence_facts=None,
    polish=None,
):
    """Re-derive expected content from current facts; inspect bytes even after manual edits."""
    render.require_renderers()
    directory = _checked_path(directory)
    path = directory / "manifest.json"
    try:
        manifest = json.loads(_read_regular(path, 2_000_000))
        if (
            not isinstance(manifest, dict)
            or manifest.get("schema") != "chiron.application-documents/1"
            or ("freeform_results" in manifest and manifest["freeform_results"] is not True)
        ):
            raise ValueError("Invalid manifest schema")
    except (ChironError, OSError, UnicodeError, ValueError):
        manifest = None
    docs, answers, versions, profile_versions, claims, issues = _compose(
        job,
        facts,
        assignments,
        role_matches,
        profile_facts,
        blind_reviewed,
        evidence_facts,
        polish=polish,
        freeform_results=bool(manifest and manifest.get("freeform_results")),
    )
    files = _inventory(directory, docs, issues)
    _attachment_review(job, files, issues)
    if manifest is None:
        _issue(issues, "missing_or_invalid_manifest")
    else:
        checks = {
            "job_hash": digest(json_text(job)),
            "fact_versions": versions,
            "profile_fact_versions": profile_versions,
            "content_hash": digest(json_text(docs)),
            "files": files,
            "claims": claims,
        }
        if polish or "polish_sha256" in manifest:
            checks["polish_sha256"] = digest(json_text(polish or {}))
        if template is not None:
            checks["style"] = render.document_style(template)
        for key, value in checks.items():
            if manifest.get(key) != value:
                _issue(issues, "packet_changed", component=key)
    return _result(directory, files, answers, versions, profile_versions, issues)

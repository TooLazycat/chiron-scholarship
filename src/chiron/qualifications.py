"""Versioned declarations for local qualification and preparation decisions."""

import json
import unicodedata
from datetime import datetime

from .core import KST, cleaned, identifier, iso
from .eligibility_context import ENUMS, SENSITIVE_FIELDS, TERM_FIELDS, private_eligibility_context

# Courses and credentials use the reviewed course or credential title as their name.
# Scalar academic observations use term and period to identify the comparison group.
_FIELDS = {
    "training": {"provider", "completion_date", "hours", "certificate"},
    "scholarship": {"term", "award_status", "category", "amount", "restrictions"},
    "certification": {"issuer", "acquired_on", "grade"},
    "language_score": {"value", "scale", "tested_on"},
    "award": {"provider", "received_on", "category"},
    "experience": {"role", "provider", "completion_date"},
    "participation": {"participation_status", "provider", "completion_date", "term"},
    "institution": {"institution_id", "term"},
    "major": {"term"},
    "degree": {"value", "awarded_on"},
    "enrollment": {"term", "value"},
    "expected_graduation": {"value"},
    "gpa": {"period", "term", "value", "scale"},
    "credits": {"period", "term", "value"},
    "academic_term": {"term"},
    "aid_bracket": {"term", "value"},
    "declaration": {"value"},
}
_REQUIRED = {
    "language_score": {"value", "scale"},
    "scholarship": {"term", "award_status"},
    "participation": {"participation_status"},
    "experience": {"role"},
    "degree": {"value"},
    "enrollment": {"term", "value"},
    "expected_graduation": {"value"},
    "gpa": {"period", "term", "value", "scale"},
    "credits": {"period", "term", "value"},
    "aid_bracket": {"term", "value"},
    "academic_term": {"term"},
    "declaration": {"value"},
}
PERIODIC = {
    "institution",
    "major",
    "enrollment",
    "expected_graduation",
    "gpa",
    "credits",
    "academic_term",
    "aid_bracket",
    "declaration",
}
KINDS = tuple(_FIELDS)
AWARD_STATUSES = ("applied", "selected", "received", "withdrawn", "cancelled")
PARTICIPATION_STATUSES = (
    "applied",
    "selected",
    "participating",
    "completed",
    "withdrawn",
    "cancelled",
)
_DECLARATIONS = (
    set(ENUMS) | set(TERM_FIELDS) | set(SENSITIVE_FIELDS) | {"multichild", "work_available"}
)
_ENROLLMENT = {"enrolled", "leave", "graduated", "expected_graduate", "completed"}
_SCALAR = {"gpa", "credits", "aid_bracket", "enrollment", "academic_term", "expected_graduation"}


def _key(value):
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())


def _date(value):
    from .eligibility import _date as strict_date

    return strict_date(value).isoformat()


def _details(kind, name, source, status):
    from .eligibility import _term, private_financial_profile

    if not isinstance(source, dict) or source.keys() - _FIELDS[kind]:
        raise ValueError("기록 종류에 맞는 세부 항목을 입력하세요.")
    if status == "confirmed" and not _REQUIRED.get(kind, set()) <= source.keys():
        raise ValueError("확인한 기록의 필수 항목이 누락됐습니다.")
    if status == "absent" and kind == "scholarship" and "term" not in source:
        raise ValueError("장학금 미수혜 확인에는 해당 학기가 필요합니다.")
    if status != "confirmed" and source.keys() - {"term", "period"}:
        raise ValueError("미확인, 미보유, 철회 기록에는 값 대신 학기 범위만 입력하세요.")
    result = {}
    for key, value in source.items():
        if key == "term":
            result[key] = _term(value)
        elif key == "period":
            if value not in ("previous_term", "cumulative"):
                raise ValueError("성적과 학점의 기준 기간을 구분하세요.")
            result[key] = value
        elif key in {"completion_date", "acquired_on", "tested_on", "received_on", "awarded_on"}:
            result[key] = _date(value)
        elif key == "hours":
            if type(value) not in (int, float) or not 0 < value <= 100000:
                raise ValueError("이수 시간을 양수로 입력하세요.")
            result[key] = value
        elif key == "amount":
            if type(value) is not int or not 0 <= value <= 10**12:
                raise ValueError("실제 금액을 원 단위 정수로 입력하세요.")
            result[key] = value
        elif key == "restrictions":
            if not isinstance(value, list) or len(value) > 20:
                raise ValueError("확인한 수혜 제한을 목록으로 입력하세요.")
            result[key] = [cleaned(v, 250) for v in value]
        elif key in {"award_status", "participation_status"}:
            allowed = AWARD_STATUSES if key == "award_status" else PARTICIPATION_STATUSES
            if value not in allowed:
                raise ValueError("신청, 선정, 실제 수혜 또는 참여 상태를 구분하세요.")
            result[key] = value
        elif key in {"value", "scale"}:
            result[key] = value
        else:
            result[key] = cleaned(value, 120)
    if status != "confirmed":
        return result
    if kind in {"gpa", "credits", "aid_bracket"}:
        observation = {k: v for k, v in result.items() if k != "period"}
        if kind == "aid_bracket":
            return private_financial_profile({kind: observation})[kind]
        period = result["period"]
        return private_financial_profile({kind: {period: observation}})[kind][period] | {
            "period": period
        }
    if kind == "language_score":
        mark = {k: result[k] for k in ("value", "scale")}
        score = private_eligibility_context({kind: {name: mark}})[kind][name.casefold()]
        return result | score
    if kind == "declaration":
        raw = result["value"]
        if name in ("multichild", "work_available"):
            result["value"] = private_financial_profile({name: raw})[name]
        else:
            consent = [name] if name in SENSITIVE_FIELDS else []
            result["value"] = private_eligibility_context({name: raw}, consent)[name]
    elif kind == "expected_graduation":
        result["value"] = _date(result["value"])
    elif kind == "enrollment" and result["value"] not in tuple(_ENROLLMENT):
        raise ValueError("확인한 학적 상태를 입력하세요.")
    elif kind == "degree":
        result["value"] = cleaned(result["value"], 120)
    return result


def qualification_fields(data, consent_fields=()):
    allowed = {
        "kind",
        "name",
        "details",
        "status",
        "valid_from",
        "valid_until",
        "evidence_ref",
        "evidence_fact",
    }
    if not isinstance(data, dict) or data.keys() - allowed or data.get("kind") not in KINDS:
        raise ValueError("지원하는 자격 기록 종류와 항목을 확인하세요.")
    kind, name = data["kind"], cleaned(data.get("name"), 120)
    if not name.isprintable():
        raise ValueError("기록 이름에 제어 문자를 사용할 수 없습니다.")
    status = data.get("status", "confirmed")
    if status not in ("confirmed", "absent", "unknown", "withdrawn"):
        raise ValueError("자격 기록의 확인 상태를 선택하세요.")
    if kind == "declaration" and name not in _DECLARATIONS:
        raise ValueError("지원하는 자격 선언 항목을 선택하세요.")
    expected = (
        {name}
        if kind == "declaration" and name in SENSITIVE_FIELDS and status in ("confirmed", "absent")
        else set()
    )
    if (
        not isinstance(consent_fields, (list, tuple))
        or any(not isinstance(s, str) for s in consent_fields)
        or set(consent_fields) != expected
    ):
        raise ValueError("저장할 민감 항목별로 명시적인 동의가 필요합니다.")
    fields = {
        "kind": kind,
        "name": name,
        "status": status,
        "details": _details(kind, name, data.get("details", {}), status),
    }
    if "evidence_fact" in data:
        proof = data["evidence_fact"]
        if (
            not isinstance(proof, dict)
            or proof.keys() != {"id", "version"}
            or type(proof["version"]) is not int
            or proof["version"] < 1
            or status != "confirmed"
        ):
            raise ValueError("포트폴리오에서 확인한 근거의 식별자와 검토 버전이 필요합니다.")
        fields["evidence_fact"] = {"id": identifier(proof["id"]), "version": proof["version"]}
    if "evidence_ref" in data:
        if status in ("withdrawn", "unknown"):
            raise ValueError("기록을 철회할 때에는 근거 위치도 비워 주세요.")
        fields["evidence_ref"] = cleaned(data["evidence_ref"], 250)
    if (
        kind == "experience"
        and status == "confirmed"
        and not (fields.get("evidence_ref") or fields.get("evidence_fact"))
    ):
        raise ValueError("확인한 경험에는 근거 위치가 필요합니다.")
    for key in ("valid_from", "valid_until"):
        if key in data:
            fields[key] = _date(data[key])
    start = _start(fields)
    if fields.get("valid_until") and start and start > fields["valid_until"]:
        raise ValueError("유효기간과 취득일 또는 이수일을 확인하세요.")
    fields["lifecycle"] = (
        "expiring"
        if "valid_until" in data or kind == "language_score"
        else "periodic"
        if kind in PERIODIC
        else "persistent"
    )
    if expected:
        fields["consent_fields"] = sorted(expected)
    return fields


def _start(row):
    details = row["details"]
    return max(
        (
            day
            for day in (
                row.get("valid_from"),
                details.get("acquired_on"),
                details.get("completion_date"),
                details.get("tested_on"),
                details.get("awarded_on"),
                details.get("received_on"),
            )
            if day
        ),
        default=None,
    )


def known_at(updated_at, clock):
    stamp = iso(updated_at, None)
    return bool(stamp and clock.utcoffset() is not None and datetime.fromisoformat(stamp) <= clock)


def qualification_snapshot(profile, clock):
    """Only compare records already observed and in effect at the decision instant."""
    if not profile.get("qualification_records"):
        return profile
    instant = clock or datetime.now(KST)
    day = reference_day(instant) if instant.utcoffset() is not None else None
    records = [
        row
        for row in profile["qualification_records"]
        if known_at(row.get("updated_at"), instant) and (_start(row) or "") <= day
    ]
    current = profile | {"qualification_records": records}
    if day and clock is not None:
        # A query timestamp cannot supply a missing source date for rejection proofs.
        current["_qualification_evaluation_day"] = day
    if "qualification_versions" in profile:
        current["qualification_versions"] = {r["id"]: r["version"] for r in records}
    return current


def reference_day(as_of):
    if isinstance(as_of, datetime):
        if as_of.utcoffset() is None:
            raise ValueError("판정 시각에는 시간대가 필요합니다.")
        return as_of.astimezone(KST).date().isoformat()
    return _date(as_of) if as_of is not None else datetime.now(KST).date().isoformat()


def effective_status(row, day):
    if (
        row.get("evidence_current") is False
        or ("evidence_fact" in row and row.get("evidence_current") is not True)
        or row["status"] in ("unknown", "withdrawn")
        or (_start(row) or "") > day
    ):
        return "unknown"
    if row.get("valid_until", day) < day:
        return "expired"
    return row["status"]


def _status(rows, day):
    active = [(r, effective_status(r, day)) for r in rows]
    definitive = [(r, s) for r, s in active if s in ("confirmed", "absent")]
    states = {s for _, s in definitive}
    if len(states) > 1:
        return "conflicting"
    observed = {}
    for row, status in definitive:
        if status == "confirmed":
            for k, v in row["details"].items():
                if k in observed and observed[k] != v:
                    return "conflicting"
                observed[k] = v
    if states:
        return states.pop()
    if active and all(s == "expired" for _, s in active):
        return "expired"
    return "unknown"


def qualification_match(records, kind, name, *, term=None, as_of=None):
    day = reference_day(as_of)
    rows = [
        r
        for r in records
        if r["kind"] == kind
        and _key(r["name"]) == _key(name)
        and (term is None or r["details"].get("term") == term)
    ]
    return {"status": _status(rows, day), "records": rows}


def record_views(rows, as_of=None, *, portfolio_facts=None):
    day = reference_day(as_of)
    records = [
        json.loads(row["fields"]) | {k: row[k] for k in ("id", "version", "updated_at")}
        for row in rows
    ]
    groups = {}
    for r in records:
        if "evidence_fact" in r and portfolio_facts is not None:
            proof = r["evidence_fact"]
            r["evidence_current"] = portfolio_facts.get(proof["id"]) == proof["version"]
        kind, details = r["kind"], r["details"]
        identity = (
            kind,
            "" if kind in _SCALAR else _key(r["name"]),
            details.get("term"),
            details.get("period"),
        )
        groups.setdefault(identity, []).append(r)
    for group in groups.values():
        collective = _status(group, day)
        for r in group:
            state = effective_status(r, day)
            r["effective_status"] = (
                collective
                if state in ("confirmed", "absent") and collective == "conflicting"
                else state
            )
    return records


def _profile_fragment(kind, row, day):
    details, name = row["details"], row["name"]
    if kind in {"gpa", "credits", "aid_bracket"}:
        value = {k: v for k, v in details.items() if k != "period"}
        return {
            "financial_context": {
                kind: {details["period"]: value} if "period" in details else value
            }
        }
    if kind == "certification":
        held = {"status": "held", "as_of": day}
        for key in ("grade", "acquired_on"):
            if key in details:
                held[key] = details[key]
        return {"eligibility_context": {"qualifications": {name.casefold(): held}}}
    if kind == "language_score":
        return {
            "eligibility_context": {
                kind: {name.casefold(): {k: details[k] for k in ("value", "scale")}}
            }
        }
    if kind == "declaration":
        context = (
            "financial_context"
            if name in ("multichild", "work_available")
            else "eligibility_context"
        )
        return {context: {name: details["value"]}}
    if kind == "academic_term":
        return {"eligibility_context": {kind: details["term"]}}
    if kind == "institution":
        return {"institution": name, "institution_id": details.get("institution_id")}
    if kind == "major":
        return {"major": name}
    target = "graduation_date" if kind == "expected_graduation" else kind
    return {target: details["value"]}


def qualification_condition(node, profile):
    """Return a decision about this particular leaf, or None if no new record applies."""
    from .eligibility import _legacy_condition

    records = profile.get("qualification_records", [])
    leaf, target = node["kind"], node["value"]
    kind = {
        "credential": "certification",
        "graduation_by": "expected_graduation",
        "institution_name": "institution",
        "prior_award": "scholarship",
        "prior_award_type": "scholarship",
    }.get(leaf, "declaration" if leaf in _DECLARATIONS else leaf)
    if kind not in KINDS or kind in ("award", "experience", "participation"):
        return None
    day = reference_day(
        node.get("as_of")
        or profile.get("_qualification_evaluation_day")
        or profile.get("qualification_as_of")
    )
    term = node.get("term")
    rows = [r for r in records if r["kind"] == kind and r["status"] != "withdrawn"]
    if (
        kind in ("training", "certification", "language_score", "declaration")
        or leaf == "prior_award"
    ):
        name = (
            node["test"] if kind == "language_score" else leaf if kind == "declaration" else target
        )
        rows = [r for r in rows if _key(r["name"]) == _key(name)]
    if kind in ("scholarship", "aid_bracket") and not term:
        return None
    if kind in ("gpa", "credits"):
        rows = [r for r in rows if r["details"].get("period") == node["period"]]
    if term:
        rows = [
            r
            for r in rows
            if r["details"].get("term") == term
            or (
                kind == "declaration"
                and isinstance(r["details"].get("value"), dict)
                and r["details"]["value"].get("term") == term
            )
        ]
    elif any("term" in r["details"] for r in rows):
        # A dated academic observation needs a matching term or explicit current validity.
        rows = [
            r
            for r in rows
            if "term" not in r["details"]
            or (r.get("valid_from", "9999") <= day <= r.get("valid_until", ""))
        ]
    if not rows:
        return None
    groups = {}
    for row in rows:
        groups.setdefault(
            _key(row["name"]) if kind in {"institution", "major", "scholarship"} else "", []
        ).append(row)
    results = set()
    for items in groups.values():
        if leaf == "prior_award_type" and not any(
            r["details"].get("category") == target for r in items
        ):
            continue
        status = _status(items, day)
        if status == "conflicting":
            return status
        if status in ("absent", "expired"):
            # An expired observation or a missing score does not prove the opposite of a
            # threshold. Explicit absence concerns a named course, credential, or receipt.
            negative = status == "absent" and kind in (
                "training",
                "certification",
                "scholarship",
                "language_score",
            )
            results.add("unmet" if negative and leaf != "prior_award_type" else "unknown")
            continue
        if status != "confirmed":
            results.add("unknown")
            continue
        for row in items:
            if effective_status(row, day) != "confirmed":
                continue
            if (
                node.get("as_of")
                and kind == "certification"
                and not _start(row)
                and day < row["updated_at"][:10]
            ):
                results.add("unknown")
            elif kind == "scholarship":
                results.add("met" if row["details"]["award_status"] == "received" else "unknown")
            elif kind == "training":
                results.add("met")
            elif kind == "language_score" and not row.get("valid_until"):
                results.add("unknown")
            else:
                results.add(_legacy_condition(node, _profile_fragment(kind, row, day)))
    if "met" in results and "unmet" in results:
        return "conflicting"
    if "met" in results:
        return "met"
    return "unmet" if results == {"unmet"} else "unknown"

"""Versioned, private progress for an identified requirement of one notice and application."""

import json
import re
from datetime import date, datetime

from .core import KST, ChironError, canonical_url, digest, identifier, now
from .qualification_access import principal

STATES = frozenset(
    {
        "not_started",
        "in_progress",
        "user_confirmed",
        "evidence_verified",
        "rejected",
        "expired",
        "requires_reverification",
    }
)

_LATEST = (
    "SELECT p.* FROM requirement_progress p WHERE user_id=? AND opportunity_id=? "
    "AND application_id=? AND version=(SELECT max(version) FROM requirement_progress "
    "WHERE (user_id,opportunity_id,application_id,requirement_id)="
    "(p.user_id,p.opportunity_id,p.application_id,p.requirement_id))"
)


def _day(value):
    if isinstance(value, datetime):
        if value.tzinfo is None:
            raise ValueError("기준 시각에 시간대를 지정하세요.")
        return value.astimezone(KST).date()
    if isinstance(value, date):
        return value
    if isinstance(value, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        return date.fromisoformat(value)
    raise ValueError("날짜는 YYYY-MM-DD 형식으로 입력하세요.")


def _scope(conn, owner, opportunity_id, source_revision, application_id):
    identifier(opportunity_id)
    if not isinstance(source_revision, str) or not re.fullmatch("[a-f0-9]{64}", source_revision):
        raise ValueError("현재 공고 원문의 버전 지문이 필요합니다.")
    if application_id is None:
        return ""
    row = conn.execute(
        "SELECT fields FROM copilot_applications WHERE user_id=? AND id=?",
        (owner, identifier(application_id)),
    ).fetchone()
    if row is None or json.loads(row["fields"]).get("opportunity_id") != opportunity_id:
        raise ChironError("APPLICATION_MISMATCH", "현재 계정과 공고에 연결된 지원서를 확인하세요.")
    return application_id


def _proof(conn, owner, fact_id, version, *, include_source=False):
    # The proof must remain a direct statement in the latest reviewed source revision.
    if not fact_id:
        return None
    columns = ",s.source,s.sha256,s.lines" if include_source else ""
    return conn.execute(
        "SELECT f.id,f.quote,f.locator,s.kind"
        + columns
        + " FROM portfolio_facts f JOIN portfolio_sources s "
        "ON (s.user_id,s.id,s.version)=(f.user_id,f.source_id,f.source_version) "
        "JOIN portfolio_fact_reviews r ON (r.user_id,r.fact_id)=(f.user_id,f.id) "
        "WHERE f.user_id=? AND f.id=? AND f.origin='extracted' AND f.field='statement' "
        "AND r.version=? AND r.status='user_confirmed' "
        "AND r.version=(SELECT max(version) FROM portfolio_fact_reviews "
        "WHERE user_id=f.user_id AND fact_id=f.id) "
        "AND s.version=(SELECT max(version) FROM portfolio_sources WHERE user_id=s.user_id AND id=s.id)",
        (owner, fact_id, version),
    ).fetchone()


def _proof_matches(fact, opportunity_id, official_url, requirement):
    """Recognize a bounded set of explicit statements on an opportunity-specific proof."""
    if not fact or fact["kind"] not in {"credentials", "award"}:
        return False
    if digest(fact["source"]) != fact["sha256"]:
        return False
    lines = json.loads(fact["lines"])
    if not any(
        row["locator"] == fact["locator"] and row["text"].strip() == fact["quote"] for row in lines
    ):
        return False
    # A multi-notice list or general certificate is insufficient. Require a single scope
    # or matching scopes on the source itself. Filenames and caller-supplied titles do not count.
    bindings = []
    for row in lines:
        label, sep, value = row["text"].strip().partition(":")
        if not sep:
            continue
        if label in {"공고 ID", "공고 식별자"}:
            bindings.append(value.strip() == opportunity_id)
        elif label in {"공고 URL", "공식 공고 URL"}:
            try:
                bindings.append(canonical_url(value.strip()) == canonical_url(official_url))
            except ValueError:
                return False
    if not bindings or not all(bindings):
        return False
    # An issued reference does not certify submission or selection. Both the issuer
    # and the confirmed event must be explicit; other wording remains for review.
    if any(
        re.search(r"취소|철회|거절|무효|조건부|추천 불가|발급 예정|발급 불가", row["text"])
        for row in lines
    ):
        return False
    labels = {
        "nomination": {
            "학과장": {"학과장 추천 상태: 추천 완료", "학과장 추천 결과: 추천 확정"},
            "학과": {"학과 추천 상태: 추천 완료", "학과 추천 결과: 추천 확정"},
        },
        "reference": {
            "학과장": {"학과장 추천서 발급 상태: 발급 완료"},
            "학과": {"학과 추천서 발급 상태: 발급 완료"},
            "지도교수": {"지도교수 추천서 발급 상태: 발급 완료"},
        },
    }.get(requirement["kind"], {})
    description = requirement.get("required_document") or requirement["description"]
    for issuer, allowed in labels.items():
        if issuer in description:
            # Conflicting or negated status lines for this issuer require a human review.
            statements = {
                r["text"].strip() for r in lines if issuer in r["text"] and "추천" in r["text"]
            }
            return fact["quote"] in allowed and statements <= allowed
    return False


def history_for_owner(conn, owner):
    """Read append-only metadata for the existing owner-authorized private export."""
    return [
        dict(row)
        for row in conn.execute(
            "SELECT opportunity_id,NULLIF(application_id,'') AS application_id,requirement_id,"
            "version,source_revision,state,valid_until,evidence_fact_id,evidence_fact_version,"
            "updated_at,opportunity_nomination FROM requirement_progress WHERE user_id=? "
            "ORDER BY opportunity_id,application_id,requirement_id,version",
            (owner,),
        )
    ]


class TrackingStore:
    def __init__(self, memory):
        self.memory = memory

    def current(self, token, opportunity_id, source_revision, *, application_id=None, as_of=None):
        with self.memory.db.transaction() as conn:
            owner = principal(conn, token)
            return self.current_for_owner(
                conn,
                owner,
                opportunity_id,
                source_revision,
                application_id=application_id,
                as_of=as_of,
            )

    def current_for_owner(
        self, conn, owner, opportunity_id, source_revision, *, application_id=None, as_of=None
    ):
        """Read within an already authenticated transaction, including a Copilot reassessment."""
        key = _scope(conn, owner, opportunity_id, source_revision, application_id)
        today = datetime.now(KST).date() if as_of is None else _day(as_of)
        scoped = {}
        if key:
            for row in conn.execute(
                _LATEST + " AND opportunity_nomination=1", (owner, opportunity_id, "")
            ):
                progress = self._view(conn, owner, row, source_revision, today)
                # The first application-specific edit must compare against its own empty
                # history, not overwrite the opportunity-level confirmation.
                scoped[row["requirement_id"]] = progress | {
                    "inherited_version": row["version"],
                    "version": 0,
                }
        scoped.update(
            {
                row["requirement_id"]: self._view(conn, owner, row, source_revision, today)
                for row in conn.execute(_LATEST, (owner, opportunity_id, key))
            }
        )
        return scoped

    @staticmethod
    def _view(conn, owner, row, source_revision, today):
        state, reason = row["state"], None
        if row["source_revision"] != source_revision:
            state, reason = "requires_reverification", "source_revision_changed"
        elif state == "evidence_verified" and not _proof(
            conn, owner, row["evidence_fact_id"], row["evidence_fact_version"]
        ):
            state, reason = "requires_reverification", "evidence_revision_changed"
        elif row["valid_until"] and today > _day(row["valid_until"]):
            state, reason = "expired", "validity_ended"
        return {
            "id": row["requirement_id"],
            "opportunity_id": row["opportunity_id"],
            "application_id": row["application_id"] or None,
            "version": row["version"],
            "source_revision": row["source_revision"],
            "state": state,
            "recorded_state": row["state"],
            "reason": reason,
            "valid_until": row["valid_until"],
            "evidence_fact_id": row["evidence_fact_id"],
            "evidence_fact_version": row["evidence_fact_version"],
            "updated_at": row["updated_at"],
        }

    def put(
        self,
        token,
        opportunity_id,
        source_revision,
        requirement_id,
        state,
        *,
        expected_version,
        confirmed=False,
        evidence_fact_id=None,
        evidence_fact_version=None,
        application_id=None,
        valid_until=None,
        requirement=None,
        official_url=None,
    ):
        """The service supplies the freshly extracted requirement and source revision."""
        if confirmed is not True:
            raise ChironError("CONFIRMATION_REQUIRED", "이 공고의 준비 상태를 직접 확인하세요.")
        identifier(requirement_id)
        if state not in STATES:
            raise ValueError("알 수 없는 준비 상태입니다.")
        if valid_until is not None:
            valid_until = _day(valid_until).isoformat()
        if state != "evidence_verified" and (
            evidence_fact_id is not None or evidence_fact_version is not None
        ):
            raise ValueError("증빙 확인 상태에서만 증빙 기록을 연결할 수 있습니다.")
        with self.memory.db.transaction(write=True) as conn:
            owner = principal(conn, token, write=True)
            key = _scope(conn, owner, opportunity_id, source_revision, application_id)
            if state == "evidence_verified":
                if (
                    not isinstance(requirement, dict)
                    or requirement.get("id") != requirement_id
                    or requirement.get("kind") not in {"nomination", "reference"}
                    or not isinstance(requirement.get("description"), str)
                    or not isinstance(evidence_fact_id, str)
                    or type(evidence_fact_version) is not int
                    or evidence_fact_version < 1
                ):
                    raise ChironError(
                        "EVIDENCE_REQUIRED", "현재 요건에 대응하는 확인된 증빙이 필요합니다."
                    )
                proof = _proof(
                    conn,
                    owner,
                    identifier(evidence_fact_id),
                    evidence_fact_version,
                    include_source=True,
                )
                if not _proof_matches(proof, opportunity_id, official_url, requirement):
                    raise ChironError(
                        "EVIDENCE_REQUIRED", "증빙에서 이 공고와 요건의 충족 사실을 확인하세요."
                    )
            row = conn.execute(
                _LATEST + " AND requirement_id=?", (owner, opportunity_id, key, requirement_id)
            ).fetchone()
            version = row["version"] if row else 0
            if type(expected_version) is not int or expected_version < 0:
                raise ValueError("현재 준비 기록의 버전을 지정하세요.")
            if expected_version != version:
                raise ChironError(
                    "VERSION_CONFLICT", "준비 기록이 바뀌었습니다. 현재 상태를 다시 확인하세요."
                )
            values = (source_revision, state, valid_until, evidence_fact_id, evidence_fact_version)
            fields = (
                "source_revision",
                "state",
                "valid_until",
                "evidence_fact_id",
                "evidence_fact_version",
            )
            opportunity_nomination = (
                not key
                and isinstance(requirement, dict)
                and requirement.get("id") == requirement_id
                and requirement.get("kind") == "nomination"
                and requirement.get("stage") == "eligibility"
                and requirement.get("mandatory") is True
            )
            if (
                row is None
                or values != tuple(row[f] for f in fields)
                or row["opportunity_nomination"] != opportunity_nomination
            ):
                stamp = now()
                conn.execute(
                    "INSERT OR IGNORE INTO applications(user_id,opportunity_id,status,updated_at) "
                    "VALUES(?,?,'interested',?)",
                    (owner, opportunity_id, stamp),
                )
                conn.execute(
                    "INSERT INTO requirement_progress VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                    (
                        owner,
                        opportunity_id,
                        key,
                        requirement_id,
                        version + 1,
                        *values,
                        stamp,
                        opportunity_nomination,
                    ),
                )
                conn.execute(
                    "UPDATE applications SET updated_at=?,version=version+1 WHERE user_id=? AND opportunity_id=?",
                    (stamp, owner, opportunity_id),
                )
                row = conn.execute(
                    _LATEST + " AND requirement_id=?", (owner, opportunity_id, key, requirement_id)
                ).fetchone()
            return self._view(conn, owner, row, source_revision, datetime.now(KST).date())

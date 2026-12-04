"""Owner-local originals, located statements and explicit reviews for a reusable portfolio."""

import json
import re
import unicodedata
from collections import defaultdict
from pathlib import Path

from .career_documents import _held_credentials, _individual_statement
from .career_memory import CareerMemory
from .collectors.attachments import parse_attachment
from .core import ChironError, cleaned, digest, identifier, json_text, now, public_url
from .local_memory import _read_regular

KINDS = frozenset(
    {
        "resume",
        "cover_letter",
        "job_description",
        "experience_description",
        "career_description",
        "portfolio",
        "project_report",
        "award",
        "credentials",
        "activity",
        "public_link",
    }
)
_LABELS = {
    "이름": "name",
    "성명": "name",
    "지원자명": "name",
    "이메일": "email",
    "전자우편": "email",
    "전화번호": "phone",
    "연락처": "phone",
    "프로젝트": "project",
    "프로젝트명": "project",
    "경험명": "title",
    "활동명": "title",
    "역할": "role",
    "담당 역할": "role",
    "상황": "context",
    "과제": "task",
    "행동": "action",
    "수행 내용": "action",
    "개인 기여": "action",
    "개인 성과": "individual_result",
    "팀 성과": "team_result",
    "기간": "period",
    "활동 기간": "period",
    "역량": "competencies",
    "기술": "competencies",
    "수상": "award",
    "보유 자격증": "certifications",
    "자격증": "certifications",
    "공개 링크": "public_link",
    "추론 역량": "inferred_competencies",
}
_FIELDS = frozenset(_LABELS.values()) | {"statement"}
_IDENTITY = {"name", "phone", "email"}
_SINGLE_VALUE = {"individual_result", "team_result", "period"}
_MAX_ORIGINAL = 32 * 1024 * 1024
_REVIEW_EXTRACTION = {
    "ATTACHMENT_LIMIT",
    "ATTACHMENT_OCR_REQUIRED",
    "ATTACHMENT_NO_TEXT",
    "ATTACHMENT_LOCKED",
    "ATTACHMENT_UNSUPPORTED",
    "ATTACHMENT_DEPENDENCY_VERSION",
    "ATTACHMENT_ISOLATION_UNAVAILABLE",
}
_SOURCE_META = (
    "id,version,name,kind,format,sha256,imported_at,extraction_issue,length(source) AS size_bytes"
)
_FACT_QUERY = (
    "SELECT f.id,f.source_id,f.source_version,f.subject,f.field,f.locator,f.quote,f.value,f.origin,"
    "r.version,r.status,r.reviewed_at FROM portfolio_facts f JOIN portfolio_fact_reviews r "
    "ON (f.user_id,f.id)=(r.user_id,r.fact_id) WHERE f.user_id=? "
    "AND r.version=(SELECT max(version) FROM portfolio_fact_reviews "
    "WHERE user_id=f.user_id AND fact_id=f.id)"
)


def _key(value):
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())


def _expect(expected, actual):
    if type(expected) is not int or expected < 0:
        raise ValueError("Supply a non-negative expected revision")
    if expected != actual:
        raise ChironError("VERSION_CONFLICT", "Read the current portfolio revision first")


def _line_fields(text):
    """Map only explicit labels; a free-form line stays a statement for human classification."""
    heading = re.fullmatch(r"#{1,6}\s+(.+)", text.strip())
    if heading:
        return "title", heading[1].strip()
    label, sep, value = re.sub(r"^[-*]\s+", "", text.strip()).partition(":")
    if sep and value.strip():
        label = label.strip()
        if field := _LABELS.get(label, label if label in _FIELDS else None):
            return field, value.strip()
    return "statement", text.strip()


def _fact_args(subject, field, line, quote, origin):
    subject = cleaned(subject, 200)
    quote = cleaned(quote, 2000)
    if field not in _FIELDS or origin not in {"extracted", "inferred"}:
        raise ValueError("Unknown portfolio field or origin")
    if field == "inferred_competencies" and origin != "inferred":
        raise ValueError("Inferred competencies must be identified as inferences")
    # Require the complete located statement. A substring can reverse a negation,
    # crop a number, or switch a team outcome into an individual achievement.
    original = line.strip()
    labelled_field, value = _line_fields(original)
    if quote not in (original, value):
        raise ValueError("Use the full located statement or its complete labelled value")
    if labelled_field != "statement" and labelled_field != field:
        raise ValueError("The source labels this statement as a different field")
    if field in {"individual_result", "action"} and not _individual_statement(value, value):
        raise ValueError("Individual attribution needs an individual statement")
    if field == "certifications":
        names = [item.strip() for item in re.split(r"[,·;]", value)]
        if not _held_credentials(names, original):
            raise ValueError("Credential ownership needs an explicit acquisition or held list")
    if field == "email" and not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", value):
        raise ValueError("Expected an email address")
    if field == "phone" and not (
        re.fullmatch(r"[+\d(). -]+", value) and 6 <= len(re.sub(r"\D", "", value)) <= 15
    ):
        raise ValueError("Expected a phone number")
    if field == "public_link":
        public_url(value, https_only=True)
    return subject, field, original, value, origin


def _insert_fact(conn, owner, sid, ver, locator, fields):
    subject, field, quote, value, origin = fields
    fid = "pf-" + digest(json_text([sid, ver, subject, field, locator, quote, origin]))[:32]
    inserted = conn.execute(
        "INSERT OR IGNORE INTO portfolio_facts VALUES (?,?,?,?,?,?,?,?,?,?)",
        (owner, fid, sid, ver, subject, field, locator, quote, value, origin),
    )
    if inserted.rowcount:
        conn.execute(
            "INSERT INTO portfolio_fact_reviews VALUES (?,?,1,'proposed',?)", (owner, fid, now())
        )
    return fid


def _get_fact(conn, owner, fid):
    row = conn.execute(_FACT_QUERY + " AND f.id=?", (owner, fid)).fetchone()
    if row is None:
        raise ChironError("NOT_FOUND", "Portfolio fact not found")
    return dict(row)


class MasterPortfolio:
    """File import, review and retrieval are private, local owner actions."""

    def __init__(self, memory: CareerMemory):
        self.memory = memory

    def import_file(self, token, path: Path, *, kind, source_id=None, expected_version=0):
        with self.memory.db.transaction() as conn:
            self.memory._actor(conn, token, admin=True)
        path = Path(path)
        data = _read_regular(path, _MAX_ORIGINAL)
        fmt = path.suffix.lower()
        if fmt not in {".txt", ".md", ".docx", ".pdf", ".hwpx", ".xlsx"}:
            raise ValueError("Unsupported portfolio file extension")
        issue = None
        try:
            parsed = parse_attachment(
                data, filename=path.name, content_type="text/plain" if fmt == ".md" else ""
            )
            if parsed.format != ({".txt": "text", ".md": "text"}.get(fmt, fmt[1:])):
                raise ValueError("Source extension does not match the extracted format")
            lines = [
                {
                    "locator": row.locator,
                    "text": row.raw_text or row.text,
                    **({"heading_level": row.heading_level} if row.heading_level else {}),
                }
                for row in parsed.lines
            ]
        except ChironError as error:
            if error.code not in _REVIEW_EXTRACTION:
                raise
            issue, lines = error.code, []
        return self._store(
            token,
            path.name,
            kind,
            fmt[1:],
            data,
            lines,
            source_id,
            expected_version,
            extraction_issue=issue,
        )

    def import_link(self, token, url, *, kind="public_link", source_id=None, expected_version=0):
        public_url(url, https_only=True)
        lines = [{"locator": "link", "text": url}]
        return self._store(
            token,
            "link-" + digest(url)[:16],
            kind,
            "url",
            url.encode(),
            lines,
            source_id,
            expected_version,
        )

    def _store(
        self,
        token,
        name,
        kind,
        fmt,
        data,
        lines,
        source_id,
        expected_version,
        extraction_issue=None,
    ):
        if kind not in KINDS:
            raise ValueError("Unknown portfolio source kind")
        source_id = identifier(source_id if source_id is not None else "ps-" + digest(name)[:32])
        sha = digest(data)
        with self.memory.db.transaction(write=True) as conn:
            owner = self.memory._actor(conn, token, admin=True)
            row = conn.execute(
                f"SELECT {_SOURCE_META},lines FROM portfolio_sources WHERE user_id=? "
                "AND id=? ORDER BY version DESC LIMIT 1",
                (owner, source_id),
            ).fetchone()
            if (
                row
                and (row["name"], row["kind"], row["sha256"]) == (name, kind, sha)
                and (row["extraction_issue"] is None or row["extraction_issue"] == extraction_issue)
            ):
                return dict(row) | {"lines": json.loads(row["lines"])}
            previous = row["version"] if row else 0
            _expect(expected_version, previous)
            version = previous + 1
            moment = now()
            conn.execute(
                "INSERT INTO portfolio_sources VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (
                    owner,
                    source_id,
                    version,
                    name,
                    kind,
                    fmt,
                    sha,
                    data,
                    json_text(lines),
                    moment,
                    extraction_issue,
                ),
            )
            subject = Path(name).stem[:200] or "document"
            has_heading = False
            for line in lines:
                field, value = _line_fields(line["text"])
                if field == "statement" and line.get("heading_level"):
                    field = "title"
                if (field == "title" or (field == "project" and not has_heading)) and len(
                    value
                ) <= 200:
                    subject = value
                    has_heading = field == "title"
                if fmt == "url":
                    field = "public_link"
                origin = "inferred" if field == "inferred_competencies" else "extracted"
                try:
                    fields = _fact_args(subject, field, line["text"], line["text"], origin)
                except ValueError:
                    # Keep the original line even when it cannot support a typed claim.
                    continue
                _insert_fact(conn, owner, source_id, version, line["locator"], fields)
            return {
                "id": source_id,
                "version": version,
                "name": name,
                "kind": kind,
                "format": fmt,
                "sha256": sha,
                "size_bytes": len(data),
                "imported_at": moment,
                "lines": lines,
                "extraction_issue": extraction_issue,
            }

    def source(self, token, source_id, version=None, *, original=False):
        """Retrieve located lines, or the unmodified original bytes of a specified revision."""
        with self.memory.db.transaction() as conn:
            owner = self.memory._actor(conn, token, admin=True)
            cols = "source,sha256" if original else _SOURCE_META + ",lines"
            query = f"SELECT {cols} FROM portfolio_sources WHERE user_id=? AND id=?"
            params = [owner, identifier(source_id)]
            if version is not None:
                if type(version) is not int or version < 1:
                    raise ValueError("Invalid source version")
                query += " AND version=?"
                params.append(version)
            row = conn.execute(query + " ORDER BY version DESC LIMIT 1", params).fetchone()
            if row is None:
                raise ChironError("NOT_FOUND", "Portfolio source not found")
            if original:
                if digest(row["source"]) != row["sha256"]:
                    raise ChironError(
                        "SOURCE_INTEGRITY", "Portfolio original differs from its import digest"
                    )
                return row["source"]
            return dict(row) | {"lines": json.loads(row["lines"])}

    def propose_fact(
        self,
        token,
        source_id,
        source_version,
        *,
        subject,
        field,
        locator,
        quote,
        origin="extracted",
    ):
        with self.memory.db.transaction(write=True) as conn:
            owner = self.memory._actor(conn, token, admin=True)
            row = conn.execute(
                "SELECT version,lines FROM portfolio_sources WHERE user_id=? "
                "AND id=? ORDER BY version DESC LIMIT 1",
                (owner, identifier(source_id)),
            ).fetchone()
            if row is None:
                raise ChironError("NOT_FOUND", "Portfolio source not found")
            _expect(source_version, row["version"])
            lines = [line for line in json.loads(row["lines"]) if line["locator"] == locator]
            if len(lines) != 1:
                raise ValueError("Unrecognized or ambiguous source locator")
            fields = _fact_args(subject, field, lines[0]["text"], quote, origin)
            fid = _insert_fact(conn, owner, source_id, source_version, locator, fields)
            return _get_fact(conn, owner, fid)

    def review_fact(self, token, fact_id, *, status, expected_version):
        if status not in {"user_confirmed", "revoked"}:
            raise ValueError("Review must confirm or revoke a specific fact")
        with self.memory.db.transaction(write=True) as conn:
            owner = self.memory._actor(conn, token, admin=True)
            fact = _get_fact(conn, owner, identifier(fact_id))
            _expect(expected_version, fact["version"])
            if status == "user_confirmed":
                latest = conn.execute(
                    "SELECT max(version) FROM portfolio_sources WHERE user_id=? AND id=?",
                    (owner, fact["source_id"]),
                ).fetchone()[0]
                if fact["source_version"] != latest or fact["origin"] == "inferred":
                    raise ChironError(
                        "REVIEW_REQUIRED", "Review the current source's direct evidence"
                    )
            if fact["status"] != status:
                conn.execute(
                    "INSERT INTO portfolio_fact_reviews VALUES (?,?,?,?,?)",
                    (owner, fact_id, fact["version"] + 1, status, now()),
                )
            return _get_fact(conn, owner, fact_id)

    def fact_history(self, token, fact_id):
        with self.memory.db.transaction() as conn:
            owner = self.memory._actor(conn, token, admin=True)
            fact = _get_fact(conn, owner, identifier(fact_id))
            fact["reviews"] = [
                dict(row)
                for row in conn.execute(
                    "SELECT version,status,reviewed_at FROM portfolio_fact_reviews "
                    "WHERE user_id=? AND fact_id=? ORDER BY version",
                    (owner, fact_id),
                )
            ]
            return fact

    def inventory(self, token):
        with self.memory.db.transaction() as conn:
            return self.inventory_for_owner(conn, self.memory._actor(conn, token, admin=True))

    def inventory_for_owner(self, conn, owner):
        """Use an existing owner-authorized transaction when taking a workflow snapshot."""
        sources = [
            dict(row)
            for row in conn.execute(
                f"SELECT {_SOURCE_META} FROM portfolio_sources s WHERE user_id=? AND version=("
                "SELECT max(version) FROM portfolio_sources WHERE user_id=s.user_id AND id=s.id) "
                "ORDER BY id",
                (owner,),
            )
        ]
        facts = [
            dict(row)
            for row in conn.execute(
                _FACT_QUERY + " AND f.source_version=(SELECT max(version) FROM portfolio_sources "
                "WHERE user_id=f.user_id AND id=f.source_id) ORDER BY f.source_id,f.rowid",
                (owner,),
            )
        ]
        legacy = self.memory._experiences(conn, owner)
        legacy_experiences = []
        for exp in legacy:
            if exp["status"] != "user_confirmed":
                continue
            link = self.memory._material_links(conn, owner, [exp])[0]
            fact_ids = []
            for field in ("title", *link["facts"]):
                entry = link["facts"].get(field, {})
                fid = f"{exp['id']}@{exp['version']}:{field}"
                source = link.get("source_document", {})
                facts.append(
                    {
                        "id": fid,
                        "version": exp["version"],
                        "subject": exp["title"],
                        "field": field,
                        "value": exp[field],
                        "status": exp["status"],
                        "origin": "career_memory",
                        "usable": True,
                        "source_id": source.get("id", exp["id"]),
                        "source_version": source.get("version", exp["version"]),
                        "quote": entry.get("source_span", {}).get("quote", exp[field]),
                        "locator": entry.get("source_span") or field,
                    }
                )
                fact_ids.append(fid)
            legacy_experiences.append(exp | {"fact_ids": fact_ids})
        experiences, duplicates, conflicts = _assess(facts)
        by_id = {fact["id"]: fact for fact in facts}
        for exp in legacy_experiences:
            selected = dict(exp)
            selected["fact_ids"] = [fid for fid in exp["fact_ids"] if by_id[fid]["usable"]]
            for fid in exp["fact_ids"]:
                if not by_id[fid]["usable"]:
                    selected.pop(by_id[fid]["field"], None)
            experiences.append(selected)
        return {
            "sources": sources,
            "facts": facts,
            "experiences": experiences,
            "duplicates": duplicates,
            "conflicts": conflicts,
        }


def _assess(facts):
    subjects = defaultdict(set)
    claims = defaultdict(list)
    for fact in facts:
        fact["usable"] = fact["status"] == "user_confirmed" and fact["origin"] != "inferred"
        if fact["status"] != "revoked" and fact["origin"] != "inferred":
            subject = _key(fact["subject"])
            subjects[subject].add(fact["source_id"])
            if fact["field"] in _IDENTITY:
                claims[None, fact["field"]].append(fact)
            elif fact["field"] in _SINGLE_VALUE:
                claims[subject, fact["field"]].append(fact)
    conflicts = []
    for (subject, field), items in claims.items():
        if len({_key(item["value"]) for item in items}) > 1:
            conflicts.append(
                {
                    "subject": items[0]["subject"] if subject is not None else "applicant",
                    "field": field,
                    "fact_ids": [item["id"] for item in items],
                }
            )
            for item in items:
                item["usable"] = False
    duplicates = [
        {"subject": name, "source_ids": sorted(sources)}
        for name, sources in subjects.items()
        if len(sources) > 1
    ]
    # Separate differently-named documents can describe the same individual action.
    # Flag equal located actions for review; leave their source evidence independent.
    actions = defaultdict(dict)
    for fact in facts:
        if (
            fact["field"] == "action"
            and fact["status"] != "revoked"
            and fact["origin"] != "inferred"
        ):
            actions[_key(fact["value"])][fact["source_id"]] = fact["subject"]
    for owners in actions.values():
        if len(owners) > 1 and len({_key(subject) for subject in owners.values()}) > 1:
            duplicates.append(
                {
                    "subject": next(iter(owners.values())),
                    "source_ids": sorted(owners),
                    "basis": "same_action",
                    "subjects": sorted(set(owners.values())),
                }
            )
    grouped = defaultdict(list)
    for fact in facts:
        if (
            fact["usable"]
            and fact["origin"] != "career_memory"
            and fact["field"] not in (_IDENTITY | {"statement"})
        ):
            grouped[fact["source_id"], _key(fact["subject"])].append(fact)
    experiences = []
    for (sid, name), items in grouped.items():
        by_field = defaultdict(list)
        for fact in items:
            if fact["value"] not in by_field[fact["field"]]:
                by_field[fact["field"]].append(fact["value"])
        titles = by_field.get("title") or by_field.get("project")
        if not by_field.get("action") or not titles:
            continue
        eid = "px-" + digest(json_text([sid, name]))[:24]
        revision = digest(json_text(sorted((i["id"], i["version"]) for i in items)))
        exp = {
            "id": eid,
            "version": int(revision[:13], 16),
            "status": "user_confirmed",
            "evidence_ref": f"portfolio:{sid}@{items[0]['source_version']}",
            "title": titles[0],
            "fact_ids": [i["id"] for i in items],
        }
        for field in (
            "project",
            "role",
            "context",
            "task",
            "action",
            "individual_result",
            "team_result",
            "period",
            "competencies",
            "award",
            "certifications",
            "public_link",
        ):
            if field in by_field:
                exp[field] = (
                    by_field[field]
                    if field in {"competencies", "certifications"}
                    else "\n".join(by_field[field])
                )
        experiences.append(exp)
    return experiences, duplicates, conflicts

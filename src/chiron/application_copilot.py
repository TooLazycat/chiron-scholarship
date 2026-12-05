"""Owner-local application preparation. Each transition checks current evidence under a write lock."""

import hashlib
import json
import re
from pathlib import Path

from .career_matching import match_experiences, rank_experiences
from .core import (
    ChironError,
    canonical_url,
    cleaned,
    digest,
    identifier,
    json_text,
    now,
    public_url,
)
from .job_application import analyze_job, analyze_opportunity, eligibility_for_job
from .job_intake import resolve_notice_input
from .local_memory import _read_regular, _write_new
from .master_portfolio import MasterPortfolio
from .qualification_access import principal
from .qualification_service import readiness_in_transaction
from .scheduler import schedule

STATES = (
    "DISCOVERED",
    "ELIGIBILITY_REVIEW",
    "REQUIREMENTS_ANALYZED",
    "MATERIALS_SELECTED",
    "DOCUMENTS_GENERATED",
    "VERIFICATION_REQUIRED",
    "DOCUMENTS_VERIFIED",
    "FORM_FILLED",
    "READY_FOR_USER_SUBMISSION",
    "SUBMITTED_CONFIRMED",
)


def _snapshot(item):
    if not item:
        return None
    # Re-observing the same facts must not invalidate approved documents.
    evidence = {
        k: {f: v for f, v in value.items() if f != "observed_at"}
        for k, value in item["evidence"].items()
    }
    return digest(
        json_text(
            [
                item["official_url"],
                item["freshness"]["data_origin"],
                item["title"],
                item["questions"],
                item["requirements"],
                item["requirements_complete"],
                evidence,
            ]
        )
    )


def _source(text, url, form, item):
    return {
        "notice_text": cleaned(text, 1_000_000, required=item is None),
        "source_url": url or (item and item["official_url"]),
        "form_text": cleaned(form, 1_000_000, required=False),
        "notice_revision": _snapshot(item),
    }


def _need(condition, message):
    if not condition:
        raise ChironError("COPILOT_REVIEW", message)


def _used_experiences(data, inventory):
    selected = {row.get("experience_id") for row in [*data["assignments"], *data["role_matches"]]}
    return [exp for exp in inventory["experiences"] if exp["id"] in selected]


def _dependency_hash(data, inventory):
    used = _used_experiences(data, inventory)
    extra = set(data.get("profile_fact_ids", []))
    extra.update(data.get("mapped_fact_ids", []))
    profile = [fact for fact in inventory["facts"] if fact["id"] in extra]
    return digest(json_text([used, profile]))


def _selection_pool(inventory):
    return digest(json_text([(f["id"], f["version"]) for f in inventory["facts"] if f["usable"]]))


def _certificate_evidence(inventory):
    return [f for f in inventory["facts"] if f.get("usable") and f["field"] == "certifications"]


def _packet_decision(data, readiness):
    legacy = data.get("eligibility", {}).get("status")
    if not readiness:
        return legacy
    if readiness["status"] != "ELIGIBLE":
        return "INELIGIBLE" if readiness["status"] == "INELIGIBLE" else "NEEDS_VERIFICATION"
    # An official notice assessment cannot clear additional local form or intake gaps.
    job = data.get("job", {})
    extra = job.get("input_requirements", {})
    if (
        legacy == "NEEDS_VERIFICATION"
        and not job.get("review")
        and not data.get("notice_capture", {}).get("review")
        and not extra.get("required")
        and not extra.get("excluded")
        and data.get("eligibility", {}).get("opportunity_decision") == "NEEDS_VERIFICATION"
    ):
        return "ELIGIBLE"
    return legacy


class ApplicationCopilot:
    def __init__(self, chiron, token):
        self.chiron = chiron
        self.memory = chiron.memory
        self.portfolio = MasterPortfolio(self.memory)
        self.token = token

    def _owner(self, conn):
        if not isinstance(self.token, str):
            raise ChironError("ACCESS_DENIED", "A local owner credential is required")
        return self.memory._actor(conn, self.token, admin=True)

    def _read(self, conn, owner, key):
        row = conn.execute(
            "SELECT * FROM copilot_applications WHERE user_id=? AND id=?", (owner, identifier(key))
        ).fetchone()
        if row is None:
            raise ChironError("NOT_FOUND", "Application workspace not found")
        data = json.loads(row["fields"]) | {
            "id": row["id"],
            "version": row["version"],
            "state": row["state"],
        }

        if "readiness_basis" in data:
            try:
                principal(conn, self.token)
            except ChironError as exc:
                if exc.code != "ACCESS_DENIED":
                    raise
                data["qualification_access_required"] = True
        return data

    def _item(self, data):
        return (
            self.chiron.public.get(data["opportunity_id"]) if data.get("opportunity_id") else None
        )

    @staticmethod
    def _save(conn, owner, data, state):
        key, version = data["id"], data["version"] + 1
        fields = {k: v for k, v in data.items() if k not in {"id", "version", "state"}}
        stamp = now()
        conn.execute(
            "INSERT INTO copilot_applications VALUES(?,?,?,?,?,?) "
            "ON CONFLICT(user_id,id) DO UPDATE SET version=excluded.version, "
            "state=excluded.state, updated_at=excluded.updated_at, fields=excluded.fields",
            (owner, key, version, state, stamp, json_text(fields)),
        )
        conn.execute(
            "INSERT INTO copilot_events VALUES(?,?,?,?,?)", (owner, key, version, state, stamp)
        )
        data.update(state=state, version=version)
        return data

    def start(
        self,
        key,
        notice_text="",
        *,
        source_url=None,
        form_text="",
        opportunity_id=None,
        synthetic=False,
        workflow_template=None,
    ):
        if not isinstance(key, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,95}", key):
            raise ValueError("Use letters, numbers, hyphen or underscore for an application ID")

        def available(conn, owner):
            _need(
                not conn.execute(
                    "SELECT 1 FROM copilot_applications WHERE user_id=? AND id=?", (owner, key)
                ).fetchone(),
                "Choose a new application ID or resume the existing one",
            )

        with self.memory.db.transaction() as conn:
            available(conn, self._owner(conn))
        item, text, url, capture = resolve_notice_input(
            self.chiron.public, notice_text, source_url, opportunity_id, synthetic
        )
        with self.memory.db.transaction(write=True) as conn:
            owner = self._owner(conn)
            available(conn, owner)
            data = {"id": key, "version": 0, "opportunity_id": item["id"] if item else None}
            data.update(_source(text, url, form_text, item))
            if workflow_template is not None:
                from .application_render import document_style

                data["workflow_template"] = document_style(workflow_template)
            if capture:
                data["notice_capture"] = capture
            data["synthetic"] = bool(synthetic or (item and item["modes"] == ["fixture"]))
            return self._save(conn, owner, data, "DISCOVERED")

    def update_notice(
        self, key, notice_text="", *, source_url=None, form_text="", expected_version=None
    ):
        with self.memory.db.transaction() as conn:
            previous = self._read(conn, self._owner(conn), key)
            self._editable(previous, expected_version)
        selected_url = source_url or previous["source_url"]
        if (
            source_url
            and previous["source_url"]
            and canonical_url(source_url) != canonical_url(previous["source_url"])
        ):
            raise ChironError(
                "NOTICE_IDENTITY_MISMATCH", "Use a new application for another notice"
            )
        item, text, url, capture = resolve_notice_input(
            self.chiron.public,
            notice_text,
            selected_url,
            previous["opportunity_id"],
            previous["synthetic"],
        )
        with self.memory.db.transaction(write=True) as conn:
            owner = self._owner(conn)
            current = self._read(conn, owner, key)
            self._editable(current, previous["version"])
            data = {k: current[k] for k in ("id", "version", "synthetic")}
            if "workflow_template" in current:
                data["workflow_template"] = current["workflow_template"]
            data["opportunity_id"] = item["id"] if item else None
            if item and item["modes"] == ["fixture"]:
                data["synthetic"] = True
            data.update(_source(text, url, form_text, item))
            if capture:
                data["notice_capture"] = capture
            return self._save(conn, owner, data, "ELIGIBILITY_REVIEW")

    @staticmethod
    def _editable(data, expected):
        if data.get("qualification_access_required"):
            raise ChironError(
                "ACCESS_DENIED", "이 지원서의 자격 검토를 이어가려면 자격 조회 권한이 필요합니다."
            )
        _need(data["state"] != "SUBMITTED_CONFIRMED", "Submitted record is closed")
        if expected is not None and data["version"] != expected:
            raise ChironError("VERSION_CONFLICT", "The application has changed; read it again")

    def _readiness(self, conn, owner, data):
        if not data.get("opportunity_id") or "job" not in data:
            return None
        try:
            principal(conn, self.token)
        except ChironError as exc:
            if exc.code != "ACCESS_DENIED":
                raise
            return None
        item = self._item(data)
        return readiness_in_transaction(self.memory, conn, owner, item, application_id=data["id"])

    def _current(self, conn, owner, data, inv):
        issues = (
            ["qualification_access_required"] if data.get("qualification_access_required") else []
        )
        readiness = self._readiness(conn, owner, data)
        if (
            readiness is not None
            and "readiness_basis" in data
            and digest(json_text(readiness)) != data["readiness_basis"]
        ):
            issues.append("qualification_changed")
        if (
            data["state"] in {"DOCUMENTS_VERIFIED", "FORM_FILLED", "READY_FOR_USER_SUBMISSION"}
            and _packet_decision(data, readiness) != "ELIGIBLE"
        ):
            issues.append("eligibility_requires_review")
        if _snapshot(self._item(data)) != data["notice_revision"]:
            issues.append("opportunity_changed")
        profile = self.memory._current_profile(conn, owner)
        if (
            data.get("profile_version", 0) != (profile["version"] if profile else 0)
            and "job" in data
        ):
            issues.append("profile_changed")
        if "job" in data and "profile_changed" not in issues:
            context = self.memory._eligibility_row(conn, owner)
            if (context["version"] if context else 0) != data.get("eligibility_context_version", 0):
                issues.append("profile_changed")
        if (
            "profile_changed" not in issues
            and "certificate_basis" in data
            and digest(json_text(_certificate_evidence(inv))) != data["certificate_basis"]
        ):
            issues.append("profile_changed")
        if "dependencies" in data and _dependency_hash(data, inv) != data["dependencies"]:
            issues.append("portfolio_changed")
        elif (
            "selection_pool" in data
            and (not data.get("packet") or data["packet"]["issues"])
            and data["selection_pool"] != _selection_pool(inv)
        ):
            # A newly confirmed fact can resolve a missing experience or identity field.
            issues.append("portfolio_changed")
        packet = data.get("packet")
        if packet and not issues:
            root = self.chiron.data_dir.resolve() / "application-packets" / owner / data["id"]
            directory = Path(packet["directory"])
            if (
                root.resolve() != root
                or directory.resolve() != directory
                or directory.parent.parent != root
                or directory.name != "documents"
                or not re.fullmatch(r"v[0-9]{6}", directory.parent.name)
            ):
                return [*issues, "artifact_location_changed"]
            if "manifest_sha256" in packet:
                try:
                    manifest_hash = digest(_read_regular(directory / "manifest.json", 2_000_000))
                except (ChironError, OSError):
                    manifest_hash = None
                if manifest_hash != packet["manifest_sha256"]:
                    issues.append("artifact_changed")
                    return issues
            for f in packet["files"]:
                path = Path(f["path"])
                if (
                    path.parent != directory
                    or path.name != f"{f['kind']}.{f['format']}"
                    or not path.is_file()
                    or path.is_symlink()
                    or path.stat().st_size != f["size_bytes"]
                ):
                    issues.append("artifact_changed")
                    break
                with path.open("rb") as stream:
                    if hashlib.file_digest(stream, "sha256").hexdigest() != f["sha256"]:
                        issues.append("artifact_changed")
                        break
        return issues

    def status(self, key):
        with self.memory.db.transaction() as conn:
            owner = self._owner(conn)
            data = self._read(conn, owner, key)
            history = [
                dict(row)
                for row in conn.execute(
                    "SELECT version,state,updated_at FROM "
                    "copilot_events WHERE user_id=? AND application_id=? ORDER BY version",
                    (owner, key),
                )
            ]
            issues = self._current(
                conn, owner, data, self.portfolio.inventory_for_owner(conn, owner)
            )
            return data | {
                "recorded_state": data["state"],
                "history": history,
                "readiness": self._readiness(conn, owner, data),
                "stale_reasons": issues,
                "state": "VERIFICATION_REQUIRED"
                if issues and data["state"] != "SUBMITTED_CONFIRMED"
                else data["state"],
            }

    def analyze(self, key, *, expected_version=None):
        with self.memory.db.transaction(write=True) as conn:
            owner = self._owner(conn)
            old = self._read(conn, owner, key)
            self._editable(old, expected_version)
            data = {
                k: old[k]
                for k in (
                    "id",
                    "version",
                    "notice_text",
                    "source_url",
                    "form_text",
                    "opportunity_id",
                    "notice_revision",
                    "synthetic",
                )
            }
            if "workflow_template" in old:
                data["workflow_template"] = old["workflow_template"]
            if old.get("notice_capture"):
                data["notice_capture"] = old["notice_capture"]
            item = self._item(data)
            _need(_snapshot(item) == data["notice_revision"], "Refresh the corrected notice first")
            if old["state"] != "ELIGIBILITY_REVIEW":
                self._save(conn, owner, data, "ELIGIBILITY_REVIEW")
            options = {"source_url": data["source_url"], "form_text": data["form_text"]}
            job = (
                analyze_opportunity(item, data["notice_text"], **options)
                if item
                else analyze_job(data["notice_text"], **options)
            )
            capture_issues = data.get("notice_capture", {}).get("review", [])
            job["review"] = sorted(set(job["review"]).union(capture_issues))
            credentials = _certificate_evidence(self.portfolio.inventory_for_owner(conn, owner))
            profile_data = self.memory._owner_decision_profile(
                conn, owner, include_sensitive=True, include_qualifications=False
            )
            certificates = list(profile_data.get("certifications", []))
            for fact in credentials:
                values = (
                    fact["value"]
                    if isinstance(fact["value"], list)
                    else re.split(r"[,;]", fact["value"])
                )
                certificates.extend(v.strip() for v in values if v.strip())
            if certificates:
                profile_data["certifications"] = list(dict.fromkeys(certificates))
            verdict = eligibility_for_job(job, profile_data, opportunity=item)
            if capture_issues:
                verdict.update(status="NEEDS_VERIFICATION", unresolved_source=True)
            data.update(
                certificate_basis=digest(json_text(credentials)),
                job=job,
                profile_version=profile_data.get("version", 0),
                eligibility_context_version=profile_data.get("eligibility_context_version", 0),
                eligibility=verdict,
            )
            if item:
                readiness = self._readiness(conn, owner, data)
                if readiness is not None:
                    data["readiness_basis"] = digest(json_text(readiness))
                data["schedule"] = schedule(item, self.memory._application(conn, owner, item["id"]))
            return self._save(conn, owner, data, "REQUIREMENTS_ANALYZED")

    def select(self, key, *, expected_version=None):
        with self.memory.db.transaction(write=True) as conn:
            owner = self._owner(conn)
            data = self._read(conn, owner, key)
            self._editable(data, expected_version)
            _need("job" in data, "Analyze the notice first")
            inv = self.portfolio.inventory_for_owner(conn, owner)
            old_issues = self._current(conn, owner, data, inv)
            _need(
                not {"profile_changed", "opportunity_changed"}.intersection(old_issues),
                "Re-analyze the updated requirements",
            )
            data.update(
                assignments=match_experiences(data["job"], inv["experiences"]),
                role_matches=rank_experiences(data["job"], inv["experiences"])[:5],
            )
            for name in (
                "packet",
                "polish",
                "polish_parent",
                "form",
                "template",
                "mapped_fact_ids",
                "eligibility_review",
                "issues",
                "form_draft",
                "draft_mapping",
                "live_form_review",
            ):
                data.pop(name, None)
            data["profile_fact_ids"] = [
                f["id"]
                for f in inv["facts"]
                if f["usable"]
                and f["field"]
                in {"name", "email", "phone", "certifications", "award", "public_link"}
            ]
            data["dependencies"] = _dependency_hash(data, inv)
            data["selection_pool"] = _selection_pool(inv)
            return self._save(conn, owner, data, "MATERIALS_SELECTED")

    def generate(self, key, *, template=None, expected_version=None):

        with self.memory.db.transaction(write=True) as conn:
            owner = self._owner(conn)
            data = self._read(conn, owner, key)
            self._editable(data, expected_version)
            _need("assignments" in data, "Select materials first")
            inv = self.portfolio.inventory_for_owner(conn, owner)
            _need(
                not set(self._current(conn, owner, data, inv))
                - {"artifact_changed", "artifact_location_changed"},
                "Refresh the selection before rendering",
            )
            return self._render(conn, owner, data, inv, template)

    def _render(self, conn, owner, data, inv, template):
        from .application_documents import generate_packet

        folder = self.chiron.data_dir.resolve() / "application-packets" / owner
        _need(
            folder.resolve() == folder,
            "Packet storage must remain in the local owner directory",
        )
        from .application_render import document_style

        template = document_style(template)
        data["template"] = template
        data["packet"] = generate_packet(
            folder,
            data["id"],
            data["job"],
            _used_experiences(data, inv),
            data["assignments"],
            template=template,
            role_matches=data["role_matches"],
            profile_facts=[f for f in inv["facts"] if f["id"] in data["profile_fact_ids"]],
            evidence_facts=inv["facts"],
            polish=data.get("polish"),
        )
        manifest = Path(data["packet"]["directory"]) / "manifest.json"
        data["packet"]["manifest_sha256"] = digest(_read_regular(manifest, 2_000_000))
        for field in (
            "form",
            "form_draft",
            "draft_mapping",
            "live_form_review",
            "mapped_fact_ids",
            "blind_reviewed",
        ):
            data.pop(field, None)
        data["dependencies"] = _dependency_hash(data, inv)
        return self._save(conn, owner, data, "DOCUMENTS_GENERATED")

    def polish_handoff(self, key, *, kinds=("cover_letter",), question_ids=None):
        from .application_polish import handoff

        with self.memory.db.transaction() as conn:
            owner = self._owner(conn)
            data = self._read(conn, owner, key)
            self._editable(data, None)
            _need("packet" in data, "Generate the documents before requesting a polish")
            inv = self.portfolio.inventory_for_owner(conn, owner)
            _need(
                not self._current(conn, owner, data, inv),
                "Refresh changed evidence before polishing",
            )
            return handoff(data, inv, kinds=kinds, question_ids=question_ids)

    def apply_polish(self, key, proposal, *, confirmed=False, expected_version=None):
        from .application_polish import accept, handoff

        _need(confirmed is True, "Review the specific wording changes first")
        if not isinstance(proposal, dict) or not isinstance(proposal.get("scope"), dict):
            raise ValueError("A scoped local polish proposal is required")
        scope = proposal["scope"]
        if set(scope) != {"kinds", "question_ids"} or not all(
            isinstance(items, list) and all(isinstance(i, str) for i in items)
            for items in scope.values()
        ):
            raise ValueError("Use the document scope in the original handoff")
        with self.memory.db.transaction(write=True) as conn:
            owner = self._owner(conn)
            data = self._read(conn, owner, key)
            self._editable(data, expected_version)
            _need("packet" in data, "Generate the documents first")
            inv = self.portfolio.inventory_for_owner(conn, owner)
            _need(
                not self._current(conn, owner, data, inv),
                "Refresh changed evidence before polishing",
            )
            selected = handoff(data, inv, **scope)
            data["polish"] = accept(selected, proposal, data.get("polish"))
            data["polish_parent"] = {
                "application_version": data["version"],
                "base_sha256": selected["base_sha256"],
                "previous_directory": data["packet"]["directory"],
            }
            return self._render(conn, owner, data, inv, data["template"])

    def verify(self, key, *, expected_version=None, eligibility_note=None, blind_reviewed=False):
        from .application_documents import verify_packet

        with self.memory.db.transaction(write=True) as conn:
            owner = self._owner(conn)
            data = self._read(conn, owner, key)
            self._editable(data, expected_version)
            _need("packet" in data, "Generate documents first")
            inv = self.portfolio.inventory_for_owner(conn, owner)
            issues = self._current(conn, owner, data, inv)
            if not issues:
                audit = verify_packet(
                    Path(data["packet"]["directory"]),
                    data["job"],
                    _used_experiences(data, inv),
                    data["assignments"],
                    template=data.get("template"),
                    role_matches=data["role_matches"],
                    blind_reviewed=blind_reviewed,
                    profile_facts=[f for f in inv["facts"] if f["id"] in data["profile_fact_ids"]],
                    evidence_facts=inv["facts"],
                    polish=data.get("polish"),
                )
                if not audit["verified"]:
                    issues.extend(audit["issues"] or ["packet_verification_failed"])
            job = data["job"]
            if not job["company"] or not job["role"]:
                issues.append("missing_company_or_role")
            issues.extend(job["review"])
            decision = _packet_decision(data, self._readiness(conn, owner, data))
            if decision == "NEEDS_VERIFICATION" and eligibility_note:
                data["eligibility_review"] = {
                    "owner_note": cleaned(eligibility_note, 1500),
                    "checked_at": now(),
                }
            if decision != "ELIGIBLE":
                issues.append("eligibility_requires_review")
            data.pop("live_form_review", None)
            data.update(issues=issues, blind_reviewed=bool(blind_reviewed))
            data.pop("form", None)
            return self._save(
                conn, owner, data, "VERIFICATION_REQUIRED" if issues else "DOCUMENTS_VERIFIED"
            )

    def suggest_form(self, key, html):
        from .application_form import discover_form
        from .form_mapping import suggest_mapping

        with self.memory.db.transaction() as conn:
            owner = self._owner(conn)
            data = self._read(conn, owner, key)
            inv = self.portfolio.inventory_for_owner(conn, owner)
            _need(
                "packet" in data and not self._current(conn, owner, data, inv),
                "Generate and verify the current packet first",
            )
            schema = discover_form(html)
            return suggest_mapping(schema, data["job"], data["packet"], inv) | {
                "schema_sha256": schema["schema_sha256"]
            }

    def fill(self, key, html, field_map, *, expected_schema, expected_version=None):
        return self._form_step(key, html, field_map, "fill", expected_schema, expected_version)

    def save_form(self, key, html, field_map, *, expected_schema, expected_version=None):
        return self._form_step(key, html, field_map, "save", expected_schema, expected_version)

    def resume_form(self, key, html, *, expected_version=None):
        return self._form_step(key, html, None, "resume", None, expected_version)

    def _form_step(self, key, html, field_map, operation, expected_schema, expected_version):
        from .application_form import (
            discover_form,
            fill_local_form,
            make_form_draft,
            resume_local_form,
        )

        with self.memory.db.transaction(write=True) as conn:
            owner = self._owner(conn)
            data = self._read(conn, owner, key)
            self._editable(data, expected_version)
            allowed = data["state"] in {
                "DOCUMENTS_VERIFIED",
                "FORM_FILLED",
                "READY_FOR_USER_SUBMISSION",
            }
            _need(
                allowed or data.get("form") and data["state"] == "VERIFICATION_REQUIRED",
                "Verify the current packet before filling",
            )
            inv = self.portfolio.inventory_for_owner(conn, owner)
            _need(not self._current(conn, owner, data, inv), "Evidence changed; verify again")
            folder = Path(data["packet"]["directory"])
            schema = discover_form(html)
            if field_map is None and operation != "resume":
                from .form_mapping import suggest_mapping

                field_map = suggest_mapping(schema, data["job"], data["packet"], inv)["mapping"]
            if operation == "resume":
                _need("form_draft" in data, "Save a local draft first")
                field_map = data["draft_mapping"]
            values, attachments, fact_ids = _form_values(data, field_map, inv)
            if operation == "save":
                _need(schema["schema_sha256"] == expected_schema, "Form structure changed")
                data["form_draft"] = make_form_draft(
                    html, values, attachments, attachment_root=folder
                )
                data["draft_mapping"] = field_map
                data.pop("form", None)
                data["issues"] = []
                target = "DOCUMENTS_VERIFIED"
            else:
                if operation == "resume":
                    result = resume_local_form(html, data["form_draft"], attachment_root=folder)
                else:
                    result = fill_local_form(
                        html,
                        values,
                        attachments,
                        expected_schema=expected_schema,
                        attachment_root=folder,
                    )
                _check_coverage(data, result, schema, field_map)
                data.update(form=result | {"field_map": field_map}, issues=result["issues"])
                target = result["status"]
            data.pop("live_form_review", None)
            data["mapped_fact_ids"] = fact_ids
            data["dependencies"] = _dependency_hash(data, inv)
            return self._save(conn, owner, data, target)

    def review_form(self, key, html, output):
        from .application_form import review_form

        with self.memory.db.transaction() as conn:
            owner = self._owner(conn)
            data = self._read(conn, owner, key)
            inv = self.portfolio.inventory_for_owner(conn, owner)
            _need(not self._current(conn, owner, data, inv), "Evidence changed; verify again")
            receipt = data.get("form") or {}
            _need(receipt.get("status") == "FORM_FILLED", "A verified form is required")
            values, attachments, _ = _form_values(data, receipt["field_map"], inv)
            body = review_form(
                html,
                values,
                attachments,
                receipt,
                attachment_root=Path(data["packet"]["directory"]),
            )
            _write_new(Path(output), body)
            return {
                "review_file": str(output),
                "schema_sha256": receipt["schema_sha256"],
                "synthetic": data["synthetic"],
            }

    def attest_form(self, key, *, source_url, reviewed, expected_version=None):
        """Record the owner's independent comparison; no site or browser is accessed."""
        with self.memory.db.transaction(write=True) as conn:
            owner = self._owner(conn)
            data = self._read(conn, owner, key)
            self._editable(data, expected_version)
            receipt = data.get("form", {})
            _need(
                reviewed is True
                and not data["synthetic"]
                and receipt.get("status") == "FORM_FILLED",
                "A successful rehearsal and explicit owner review of the real form are required",
            )
            _need(
                data["state"] == "FORM_FILLED" or data.get("issues") == ["live_form_not_verified"],
                "Recheck the documents and field mappings first",
            )
            _need(
                not self._current(
                    conn, owner, data, self.portfolio.inventory_for_owner(conn, owner)
                ),
                "Evidence changed after the rehearsal",
            )
            url = public_url(source_url, https_only=True)
            _need(
                url == data["job"].get("official_url"),
                "Use the official application address stated in the notice",
            )
            data.update(
                live_form_review={
                    "mode": "owner_attestation",
                    "url": url,
                    "checked_at": now(),
                    "schema_sha256": receipt["schema_sha256"],
                    "input_sha256": receipt["input_sha256"],
                },
                issues=[],
            )
            return self._save(conn, owner, data, "FORM_FILLED")

    def ready(self, key, *, expected_version=None):
        with self.memory.db.transaction(write=True) as conn:
            owner = self._owner(conn)
            data = self._read(conn, owner, key)
            self._editable(data, expected_version)
            _need(data["state"] == "FORM_FILLED", "Finish and verify all fields first")
            issues = self._current(
                conn, owner, data, self.portfolio.inventory_for_owner(conn, owner)
            )
            readiness = self._readiness(conn, owner, data)
            if readiness and any(
                row["stage"] == "application"
                and row["mandatory"] is True
                and row["status"] != "met"
                and row["trackable"]
                for row in readiness["requirements"]
            ):
                issues.append("application_requirement_pending")
            if not data["synthetic"] and not data.get("live_form_review"):
                issues.append("live_form_not_verified")
            data["issues"] = issues
            return self._save(
                conn,
                owner,
                data,
                "VERIFICATION_REQUIRED" if issues else "READY_FOR_USER_SUBMISSION",
            )

    def confirm_submission(self, key, *, confirmed, expected_version=None):
        with self.memory.db.transaction(write=True) as conn:
            owner = self._owner(conn)
            data = self._read(conn, owner, key)
            self._editable(data, expected_version)
            _need(
                confirmed is True and data["state"] == "READY_FOR_USER_SUBMISSION",
                "Explicit owner confirmation after final review is required",
            )
            _need(
                not self._current(
                    conn, owner, data, self.portfolio.inventory_for_owner(conn, owner)
                ),
                "Evidence changed after review",
            )
            data["submission_confirmation"] = {
                "mode": "owner_attestation",
                "time": now(),
                "synthetic": data["synthetic"],
            }
            return self._save(conn, owner, data, "SUBMITTED_CONFIRMED")


def _form_values(data, field_map, inventory):
    if not isinstance(field_map, dict):
        raise ValueError("Field mapping must be an object")
    facts = {f["id"]: f for f in inventory["facts"] if f["usable"]}
    values, attachments, ids = {}, {}, []
    for field, binding in field_map.items():
        if not isinstance(binding, dict):
            raise ValueError("Each field requires a typed binding")
        if set(binding) == {"question"}:
            values[field] = data["packet"]["answers"][binding["question"]]
        elif set(binding) == {"document", "format"}:
            file = next(
                (
                    f
                    for f in data["packet"]["files"]
                    if (f["kind"], f["format"]) == (binding["document"], binding["format"])
                ),
                None,
            )
            _need(file, "Requested document was not generated")
            attachments[field] = Path(file["path"])
        elif set(binding) == {"fact"}:
            fact = facts.get(binding["fact"])
            _need(fact and isinstance(fact["value"], str), "A confirmed scalar fact is required")
            values[field] = fact["value"]
            ids.append(fact["id"])
        elif set(binding) == {"value"}:
            values[field] = cleaned(binding["value"], 10_000)
        else:
            raise ValueError("Unknown form binding")
    return values, attachments, ids


def _check_coverage(data, result, schema, field_map):
    if result["status"] != "FORM_FILLED":
        return
    from .application_documents import (
        attachment_matches,
        document_kinds_in_label,
        required_document_kinds,
    )

    actual = {f["key"]: f for f in schema["fields"]}
    files = {(f["kind"], f["format"]): f for f in data["packet"]["files"]}
    attached = set()
    for key, binding in field_map.items():
        field = actual.get(key, {})
        if "question" in binding:
            label = field.get("label", "")
            question_number = re.search(r"(?:문항|질문|question)\s*([0-9]+)", label, re.I)
            question_ids = [q["id"] for q in data["job"]["questions"]]
            number = int(question_number[1]) if question_number else None
            explicitly_numbered = "q" + str(number)
            expected_id = (
                explicitly_numbered
                if explicitly_numbered in question_ids
                else (question_ids[number - 1] if number and number <= len(question_ids) else None)
            )
            if field.get("kind") not in ("text", "textarea") or (
                number and binding["question"] != expected_id
            ):
                result["issues"].append("question_field_mismatch:" + key)
        if "document" in binding:
            kind, fmt = binding["document"], binding["format"]
            kinds = document_kinds_in_label(field.get("label", ""))
            if (kinds and kind not in kinds) or not attachment_matches(
                data["job"], kind, fmt, files[kind, fmt]["size_bytes"]
            ):
                result["issues"].append("attachment_requirement_mismatch:" + key)
            else:
                attached.add(kind)
    if set(required_document_kinds(data["job"])) - attached:
        result["issues"].append("required_attachment_not_mapped")

    def normalize(label):
        return re.sub(r"[\W_]+", "", label).casefold()

    verified = set(result["verified_fields"]) | set(result["manual_fields"])
    labels = [
        normalize(s)
        for key, field in actual.items()
        if key in verified
        for s in (field["label"], key)
    ]
    for requirement in data["job"].get("required_fields", []):
        for name in re.split(r"[,;，]", requirement):
            term = normalize(name)
            if term and not any(
                term == label or len(term) >= 2 and term in label for label in labels
            ):
                result["issues"].append("required_input_not_verified:" + name.strip())
    mapped_questions = {binding.get("question") for binding in field_map.values()}
    if any(q["id"] not in mapped_questions for q in data["job"]["questions"]):
        result["issues"].append("question_not_mapped")
    if not field_map:
        result["issues"].append("empty_form_mapping")
    if result["issues"]:
        result["status"] = "VERIFICATION_REQUIRED"

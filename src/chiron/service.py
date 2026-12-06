from datetime import UTC, date, datetime
from functools import cached_property
from itertools import islice
from pathlib import Path

from .applications import draft, revised_draft, writing_context
from .career_memory import CareerMemory
from .collectors.legacy import inventory, normalize_snapshot
from .core import ChironError, Question, cleaned, hangul_spacing_key, identifier
from .financial_opportunities import financial_view, funding_classification, possibly_funding
from .matching import (
    deadline_state,
    eligibility,
    preference_matcher,
    recommend,
)
from .opportunities import OpportunityStore
from .scheduler import schedule
from .scholarship import closing_between, compare_support


class Chiron:
    def __init__(self, data_dir: Path, *, public_read_only: bool = False):
        self._data_dir = data_dir
        self._existing_private = public_read_only
        if not public_read_only:
            self.public = OpportunityStore(data_dir)

    @property
    def data_dir(self) -> Path:
        return self._data_dir

    @cached_property
    def public(self) -> OpportunityStore:
        # Read-only gateways can still answer liveness before an operator prepares the DB.
        return OpportunityStore(self._data_dir, read_only=True)

    @cached_property
    def memory(self) -> CareerMemory:
        return CareerMemory(self._data_dir, existing_only=self._existing_private)

    def ingest(self, provider: str, snapshot: dict, *, mode: str) -> dict:
        if "recent" not in snapshot:
            sources = list(inventory(provider, snapshot["registry"]).values())
            scans = []
        else:
            sources, scans = normalize_snapshot(provider, snapshot, mode=mode)
        self.public.register(sources)
        return {
            "provider": provider,
            "registered": len(sources),
            "scans": self.public.apply(scans),
            "detail_failures": snapshot.get("detail_failures", 0),
        }

    def _owner_decision_profile(self, token, *, clock=None):
        if not isinstance(token, str) or self.memory.local_access(token) != "owner":
            raise ChironError("ACCESS_DENIED", "A local owner credential is required")
        return self.memory.decision_profile_for(token, include_sensitive=True, as_of=clock)

    def recommendations(
        self,
        token: str,
        limit: int = 15,
        *,
        category="",
        keyword="",
        clock=None,
        mode="ranked",
        after_id="",
        use_owner_context=False,
    ) -> dict:
        if type(limit) is not int or not 1 <= limit <= 100:
            raise ValueError("Limit must be 1–100")
        user = self.memory.read(token)
        if use_owner_context:
            user["profile"] = self._owner_decision_profile(token, clock=clock)
        category = cleaned(category, 100, required=False)
        keyword = cleaned(keyword, 200, required=False).casefold()
        matches = preference_matcher(user["profile"], user["experiences"])
        if mode not in {"ranked", "semantic", "eligibility"} or (
            after_id and mode != "eligibility"
        ):
            raise ValueError("after_id is only valid in eligibility mode")
        if after_id:
            identifier(after_id)
            if len(after_id) != 32 or any(c not in "0123456789abcdef" for c in after_id):
                raise ValueError("Expected an opportunity ID cursor")
        with self.public.recommendation_pool(after_id=after_id, reselect=mode == "semantic") as (
            items,
            total,
        ):
            scanned = 0

            def scoped():
                nonlocal scanned
                scanned = 0
                for item in items() if mode == "semantic" else items:
                    scanned += 1
                    if category and category not in item["categories"]:
                        continue
                    if mode == "semantic" or not keyword or keyword in item["title"].casefold():
                        yield item

            results = recommend(
                scoped if mode == "semantic" else scoped(),
                user["profile"],
                user["experiences"],
                clock=clock,
                matches=matches,
                query=keyword,
                limit=limit + (mode == "eligibility"),
                mode=mode,
            )
        page = results[:limit]
        return {
            "items": page,
            "eligible": [
                row["opportunity"]["id"]
                for row in page
                if row["eligibility"]["decision"] == "ELIGIBLE"
            ],
            "needs_verification": [
                row["opportunity"]["id"]
                for row in page
                if row["eligibility"]["status"] == "needs_review"
            ],
            "mode": mode,
            "next_after_id": page[-1]["opportunity"]["id"] if len(results) > limit else None,
            "opportunities_considered": scanned,
            "input_truncated": False,
            "stored_opportunities": total,
            "omitted_by_candidate_limit": 0,
            "candidate_selection": "id_cursor" if mode == "eligibility" else "all",
            "coverage": self.public.coverage(),
        }

    def search_opportunities(
        self,
        *,
        keyword="",
        category="",
        source_id="",
        limit=25,
        offset=0,
        mode="all",
        title_match="literal",
        closing_by=None,
        clock=None,
    ):
        if mode == "all" and closing_by is None:
            return self.public.search(
                keyword=keyword,
                category=category,
                source_id=source_id,
                limit=limit,
                offset=offset,
                title_match=title_match,
            )
        if mode not in {"all", "scholarship"} or type(limit) is not int or not 1 <= limit <= 100:
            raise ValueError("Invalid search mode or limit")
        if type(offset) is not int or not 0 <= offset <= 100000:
            raise ValueError("Invalid search offset")
        category = cleaned(category, 100, required=False)
        if title_match not in {"literal", "hangul_spacing"}:
            raise ValueError("Invalid title match mode")
        normalize = hangul_spacing_key if title_match == "hangul_spacing" else str.casefold
        keyword = normalize(cleaned(keyword, 200, required=False))
        if source_id:
            identifier(source_id)
        end = date.fromisoformat(closing_by) if closing_by else None
        clock = clock or datetime.now(UTC)

        with self.public.recommendation_pool(
            possibly_funding if mode == "scholarship" else None,
            requested_source=source_id,
            field_presence=("funding_type", "support_purpose"),
        ) as (items, _):
            accepted = (
                item
                for item in items
                if (not category or category in item["categories"])
                and (not source_id or source_id in item["source_ids"])
                and (not keyword or keyword in normalize(item["title"]))
                and (mode == "all" or funding_classification(item)["status"] != "not_applicable")
                and (end is None or closing_between(item, clock, end))
            )
            page = list(islice(accepted, offset, offset + limit + 1))
        results = page[:limit]
        if mode == "scholarship":
            results = [item | {"financial": financial_view(item)} for item in results]
        return {
            "items": results,
            "next_offset": offset + limit if len(page) > limit else None,
            "scope": "stored_observations",
            "coverage": self.public.coverage(),
        }

    def scholarships(
        self,
        token,
        *,
        limit=10,
        urgent=False,
        clock=None,
        group="all",
        after_id="",
        compare_ids=None,
        use_qualification_records=False,
    ):
        if type(limit) is not int or not 1 <= limit <= 20 or type(urgent) is not bool:
            raise ValueError("Scholarship limit must be 1–20")
        if use_qualification_records:
            from .qualification_access import principal
            from .qualification_service import assessment_clock

            with self.memory.db.transaction() as connection:
                owner = principal(connection, token)
                profile = self.memory._owner_decision_profile(
                    connection,
                    owner,
                    include_sensitive=False,
                    as_of=assessment_clock(clock),
                )
        else:
            profile = self.memory.profile(token, include_financial=True)["profile"]
        if group not in {"all", "eligible", "needs_verification", "loans", "excluded"} or (
            after_id and group == "all"
        ):
            raise ValueError("Select a specific scholarship group when using after_id")
        anchor = self.public.get(after_id) if after_id else None

        with self.public.recommendation_pool(
            possibly_funding,
            field_presence=("funding_type", "support_purpose"),
            include_ids=compare_ids or (),
        ) as (items, total):
            result = compare_support(
                items,
                profile,
                limit=limit,
                urgent=urgent,
                clock=clock,
                group=group,
                anchor=anchor,
                compare_ids=compare_ids,
            )
        return result | {"stored_opportunities": total, "coverage": self.public.coverage()}

    def prepare(
        self,
        token: str,
        key: str,
        *,
        question_id: str | None = None,
        question: dict | None = None,
        experience_ids: list | None = None,
    ) -> dict:
        user = self.memory.read(token)
        opportunity = self.public.get(key)
        chosen = self._question(opportunity, question_id, question)
        output = draft(opportunity, chosen, user["experiences"], experience_ids)
        return self.memory.save_draft(token, key, output)

    @staticmethod
    def _question(opportunity, question_id, question):
        if (question is None) == (question_id is None):
            raise ValueError("Provide one saved question ID or one user-provided question")
        if question is not None:
            if not isinstance(question, dict) or question.keys() - {"prompt", "limit", "unit"}:
                raise ValueError("Invalid user-provided question")
            return Question(id="user_question", basis="user", **question)
        else:
            payload = next((q for q in opportunity["questions"] if q["id"] == question_id), None)
            if payload is None:
                raise ChironError("NOT_FOUND", "Question was not confirmed for this opportunity")
            return Question(**payload)

    def application_context(
        self, token, key, *, question_id=None, question=None, experience_ids=None
    ):
        user = self.memory.read(token)
        opportunity = self.public.get(key)
        questions = opportunity["questions"]
        if question_id is None and question is None and len(questions) == 1:
            question_id = questions[0]["id"]
        selected = (
            self._question(opportunity, question_id, question)
            if question_id or question is not None
            else None
        )
        context = writing_context(opportunity, selected, user["experiences"], experience_ids)
        context["schedule"] = schedule(opportunity, self.memory.application(token, key))
        if funding_classification(opportunity)["status"] != "not_applicable":
            context["financial"] = financial_view(opportunity)
            context["eligibility"] = eligibility(opportunity, user["profile"])
        return context

    def review_application(
        self,
        token,
        key,
        text,
        *,
        question_id=None,
        question=None,
        revises=None,
        save=False,
    ):
        user = self.memory.read(token)
        opportunity = self.public.get(key)
        if revises is not None:
            identifier(revises)
            current = self.memory.application(token, key) or {}
            previous = next(
                (item for item in current.get("drafts", []) if item["id"] == revises), None
            )
            if previous is None:
                raise ChironError("NOT_FOUND", "Draft not found")
            if question is None and question_id is None:
                prior = previous["question"]
                if prior["basis"] == "user":
                    question = {field: prior[field] for field in ("prompt", "limit", "unit")}
                else:
                    question_id = prior["id"]
        selected = self._question(opportunity, question_id, question)
        result = revised_draft(opportunity, selected, user["experiences"], text, revises=revises)
        if save is True and result["state"] == "ready_for_review":
            return self.memory.save_draft(token, key, result) | {"saved": True}
        return result | {"saved": False}

    def verify_eligibility(self, token, key, *, clock=None, use_owner_context=False):
        profile = (
            self._owner_decision_profile(token, clock=clock)
            if use_owner_context
            else self.memory.profile(token, include_financial=True)["profile"]
        )
        opportunity = self.public.get(key)
        return {
            "id": key,
            "title": opportunity["title"],
            "official_url": opportunity["official_url"],
            "canonical_url": opportunity["canonical_url"],
            "last_observed_at": opportunity["last_observed_at"],
            "eligibility": eligibility(opportunity, profile, clock=clock),
            "availability": deadline_state(opportunity, clock),
            "notice_analysis": opportunity.get("notice_analysis"),
            "financial": financial_view(opportunity)
            if funding_classification(opportunity)["status"] != "not_applicable"
            else None,
        }

    def application(self, token: str, key: str, *, clock=None, preparation=None) -> dict:
        application = self.memory.application(token, key)
        opportunity = self.public.get(key)
        return {
            "application": application,
            "schedule": schedule(opportunity, application, clock=clock, preparation=preparation),
        }

    def mark_application(
        self, token: str, key: str, status: str, *, confirmed=False, expected_version=None
    ) -> dict:
        self.public.get(key)
        return self.memory.mark_application(
            token,
            key,
            status,
            confirmed=confirmed,
            expected_version=expected_version,
        )

    def put_event(self, token: str, key: str, fields: dict, *, expected_version=None) -> dict:
        self.public.get(key)
        return self.memory.put_event(token, key, fields, expected_version=expected_version)

    def approve_draft(self, token: str, key: str, draft_id: str) -> dict:
        app = self.memory.application(token, key)
        if not app:
            raise ChironError("NOT_FOUND", "Draft not found")
        draft_record = next((item for item in app["drafts"] if item["id"] == draft_id), None)
        if draft_record and draft_record["question"]["basis"] == "official":
            opportunity = self.public.get(key)
            if draft_record["question"] not in opportunity["questions"]:
                raise ChironError("DRAFT_CONFLICT", "The official question changed")
        return self.memory.approve_draft(token, key, draft_id)

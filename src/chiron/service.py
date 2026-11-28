from functools import cached_property
from pathlib import Path

from .applications import draft
from .career_memory import CareerMemory
from .collectors.legacy import inventory, normalize_snapshot
from .core import ChironError, Question
from .matching import preference_matcher, recommend, relevance_score
from .opportunities import OpportunityStore
from .scheduler import schedule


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

    def recommendations(self, token: str, limit: int = 15, *, clock=None) -> dict:
        if type(limit) is not int or not 1 <= limit <= 100:
            raise ValueError("Limit must be 1–100")
        user = self.memory.read(token)
        matches = preference_matcher(user["profile"], user["experiences"])
        items, total = self.public.recommendation_pool(
            lambda title, categories: relevance_score(matches(title, categories))
        )
        results = recommend(
            items, user["profile"], user["experiences"], clock=clock, matches=matches
        )
        return {
            "items": results[:limit],
            "opportunities_considered": len(items),
            "input_truncated": len(items) < total,
            "stored_opportunities": total,
            "omitted_by_candidate_limit": total - len(items),
            "candidate_selection": "all" if total == len(items) else "term_relevance_then_recency",
            "coverage": self.public.coverage(),
        }

    def prepare(
        self,
        token: str,
        key: str,
        *,
        question_id: str | None = None,
        question: dict | None = None,
        experience_ids: list | None = None,
    ) -> dict:
        if (question is None) == (question_id is None):
            raise ValueError("Provide one saved question ID or one user-provided question")
        user = self.memory.read(token)
        opportunity = self.public.get(key)
        if question is not None:
            if not isinstance(question, dict) or question.keys() - {"prompt", "limit", "unit"}:
                raise ValueError("Invalid user-provided question")
            chosen = Question(id="user_question", basis="user", **question)
        else:
            payload = next((q for q in opportunity["questions"] if q["id"] == question_id), None)
            if payload is None:
                raise ChironError("NOT_FOUND", "Question was not confirmed for this opportunity")
            chosen = Question(**payload)
        output = draft(opportunity, chosen, user["experiences"], experience_ids)
        return self.memory.save_draft(token, key, output)

    def application(self, token: str, key: str, *, clock=None) -> dict:
        application = self.memory.application(token, key)
        opportunity = self.public.get(key)
        return {
            "application": application,
            "schedule": schedule(opportunity, application, clock=clock),
        }

    def mark_application(self, token: str, key: str, status: str, *, confirmed=False) -> dict:
        self.public.get(key)
        return self.memory.mark_application(token, key, status, confirmed=confirmed)

    def put_event(self, token: str, key: str, fields: dict) -> dict:
        self.public.get(key)
        return self.memory.put_event(token, key, fields)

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

from functools import cached_property
from pathlib import Path

from .applications import draft
from .career_memory import CareerMemory
from .collectors.legacy import inventory, normalize_snapshot
from .core import ChironError, Question
from .matching import recommend
from .opportunities import OpportunityStore
from .scheduler import schedule


class Chiron:
    def __init__(self, data_dir: Path):
        self.public = OpportunityStore(data_dir)
        self._data_dir = data_dir

    @cached_property
    def memory(self) -> CareerMemory:
        return CareerMemory(self._data_dir)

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
        items = []
        next_offset = 0
        # Bound work per request and report the shortlist's actual input scope.
        while next_offset is not None and len(items) < 1000:
            page = self.public.search(limit=100, offset=next_offset, include_coverage=False)
            items.extend(page["items"])
            next_offset = page["next_offset"]
        results = recommend(items, user["profile"], user["experiences"], clock=clock)
        return {
            "items": results[:limit],
            "opportunities_considered": len(items),
            "input_truncated": next_offset is not None,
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

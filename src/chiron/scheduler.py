from .core import EvidenceStatus
from .matching import deadline_state


def schedule(opportunity: dict, private_application: dict | None, *, clock=None) -> dict:
    deadline = opportunity["evidence"].get("deadline_at")
    return {
        "deadline_status": deadline_state(opportunity, clock),
        "official_deadline": deadline
        if deadline and (deadline["status"] == EvidenceStatus.VERIFIED)
        else None,
        "deadline_evidence": deadline,
        "confirmed_events": private_application["events"] if private_application else [],
    }

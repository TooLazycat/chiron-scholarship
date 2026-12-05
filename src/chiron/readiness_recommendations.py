"""현재 공고를 자격 준비 상태별로 보여 주는 로컬 추천."""

from .core import cleaned, hangul_spacing_key
from .financial_opportunities import financial_view, funding_classification
from .matching import MATCH_FIELDS, preference_matcher, relevance_score
from .qualification_access import principal
from .qualification_service import assessment_clock, readiness_in_transaction
from .readiness import LABELS
from .scholarship import application_window


def _order(row):
    benefit = row["benefit"]
    # 비교 가능한 일시 장학금의 하한만 마지막 동점 기준으로 쓴다.
    amount = benefit["amount"] or {}
    lower = (
        amount.get("min")
        if (benefit["kind"] in {"grant", "scholarship"} and amount.get("period") == "once")
        else None
    )
    return (
        row["application_window"] != "published_window",
        row["availability"] not in {"upcoming", "deadline_time_unknown"},
        -row["relevance_score"],
        row["open_mandatory_actions"],
        row["application_deadline"] or "9999",
        -(lower or 0),
        row["id"],
    )


def recommend_by_readiness(
    chiron,
    token,
    *,
    category=None,
    query=None,
    as_of=None,
    include_sensitive=False,
    limit=20,
    group=None,
    published_window_only=False,
):
    if type(limit) is not int or not 1 <= limit <= 100:
        raise ValueError("상태별 표시 개수는 1~100 사이로 지정하세요.")
    if group is not None and group not in LABELS:
        raise ValueError("지원 준비 상태를 확인하세요.")
    if type(published_window_only) is not bool:
        raise ValueError("공식 접수 기간 필터는 참 또는 거짓으로 지정하세요.")
    category = cleaned(category or "", 100, required=False)
    query = hangul_spacing_key(cleaned(query or "", 200, required=False))
    clock = assessment_clock(as_of)
    groups = {key: [] for key in LABELS if group is None or key == group}
    totals = dict.fromkeys(groups, 0)
    window_counts = {}
    scanned = closed = 0
    memory = chiron.memory
    with memory.db.transaction() as conn:
        owner = principal(conn, token, sensitive=include_sensitive)
        profile = memory._owner_decision_profile(
            conn, owner, include_sensitive=include_sensitive, as_of=clock.date().isoformat()
        )
        matches = preference_matcher(profile, memory._experiences(conn, owner))
        with chiron.public.recommendation_pool() as (items, stored):
            for item in items:
                if (
                    category
                    and category not in item["categories"]
                    and (
                        category != "scholarship"
                        or funding_classification(item)["kind"] != "scholarship"
                    )
                ):
                    continue
                if query and query not in hangul_spacing_key(item["title"]):
                    continue
                scanned += 1
                window = application_window(item, clock)
                window_counts[window] = window_counts.get(window, 0) + 1
                if window in {"closed", "expired"}:
                    closed += 1
                    continue
                if published_window_only and window != "published_window":
                    continue
                result = readiness_in_transaction(
                    memory,
                    conn,
                    owner,
                    item,
                    as_of=clock,
                    include_sensitive=include_sensitive,
                    profile=profile,
                )
                status = result["status"]
                if status not in groups:
                    continue
                evidence = item["evidence"]
                reasons = matches(
                    item["title"],
                    item["categories"],
                    [
                        evidence[key]["value"]
                        for key in MATCH_FIELDS
                        if evidence.get(key, {}).get("value")
                    ],
                )
                tasks = [
                    r
                    for r in result["requirements"]
                    if r["mandatory"] is True
                    and r["stage"] in {"eligibility", "application"}
                    and r["status"] != "met"
                ]
                benefit = financial_view(item)
                row = {
                    "id": item["id"],
                    "title": item["title"],
                    "official_url": item["official_url"],
                    "data_origin": result["data_origin"],
                    "status": status,
                    "label": result["label"],
                    "availability": result["availability"],
                    "application_window": window,
                    "application_deadline": result["application_deadline"],
                    "open_mandatory_actions": len(tasks),
                    "actions": list(dict.fromkeys(r["action"] for r in tasks if r["action"])),
                    "relevance_score": relevance_score(reasons),
                    "benefit": {key: benefit[key] for key in ("kind", "amount", "amount_evidence")},
                }
                totals[status] += 1
                bucket = groups[status]
                bucket.append(row)
                if len(bucket) > limit:
                    bucket.remove(max(bucket, key=_order))
    return {
        "groups": {key: sorted(rows, key=_order) for key, rows in groups.items()},
        "matching_counts": totals,
        "limit_per_group": limit,
        "scanned": scanned,
        "closed": closed,
        "published_window_only": published_window_only,
        "window_counts": window_counts,
        "stored_opportunities": stored,
    }

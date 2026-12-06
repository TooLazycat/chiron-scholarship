"""Compare local trees on synthetic documents only, with no profiles or labels."""

import json

from tests.test_semantic_relations import (
    BODY,
    CITIZEN,
    COMMON,
    CROSS,
    ENROLLED,
    EXEMPT,
    GROUP,
    LIST,
    SHARED,
    TABLE,
    capture,
    grid,
    html,
    joined,
    research_relation_review,
    verified_relations,
)


def op(kind, *children):
    return {"operator": kind, "conditions": list(children)}


def controls():
    cases = {}
    common = {"kind": "multichild", "value": True}
    either = op("any", ENROLLED, CITIZEN)
    waived = op("all", ENROLLED, op("any", CITIZEN, EXEMPT))
    for phrase, name, target in (
        ("중 하나를 충족", "shared_any", either),
        ("중 어느 하나에도 해당하지 않는 사람", "shared_not", op("not", either)),
    ):
        body = LIST.replace("을 모두 충족", " " + phrase) + "\n제출 서류"
        d = capture("\n".join([SHARED, COMMON, body]), html=False)
        cases[name] = (
            d,
            verified_relations(d, applicant_group=GROUP),
            op("all", op("all", common), target),
        )
    for name, rows, target in (
        ("table", TABLE, op("all", CITIZEN, ENROLLED)),
        ("overlap", TABLE[:3] + [("일반 전형", "휴학생")], None),
        ("multiple", TABLE[:3] + [("특별전형 및 일반전형", "휴학생")], None),
    ):
        text = f"<p>{SHARED}</p>" + grid(rows) + "<p>제출 서류</p>"
        d = capture(text)
        cases[name] = (
            d,
            verified_relations(d, applicant_group=GROUP, source_body=html(text)),
            target,
        )
    cases["attached"] = capture(CROSS), joined(), op("all", common, waived)
    cases["wrong_item"] = capture(CROSS), joined(annex=BODY.replace("제2항", "제1항")), None
    cases["absent_join"] = (
        (d := capture(COMMON + "\n" + BODY, html=False)),
        verified_relations(d, applicant_group=GROUP),
        None,
    )
    results = {}
    for name, (source, new, expected) in cases.items():
        old = research_relation_review(source, applicant_group=GROUP)
        assert new["expression"] == expected and not new["requirements_complete"], (
            name,
            new["status"],
        )
        results[name] = {
            "positive": expected is not None,
            "previous_exact": old["expression"] == expected,
            "new_exact": new["expression"] == expected,
            "new_status": new["status"],
        }
    return results


if __name__ == "__main__":
    print(json.dumps(controls(), indent=2))

"""Measure seven labelled Korean dates on the supplied source checkout, without reading a gold partition."""

import hashlib
import json
from html import escape

from chiron.collectors.extraction import extract_detail
from chiron.core import Record, Source

CASES = [
    ("신청 마감: 2026-12-11 18:00", "deadline_at", "2026-12-11T09:00:00+00:00"),
    ("증빙 서류 제출 마감일: 2026-12-12", "document_deadline", "2026-12-12"),
    ("면접 일시: 2026-12-14 오전 9시", "interview_at", "2026-12-14T00:00:00+00:00"),
    ("활동 시작일: 2026-12-20", "activity_starts_at", "2026-12-20"),
    ("활동 종료일: 2027-01-20", "activity_ends_at", "2027-01-20"),
    ("첫 근로 급여일: 2027-01-15", "first_payday", "2027-01-15"),
    ("지급 예정일: 2027-02-01", "payment_date", "2027-02-01"),
]


def measure():
    from tests.support import notice, source

    record: Record = notice(title="합성 사업")
    official: Source = source()
    body = (
        "<article><h1>합성 사업</h1>"
        + "".join(f"<p>{escape(r[0])}</p>" for r in CASES)
        + "</article>"
    )
    fields = extract_detail(record, body, source=official).record.evidence
    rows = []
    for label, role, expected in CASES:
        field = fields.get(role)
        correct = bool(
            field
            and field.value == expected
            and field.quote == label
            and field.status == "VERIFIED"
        )
        rows.append(
            {
                "role": role,
                "expected": expected,
                "returned": field.value if field else None,
                "precision": field.precision if field else None,
                "correct_role_value_quote": correct,
            }
        )
    return {
        "partition": "synthetic_development",
        "documents": 1,
        "input_sha256": hashlib.sha256(body.encode()).hexdigest(),
        "correct": sum(r["correct_role_value_quote"] for r in rows),
        "roles": len(rows),
        "rows": rows,
    }


if __name__ == "__main__":
    print(json.dumps(measure(), ensure_ascii=False, indent=2))

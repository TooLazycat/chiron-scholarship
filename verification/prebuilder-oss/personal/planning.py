"""Check the scheduler's latest-feasible placements against bounded SQLite enumeration."""

import hashlib
import json
import random
import sqlite3
import statistics
import sys
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

# Each tick is 15 minutes. A task must fit wholly in one window, in input order.
# Enumerate every legal start. Prefer the latest start of the last task, then of
# its predecessor. This gives an independent specification for the product policy.
QUERY = """
WITH RECURSIVE ticks(t) AS (SELECT 0 UNION ALL SELECT t+1 FROM ticks WHERE t<11),
plans(i,latest,rank) AS (
    SELECT (SELECT count(*) FROM durations),12,''
    UNION ALL
    SELECT p.i-1,t.t,p.rank||printf('%02d',t.t)
      FROM plans p JOIN durations d ON d.i=p.i CROSS JOIN ticks t
      WHERE t.t+d.n<=p.latest AND EXISTS(
        SELECT 1 FROM windows w WHERE w.low<=t.t AND w.high>=t.t+d.n
      )
)
SELECT rank FROM plans WHERE i=0 ORDER BY rank DESC LIMIT 1
"""


def main():
    sys.path.insert(0, str(Path(sys.argv[1]).resolve(strict=True)))
    from chiron.scheduler import _preparation

    rng = random.Random(3172026)
    origin = datetime(2027, 1, 6, tzinfo=UTC)

    def instant(tick):
        return (origin + timedelta(minutes=15 * tick)).isoformat()

    cases = []
    for _ in range(96):
        lengths = [rng.randint(1, 4) for _ in range(rng.randint(1, 4))]
        cuts = sorted(rng.sample(range(13), 2 * rng.randint(1, 3)))
        slots = list(zip(cuts[::2], cuts[1::2], strict=True))
        cases.append((lengths, slots))

    db = sqlite3.connect(":memory:")
    db.execute("CREATE TABLE durations(i INTEGER PRIMARY KEY,n INTEGER)")
    db.execute("CREATE TABLE windows(low INTEGER, high INTEGER)")
    times = {"chiron": [], "sqlite": []}
    mismatch = []
    feasible = 0
    for at, (lengths, slots) in enumerate(cases):
        request = {
            "tasks": [
                {"name": f"task {i}", "minutes": v * 15, "basis": "confirmed"}
                for i, v in enumerate(lengths)
            ],
            "availability": [{"start": instant(a), "end": instant(b)} for a, b in slots],
        }
        start = time.perf_counter_ns()
        actual = _preparation(
            {"precision": "datetime", "value": instant(12)}, "open", request, origin
        )
        times["chiron"].append(time.perf_counter_ns() - start)
        starts = [
            int((datetime.fromisoformat(row["start"]) - origin).total_seconds() / 900)
            for row in actual["proposals"]
        ]
        start = time.perf_counter_ns()
        db.execute("DELETE FROM durations")
        db.execute("DELETE FROM windows")
        db.executemany("INSERT INTO durations VALUES (?,?)", enumerate(lengths, 1))
        db.executemany("INSERT INTO windows VALUES (?,?)", slots)
        best = db.execute(QUERY).fetchone()
        times["sqlite"].append(time.perf_counter_ns() - start)
        expected = (
            [int(best[0][i : i + 2]) for i in range(0, len(best[0]), 2)][::-1] if best else []
        )
        feasible += bool(best)
        if starts != expected or (actual["status"] == "planned") != bool(best):
            mismatch.append(at)
    print(
        json.dumps(
            {
                "schema": "synthetic-ordered-window-study/1",
                "cases": len(cases),
                "tick_minutes": 15,
                "seed": 3172026,
                "feasible": feasible,
                "infeasible": len(cases) - feasible,
                "input_sha256": hashlib.sha256(
                    json.dumps(cases, separators=(",", ":")).encode()
                ).hexdigest(),
                "sql_sha256": hashlib.sha256(QUERY.encode()).hexdigest(),
                "mismatches": mismatch,
                "median_us": {k: round(statistics.median(v) / 1000, 2) for k, v in times.items()},
                "scope": "1–4 fixed-order, indivisible activities, 1–3 windows, 12 discrete ticks; prepared DB with input loading included per SQL case",
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    db.close()


if __name__ == "__main__":
    main()

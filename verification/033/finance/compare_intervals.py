"""Compare the product predicate to a minute-capacity constraint over the same fixed intervals."""

import hashlib
import json
from datetime import UTC, datetime, timedelta
from itertools import product
from statistics import median
from time import perf_counter

from chiron.portfolio_schedule import compare_attendance

DAY = datetime(2027, 1, 1, tzinfo=UTC)


def member(key, start, end):
    return {
        "id": key,
        "attendance": {
            "unresolved": [],
            "intervals": [
                {
                    "role": "interview",
                    "start": (DAY + timedelta(minutes=start)).isoformat(),
                    "end": (DAY + timedelta(minutes=end)).isoformat(),
                }
            ],
        },
    }


def product_overlap(pair):
    return compare_attendance(pair)["status"] == "overlap"


def capacity_violation(pair):
    slots = set()
    for schedule in pair:
        interval = schedule["attendance"]["intervals"][0]
        start = datetime.fromisoformat(interval["start"])
        end = datetime.fromisoformat(interval["end"])
        elapsed = int((end - start).total_seconds() // 60)
        occupied = range(int(start.timestamp() // 60), int(start.timestamp() // 60) + elapsed)
        if not slots.isdisjoint(occupied):
            return True
        slots.update(occupied)
    return False


def run():
    endpoints = list(range(0, 181, 15))
    pairs = list(
        product(
            *(
                [member(key, start, end) for start in endpoints for end in endpoints if end > start]
                for key in ("A", "B")
            )
        )
    )
    timings, decisions = {}, {}
    for predicate in (product_overlap, capacity_violation):
        elapsed = []
        for _ in range(5):
            start = perf_counter()
            output = [predicate(pair) for pair in pairs]
            elapsed.append(round((perf_counter() - start) * 1000, 3))
        timings[predicate.__name__] = {"runs_ms": elapsed, "median_ms": median(elapsed)}
        decisions[predicate.__name__] = output
    expected, actual = decisions["capacity_violation"], decisions["product_overlap"]
    return {
        "input": "ordered pairs of fixed same-day intervals ending on a 15-minute grid",
        "pair_count": len(pairs),
        "pairs_sha256": hashlib.sha256(json.dumps(pairs, sort_keys=True).encode()).hexdigest(),
        "capacity_oracle_sha256": hashlib.sha256(bytes(expected)).hexdigest(),
        "oracle_overlaps": sum(expected),
        "false_overlap": sum(a and not b for a, b in zip(actual, expected, strict=True)),
        "missed_overlap": sum(b and not a for a, b in zip(actual, expected, strict=True)),
        "timings": timings,
    }


if __name__ == "__main__":
    print(json.dumps(run(), indent=2))

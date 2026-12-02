"""Measure the public synthetic forms through the selected installed source and private service."""

import hashlib
import json
import platform
import sqlite3
import sys
import tempfile
import time
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch
from uuid import UUID

HERE = Path(__file__).resolve().parent
PANEL = HERE / "panel.json"


def fingerprint(value):
    data = json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode(
        "utf-8"
    )
    return hashlib.sha256(data).hexdigest()


def peak_rss():
    if sys.platform == "win32":
        return None
    import resource

    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return peak if sys.platform == "darwin" else peak * 1024


def measure(case):
    from chiron.core import Question
    from chiron.service import Chiron
    from tests.support import notice, scan

    with tempfile.TemporaryDirectory(prefix="chiron-career-study-") as tmp:
        service = Chiron(Path(tmp))
        owner = service.memory.create_account()["token"]
        names = {}
        for index, project in enumerate(case["projects"], 1):
            with patch("chiron.career_memory.uuid.uuid4", return_value=UUID(int=index)):
                exp = service.memory.put_experience(owner, {"status": "user_confirmed"} | project)
            names[exp["id"]] = project["title"]
        result = {
            "cases": [],
            "correct_questions": 0,
            "total_questions": 0,
            "correct_forms": 0,
            "negative_questions": 0,
            "negative_with_assignment": 0,
        }
        for n, form in enumerate(case["forms"], 1):
            questions = tuple(
                Question(f"q{i}", p, basis="fixture") for i, p in enumerate(form["prompts"], 1)
            )
            item = replace(notice(str(n), title="합성 지원 공고"), questions=questions)
            service.public.apply([scan(item)])
            actual = []
            for q in questions:
                output = service.prepare(owner, item.key, question_id=q.id)
                first = next(iter(output["claims"]), {})
                actual.append(names.get(first.get("experience_id")))
            expected = form["acceptable"]
            matches = [
                name in options if options else name is None
                for name, options in zip(actual, expected, strict=True)
            ]
            independent_choices = len(set(actual) - {None})
            result["cases"].append(
                {"selected": actual, "correct": matches, "distinct": independent_choices}
            )
            result["correct_questions"] += sum(matches)
            result["total_questions"] += len(matches)
            result["correct_forms"] += all(matches) and independent_choices == form["distinct"]
            result["negative_questions"] += expected.count([])
            result["negative_with_assignment"] += sum(
                not opts and x is not None for opts, x in zip(expected, actual, strict=True)
            )
        return result


if __name__ == "__main__":
    source = Path(sys.argv[1]).resolve()
    root = HERE.parents[2]
    sys.path[:0] = [str(source), str(root)]
    panels = json.loads(PANEL.read_bytes())
    started = time.perf_counter()
    output = {name: measure(cases) for name, cases in panels.items()}
    output.update(
        source_sha256={
            name: hashlib.sha256((source / "chiron" / name).read_bytes()).hexdigest()
            for name in ("applications.py", "career_memory.py")
        },
        panel_sha256=hashlib.sha256(PANEL.read_bytes()).hexdigest(),
        inputs_sha256=fingerprint(
            {
                name: [p["projects"], [f["prompts"] for f in p["forms"]]]
                for name, p in panels.items()
            }
        ),
        gold_sha256=fingerprint(
            {
                name: [[f["acceptable"], f["distinct"]] for f in p["forms"]]
                for name, p in panels.items()
            }
        ),
        benchmark_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        python=platform.python_version(),
        platform=platform.platform(),
        sqlite=sqlite3.sqlite_version,
        measured_seconds=round(time.perf_counter() - started, 4),
        peak_process_rss_bytes=peak_rss(),
        model_calls=0,
        private_user_documents=0,
        independent_team_cases=0,
    )
    print(json.dumps(output, indent=2, ensure_ascii=False))

"""Summarize the frozen paired reading and deterministic acceptance evidence."""

import itertools
import json
import re
from collections import Counter
from pathlib import Path

from chiron.application_polish import checked_phrase
from chiron.core import ChironError, digest

HERE = Path(__file__).resolve().parent


def load(name):
    return json.loads((HERE / name).read_bytes())


def summarize():
    pairs, ratings = load("blind-documents.json"), load("reader-response.json")
    responses = {r["id"]: r for r in ratings}
    assert len(responses) == len(pairs) == len(ratings) == 8
    assert all(r["id"] in responses for r in pairs)
    totals = {}
    for axis in ("naturalness", "role_fit", "ownership"):
        scores = {"original": 0, "revised": 0, "tie": 0}
        for index, pair in enumerate(pairs):
            preference = responses[pair["id"]][axis]
            assert preference in {"X", "Y", "tie"}
            revised = "Y" if index % 2 else "X"
            label = (
                "tie" if preference == "tie" else "revised" if preference == revised else "original"
            )
            scores[label] += 1
        totals[axis] = scores
    data = load("results.json")
    edits = list(
        itertools.chain.from_iterable(result["wording_report"] for result in data.values())
    )
    applied = [e for e in edits if e["disposition"] == "verified"]
    for e in applied:
        assert checked_phrase(e["original"], e["proposed"]) == e["proposed"]
    scope = load("skill-comparison.json")
    toggles = {}
    for name, row in scope["skills"].items():
        verdicts = []
        for src, dst in zip(scope["input"].splitlines(), row["output"].splitlines(), strict=True):
            try:
                checked_phrase(src, dst)
            except ChironError:
                verdicts.append("owner_review")
            else:
                verdicts.append("unchanged" if src == dst else "verified")
        toggles[name] = verdicts
    source_files = [
        "portfolio.md",
        "request.json",
        "response.json",
        "results.json",
        "blind-documents.json",
        "reader-rubric.txt",
        "reader-response.json",
        "skill-comparison.json",
    ]
    return {
        "schema": "chiron.writing-study/1",
        "input_type": "synthetic, two employers; one common portfolio",
        "editor": "one live Work model session using selected installed skill instructions; no external paid API",
        "reader": "one fresh Work model session, eight pairs counterbalanced by document, no method labels; text only",
        "model_snapshot_sampling_tokens_and_cost": None,
        "tasks": len(data),
        "document_pairs": len(pairs),
        "visible_editable_phrase_occurrences": sum(
            len(t["phrases"]) for r in load("request.json").values() for t in r["tasks"]
        ),
        "proposals": len(edits),
        "dispositions": dict(Counter(e["disposition"] for e in edits)),
        "accepted_numeric_sequences_preserved": sum(
            re.findall(r"\d+", e["original"]) == re.findall(r"\d+", e["proposed"]) for e in applied
        ),
        "distinct_accepted_edits_with_numbers": len(
            {(e["original"], e["proposed"]) for e in applied if re.search(r"\d", e["original"])}
        ),
        "original_files_preserved": sum(r["original_files_preserved"] for r in data.values()),
        "revised_files_reopened_and_checked": sum(
            f["revised_phrases_all_present"]
            and f["file_hash_matches_manifest"]
            and f["company_role"]
            for r in data.values()
            for f in r["files"]
        ),
        "question_limits_checked": sum(len(r["question_answers"]) for r in data.values()),
        "model_paired_preferences": totals,
        "skill_comparison_line_dispositions": toggles,
        "human_edit_amount_before": None,
        "human_edit_amount_after": None,
        "human_reading_preference": None,
        "source_sha256": {n: digest((HERE / n).read_bytes()) for n in source_files},
    }


if __name__ == "__main__":
    print(json.dumps(summarize(), ensure_ascii=False, indent=2))

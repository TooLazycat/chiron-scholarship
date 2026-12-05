"""Measure a consenting owner's local A/B/C sessions on one frozen real job and portfolio."""

import argparse
import json
from pathlib import Path

from study import KINDS, dump, observe, observed, read_file, sha, text_change

ARMS = ("A", "B", "C")
FIELDS = {"notice", "profile", "role", "experience", "question", "attachment"}
METRICS = (
    "human_session_seconds_including_required_wait",
    "field_entry_events",
    "repeat_field_entries",
    "human_draft_to_final_edit",
)


def task_identity(notice, portfolio):
    contents = {
        "protocol": "owner-pilot-v1",
        "notice": sha(notice.read_bytes()),
        "portfolio": sorted(sha(p.read_bytes()) for p in portfolio),
        "documents": KINDS,
    }
    return {"task_sha256": sha(json.dumps(contents, sort_keys=True).encode())}


def score(arm, task, events, draft, final):
    metrics = dict.fromkeys(METRICS)
    if events is not None:
        observation = observed(events, arm, task=task, jobs=["job"], fields=FIELDS)
        metrics.update({key: observation[key] for key in METRICS[:3]})
    if draft is not None or final is not None:
        if events is None or draft is None or final is None or draft.resolve() == final.resolve():
            raise ValueError("Human edits require a finished observation and two distinct folders")
        edits = {}
        for kind in KINDS:
            before, after = (folder / f"{kind}.docx" for folder in (draft, final))
            if before.samefile(after):
                raise ValueError("Preserve the independent first draft before editing")
            edits[kind] = text_change(read_file(before), read_file(after))
        metrics["human_draft_to_final_edit"] = {
            "by_document": edits,
            **{k: sum(item[k] for item in edits.values()) for k in ("removed", "inserted")},
        }
    return {"arm": arm, **task, "metrics": metrics}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest="command", required=True)
    for command in ("observe", "score"):
        sub = subs.add_parser(command)
        sub.add_argument("arm", choices=ARMS)
        sub.add_argument("--notice", type=Path, required=True)
        sub.add_argument("--portfolio", type=Path, nargs="+", required=True)
        sub.add_argument("--log", type=Path, required=command == "observe")
        if command == "score":
            sub.add_argument("--human-edited-from", type=Path)
            sub.add_argument("--human-final", type=Path)
    compare = subs.add_parser("compare")
    compare.add_argument("reports", type=Path, nargs="+")
    args = parser.parse_args()
    if args.command == "compare":
        reports = [json.loads(p.read_bytes()) for p in args.reports]
        tasks = {r["task_sha256"] for r in reports}
        arms = [r["arm"] for r in reports]
        if len(tasks) != 1 or len(arms) != len(set(arms)) or not set(arms) <= set(ARMS):
            parser.error("Compare distinct arms using exactly the same notice and portfolio")
        dump({arm: next((r["metrics"] for r in reports if r["arm"] == arm), None) for arm in ARMS})
        return
    task = task_identity(args.notice, args.portfolio)
    if args.command == "observe":
        observe(args.arm, args.log, "job", task=task, fields=FIELDS)
    else:
        events = (
            [json.loads(line) for line in args.log.read_bytes().splitlines()] if args.log else None
        )
        dump(score(args.arm, task, events, args.human_edited_from, args.human_final))


if __name__ == "__main__":
    main()

"""Comparable local study of two synthetic applications. No network or real applicant data."""

import argparse
import hashlib
import json
import os
import time
import unicodedata
from collections import Counter
from difflib import SequenceMatcher
from pathlib import Path

HERE = Path(__file__).resolve().parent
PARENT = HERE.parent
FIXTURE = json.loads((PARENT / "tasks.json").read_bytes())
RUBRIC = json.loads((PARENT / "rubric.json").read_bytes())
JOBS = {t["key"]: t for t in FIXTURE["tasks"]}
KINDS = RUBRIC["document_kinds"]
DIMENSIONS = ("job_fit", "naturalness", "ownership", "layout")
REQUEST = (
    "이 기업의 채용 공고에 지원할 수 있도록 내 포트폴리오를 기반으로 "
    "이력서, 자기소개서, 직무기술서와 필요한 제출 서류를 준비해 줘."
)
FIELD_IDS = {
    "display",
    "enrollment",
    "track",
    *(
        f"{s}.{f}"
        for s in range(1, 5)
        for f in ("title", "role", "action", "individual_result", "team_result")
    ),
    *(f"{t}.{s}" for t in JOBS for s in ("notice", "q1", "q2")),
}


def sha(data):
    return hashlib.sha256(data).hexdigest()


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def dump(data, path=None):
    encoded = json.dumps(data, indent=2, ensure_ascii=False) + "\n"
    if path:
        with path.open("x", encoding="utf-8") as stream:
            stream.write(encoded)
    else:
        print(encoded, end="")


def compact(text):
    return "".join(unicodedata.normalize("NFC", text).split())


def brief():
    return {
        "request_per_notice": REQUEST,
        "deliverables_per_job": ["resume", "cover_letter", "experience", "portfolio"],
        "formats": ["docx", "pdf"],
        "boundary": "합성 자료만 사용합니다. 로컬 검토 단계에서 멈춥니다.",
        "portfolio_and_roles": FIXTURE,
        "common_notice_terms": {
            "required": "재학생",
            "process": "서류 검토 후 면접",
            "deadline": "2030-05-01 18:00 KST",
            "required_upload": "이력서 PDF",
            "url_pattern": "https://example.org/{key}",
        },
    }


def identity():
    return {
        "public_brief_sha256": sha(
            json.dumps(brief(), ensure_ascii=False, sort_keys=True).encode()
        ),
        "source_fixtures_sha256": {
            name: sha((PARENT / name).read_bytes()) for name in ("tasks.json", "rubric.json")
        },
    }


def observe(arm, path, job_order, *, task=None, fields=FIELD_IDS):
    """An observer records only field IDs. First prompt starts the clock."""
    with open(
        path, "x", encoding="utf-8", opener=lambda name, flags: os.open(name, flags, 0o600)
    ) as output:
        started = time.monotonic()
        events = []

        def record(event, **fields):
            row = {"event": event, "elapsed": round(time.monotonic() - started, 3), **fields}
            events.append(row)
            output.write(json.dumps(row) + "\n")
            output.flush()

        record("start", arm=arm, job_order=job_order, **(task if task is not None else identity()))
        print(
            "entry FIELD (IDs via fields), pause, resume, finish. Keep required tool waiting time running."
        )
        while True:
            command = input("> ").strip()
            paused = events[-1]["event"] == "pause"
            if command == "fields":
                print(" ".join(sorted(fields)))
            elif command == "pause" and not paused:
                record("pause")
            elif command == "resume" and paused:
                record("resume")
            elif command.startswith("entry ") and not paused and command[6:] in fields:
                record("entry", field=command[6:])
            elif command == "finish" and not paused:
                record("finish")
                return
            else:
                print("Use an available command. Field values and personal text are never logged.")


def observed(events, arm, *, task=None, jobs=JOBS, fields=FIELD_IDS):
    if len(events) < 2 or events[0]["event"] != "start" or events[-1]["event"] != "finish":
        raise ValueError("Incomplete observation: start and finish are required")
    first = events[0]
    expected = task if task is not None else identity()
    if first.get("arm") != arm or any(first.get(k) != v for k, v in expected.items()):
        raise ValueError("Observation arm or task fingerprint changed")
    if sorted(first["job_order"].split(",")) != sorted(jobs):
        raise ValueError("Observation does not match the scheduled jobs")
    counts = Counter()
    active, paused = 0.0, False
    previous = first["elapsed"]
    for index, row in enumerate(events[1:], 1):
        event, stamp = row["event"], row["elapsed"]
        if not isinstance(stamp, (float, int)) or not 0 <= previous <= stamp < 86400 * 7:
            raise ValueError("Invalid elapsed time")
        if not paused:
            active += stamp - previous
        if event == "pause" and not paused:
            paused = True
        elif event == "resume" and paused:
            paused = False
        elif event == "entry" and not paused and row.get("field") in fields:
            counts[row["field"]] += 1
        elif event != "finish" or paused or index != len(events) - 1:
            raise ValueError(f"Invalid observation transition at {index}")
        previous = stamp
    return {
        "human_session_seconds_including_required_wait": round(active, 3),
        "field_entry_events": counts.total(),
        "repeat_field_entries": sum(n - 1 for n in counts.values()),
        "job_order": first["job_order"],
    }


def read_file(path):
    if path.suffix == ".docx":
        from docx import Document
        from docx.oxml.ns import qn

        body = Document(path).element.body
        return "\n".join(p.text for p in body.iter(qn("w:p")))
    from pypdf import PdfReader

    return "\n".join(p.extract_text() or "" for p in PdfReader(path).pages)


def matched_answer(text, prompts, index, answer, fmt):
    # PDF wrapping inserts line breaks; Word retains the canonical answer including spaces.
    normalize = compact if fmt == "pdf" else lambda s: s.replace("\r\n", "\n")
    body = normalize(text)
    q1, q2 = (normalize(q) for q in prompts)
    if body.count(q1) != 1 or body.count(q2) != 1 or body.index(q1) >= body.index(q2):
        return False
    after = body.partition(q1)[2]
    first, _, second = after.partition(q2)
    return (first, second)[index].strip("\n") == normalize(answer)


def text_change(before, after):
    """Net character change from frozen first draft; not keystrokes or time."""
    a, b = (unicodedata.normalize("NFC", text.replace("\r\n", "\n")) for text in (before, after))
    if a == b:
        return {"removed": 0, "inserted": 0}
    ops = SequenceMatcher(None, a, b, autojunk=False).get_opcodes()
    return {
        "removed": sum(j - i for tag, i, j, _, _ in ops if tag != "equal"),
        "inserted": sum(j - i for tag, _, _, i, j in ops if tag != "equal"),
    }


def score(folder, *, arm, answers, draft=None, observation=None, review=None):
    checks, documents, revisions, digests = {}, {}, {}, {}
    for key, task in JOBS.items():
        doc_text = {}
        row = checks[key] = {"files": {}, "answers": {}}
        for kind in KINDS:
            for fmt in RUBRIC["formats"]:
                rel = f"{key}/{kind}.{fmt}"
                path = folder / rel
                entry = row["files"][f"{kind}.{fmt}"] = {
                    "present": path.is_file(),
                    "valid_target": False,
                }
                if not path.is_file():
                    continue
                digests[rel] = sha(path.read_bytes())
                try:
                    raw = read_file(path)
                except Exception as exc:
                    entry["unreadable"] = type(exc).__name__
                    continue
                doc_text[(kind, fmt)] = raw
                other = next(t for k, t in JOBS.items() if k != key)
                entry["valid_target"] = all(
                    compact(task[field]) in compact(raw) for field in ("company", "role")
                ) and not any(
                    compact(other[field]) in compact(raw) for field in ("company", "role")
                )
                documents[rel] = raw
                if fmt == "docx" and draft and (draft / rel).is_file():
                    revisions[rel] = text_change(read_file(draft / rel), raw)
        for i, unit, limit in ((1, "characters", 500), (2, "utf8_bytes", 1500)):
            q = f"q{i}"
            answer = answers.get(key, {}).get(q, "")
            if not isinstance(answer, str):
                raise ValueError("Store the exact answer text for each question")
            measured = len(answer if i == 1 else answer.encode("utf-8"))
            in_files = all(
                matched_answer(
                    doc_text.get(("cover_letter", fmt), ""), task["questions"], i - 1, answer, fmt
                )
                for fmt in RUBRIC["formats"]
            )
            row["answers"][q] = {
                "unit": unit,
                "measured": measured,
                "limit": limit,
                "present_in_both_within_limit": bool(compact(answer))
                and in_files
                and measured <= limit,
            }
    files_met = sum(v["valid_target"] for row in checks.values() for v in row["files"].values())
    answers_met = sum(
        v["present_in_both_within_limit"]
        for row in checks.values()
        for v in row["answers"].values()
    )
    metrics = {
        "required_output_checks": {"met": files_met + answers_met, "total": 20},
        "targeted_readable_files": {"met": files_met, "total": 16},
        "questions_within_limit_in_both_formats": {"met": answers_met, "total": 4},
        "human_session_seconds_including_required_wait": None,
        "field_entry_events": None,
        "repeat_field_entries": None,
        "human_draft_to_final_edit": None,
        "reviewed_factual_errors": None,
        "reviewed_unsupported_claims": None,
        "blind_quality_by_document": None,
    }
    if observation is not None:
        metrics.update(observed(observation, arm))
        if draft and len(revisions) == len(JOBS) * len(KINDS):
            metrics["human_draft_to_final_edit"] = {
                "method": "NFC DOCX body; SequenceMatcher character insertions/deletions across eight pairs; operator must attest all edits were human",
                "by_document": revisions,
                **{k: sum(v[k] for v in revisions.values()) for k in ("removed", "inserted")},
            }
    if review is not None:
        apply_review(review, digests, documents, metrics)
    return {"arm": arm, **identity(), "files_sha256": digests, "metrics": metrics, "tasks": checks}


def apply_review(review, digests, documents, metrics):
    if (
        len(documents) != 16
        or review.get("files_sha256") != digests
        or review.get("independent_blind_review") is not True
    ):
        raise ValueError("Review requires all 16 frozen files and an independent blind reader")
    sheets = review["documents"]
    if set(sheets) != {f"{job}/{kind}" for job in JOBS for kind in KINDS}:
        raise ValueError("Review all eight logical documents")
    issues = Counter()
    for key, sheet in sheets.items():
        if sheet.get("reviewed_entire_document") is not True:
            raise ValueError(f"Review incomplete for {key}")
        if set(sheet["ratings"]) != set(DIMENSIONS) or any(
            type(v) is not int or not 0 <= v <= 2 for v in sheet["ratings"].values()
        ):
            raise ValueError("Score each published dimension from 0 to 2")
        if not sheet["rationale"].strip():
            raise ValueError("Provide a rationale for the ratings")
        for item in sheet["issues"]:
            quote = compact(item["quote"])
            if (
                item["type"] not in {"contradicted", "unsupported"}
                or not quote
                or item.get("format") not in RUBRIC["formats"]
                or quote not in compact(documents[f"{key}.{item['format']}"])
                or not item["evidence"].strip()
            ):
                raise ValueError(
                    f"Each finding needs an exact excerpt and an evidence explanation in {key}"
                )
            issues[item["type"]] += 1
    metrics.update(
        reviewed_factual_errors=issues["contradicted"],
        reviewed_unsupported_claims=issues["unsupported"],
        blind_quality_by_document={k: v["ratings"] for k, v in sheets.items()},
    )


def review_sheet(folder):
    return {
        "independent_blind_review": False,
        "files_sha256": {
            f"{job}/{kind}.{fmt}": sha((folder / job / f"{kind}.{fmt}").read_bytes())
            for job in JOBS
            for kind in KINDS
            for fmt in RUBRIC["formats"]
        },
        "documents": {
            f"{job}/{kind}": {
                "reviewed_entire_document": False,
                "rationale": "",
                "issues": [],
                "ratings": dict.fromkeys(DIMENSIONS),
            }
            for job in JOBS
            for kind in KINDS
        },
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    subs = p.add_subparsers(dest="command", required=True)
    subs.add_parser("brief")
    observer = subs.add_parser("observe")
    observer.add_argument("arm", choices=("A", "B", "C"))
    observer.add_argument("output", type=Path)
    observer.add_argument("--order", choices=("wave,desk", "desk,wave"), required=True)
    sheet = subs.add_parser("review-sheet")
    sheet.add_argument("folder", type=Path)
    scorer = subs.add_parser("score")
    scorer.add_argument("arm", choices=("A", "B", "C"))
    scorer.add_argument("folder", type=Path)
    scorer.add_argument("--answers", type=Path, required=True)
    scorer.add_argument("--observation", type=Path)
    scorer.add_argument("--human-edited-from", type=Path)
    scorer.add_argument("--review", type=Path)
    args = p.parse_args()
    if args.command == "brief":
        dump(brief())
    elif args.command == "observe":
        observe(args.arm, args.output, args.order)
    elif args.command == "review-sheet":
        dump(review_sheet(args.folder))
    else:
        if args.human_edited_from and not args.observation:
            p.error("Document human editing with an observed session")
        events = (
            [json.loads(row) for row in args.observation.read_text().splitlines()]
            if args.observation
            else None
        )
        dump(
            score(
                args.folder,
                arm=args.arm,
                answers=read_json(args.answers),
                draft=args.human_edited_from,
                observation=events,
                review=read_json(args.review) if args.review else None,
            )
        )


if __name__ == "__main__":
    main()

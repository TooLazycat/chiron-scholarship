"""Locate actual unresolved-return sites in the frozen baseline's ordinary extraction path."""

import argparse
import hashlib
import json
import linecache
import sys
from collections import Counter
from pathlib import Path
from urllib.parse import urlsplit

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from measures import INPUT_SHA, frozen  # noqa: E402
from reproduce import INPUT, STUDY, TEAM, checkout  # noqa: E402


def tracer(traced, rows):
    def watch(frame, event, arg):
        if frame.f_code not in traced:
            return None
        if event == "return" and isinstance(arg, dict) and arg.get("kind") == "unparsed":
            text = frame.f_locals.get("value", frame.f_locals.get("text", ""))
            site = (
                frame.f_code.co_name,
                frame.f_lineno,
                linecache.getline(frame.f_code.co_filename, frame.f_lineno).strip(),
                hashlib.sha256(text.encode()).hexdigest(),
                len(text),
            )
            rows[site] += 1
        return watch

    return watch


def replay(engine, inputs):
    sys.path.insert(0, str(engine / "src"))
    from chiron.collectors.extraction import extract_detail
    from chiron.core import Record, Source, digest
    from chiron.notice_semantics import _condition, _parse_rule, condition_rule, exclusion_rule

    traced = {f.__code__ for f in (_parse_rule, _condition, condition_rule, exclusion_rule)}
    cases = {}
    for c in inputs["cases"]:
        url = c["official_url"]
        record = Record(c["id"], url, c["title"], ("scholarship",), url)
        source = Source(
            f"eval:{digest(url)[:12]}",
            "공식 평가 출처",
            "external",
            f"https://{urlsplit(url).hostname}/",
            "scholarship-evaluation",
            official=True,
        )
        rows = Counter()

        sys.settrace(tracer(traced, rows))
        try:
            result = extract_detail(
                record, c["body"], source=source, content_type=c["content_type"]
            )
        finally:
            sys.settrace(None)
        fields = result.record.storage()["evidence"]
        f = fields.get("required_rule", {})
        cases[c["id"]] = {
            "document_structure_issues": result.document.issues,
            "evidence_names_for_scope": [
                k
                for k in fields
                if k == "eligibility"
                or k.startswith("application_scope_")
                and k.endswith("_eligibility")
            ],
            "has_required_rule": bool(f.get("value")),
            "requirements_complete": result.record.requirements_complete,
            "return_sites_during_extraction": [
                {
                    "function": fun,
                    "source_line": ln,
                    "instruction": stmt,
                    "argument_sha256": digest,
                    "input_length": n,
                    "observations": times,
                }
                for (fun, ln, stmt, digest, n), times in rows.items()
            ],
        }
    return {
        "product_commit": engine.name,
        "input_sha256": INPUT_SHA,
        "source_file": "src/chiron/notice_semantics.py",
        "cases": cases,
    }


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--workdir", type=Path, required=True)
    cli.add_argument("--output", type=Path, required=True)
    a = cli.parse_args()
    a.workdir.mkdir(parents=True, exist_ok=True)
    reg = json.loads((HERE / "registration.json").read_bytes())
    base = checkout(a.workdir, reg["baseline"])
    team = checkout(a.workdir, TEAM)
    result = replay(base, frozen(team / STUDY / INPUT, INPUT_SHA))
    a.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

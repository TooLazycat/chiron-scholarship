"""Open a synthetic RC5 database, recapture a numbered list, then correct and withdraw it."""

import argparse
import hashlib
import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RC5 = "a8030068e379dba4885b11a1c6a3f74e0caa91e6"
PHASES = ("rc5", "reopen", "recapture", "correct", "withdraw")
FIXTURE = ROOT / "verification/v030rc5/experiment/development.inputs.json"


def observe(engine, data, phase):
    sys.path.insert(0, str(engine / "src"))
    from chiron.collectors.extraction import extract_detail
    from chiron.core import Health, Record, Scan, Source
    from chiron.matching import eligibility
    from chiron.opportunities import OpportunityStore

    case = next(c for c in json.loads(FIXTURE.read_bytes())["cases"] if c["id"] == "reed")
    url, title, body = case["official_url"], case["title"], case["body"]
    source = Source(
        "fixture:revisions", "합성 정정 시험", "external", url, "fixture", official=True
    )
    record = Record("reed", url, title, ("scholarship",), url)
    store = OpportunityStore(data)
    if phase != "reopen":
        if phase == "correct":
            body = body.replace("① 재학생", "① 졸업생")
        elif phase == "withdraw":
            body = title + "\n신청 자격은 추후 공지합니다."
        capture = extract_detail(record, body, source=source, content_type="text/plain")
        if not capture.identity_confirmed:
            raise ValueError("Official notice identity failed")
        store.apply(
            [
                Scan(
                    source,
                    Health.WORKING,
                    f"2026-12-02T0{PHASES.index(phase)}:00:00Z",
                    (capture.record,),
                    listing_parsed=True,
                    details_checked=1,
                    mode="fixture",
                )
            ]
        )
    row = store.get(record.key, history=True)
    verdicts = {s: eligibility(row, {"enrollment": s}) for s in ("enrolled", "leave", "graduated")}
    # rc5 has no per-node wire contract. Reopening an old row must not invent one.
    certificate = None
    if any(key.startswith("requirement_node_") for key in row["evidence"]):
        from chiron.document_certificate import document_certificate

        certificate = document_certificate(row)
    nodes = certificate["nodes"] if certificate else []
    sha = row["evidence"]["title"].get("content_sha256")
    return {
        "certified_nodes": [
            {"path": n["path"], "locator": n["locator"], "quote": n["quote"]} for n in nodes
        ],
        "node_sources_current": all(
            n["content_sha256"] == sha and n["url"] == url and n["quote"] in body
            for n in nodes
        ),
        "id": row["id"],
        "official_url": row["official_url"],
        "versions": len(row["versions"]),
        "document_sha256": row["evidence"]["title"].get("content_sha256"),
        "decisions": [v["decision"] for v in verdicts.values()],
        "complete": all(v["completeness"]["complete"] for v in verdicts.values()),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rc5", required=True, type=Path)
    parser.add_argument("--candidate", type=Path, default=ROOT)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--data", type=Path)
    parser.add_argument("--phase", choices=PHASES)
    args = parser.parse_args()
    if args.phase:
        if not args.data or not (args.data / ".test-only").is_file():
            parser.error("An isolated test directory is required")
        print(json.dumps(observe(args.candidate.resolve(), args.data, args.phase)))
        return

    def revision(engine):
        return subprocess.check_output(
            ["git", "-C", engine, "rev-parse", "HEAD"], text=True
        ).strip()

    if revision(args.rc5) != RC5:
        parser.error("Use the frozen rc5 product checkout")
    steps = {}
    with tempfile.TemporaryDirectory(prefix="chiron-numbered-revisions-") as folder:
        (Path(folder) / ".test-only").touch(exist_ok=False)
        for phase in PHASES:
            source = args.rc5 if phase == "rc5" else args.candidate
            lines = subprocess.check_output(
                [
                    sys.executable,
                    "-IB",
                    __file__,
                    "--rc5",
                    args.rc5,
                    "--candidate",
                    source,
                    "--data",
                    folder,
                    "--phase",
                    phase,
                ]
            )
            steps[phase] = json.loads(lines)
    held, yes, no = "NEEDS_VERIFICATION", "ELIGIBLE", "INELIGIBLE"
    valid = (
        steps["rc5"] == steps["reopen"]
        and steps["rc5"]["decisions"] == [held] * 3
        and steps["recapture"]["decisions"] == [yes, yes, no]
        and steps["recapture"]["complete"]
        and steps["correct"]["decisions"] == [no, yes, yes]
        and steps["correct"]["complete"]
        and all(step["node_sources_current"] for step in steps.values())
        and all(len(steps[phase]["certified_nodes"]) == 3 for phase in ("recapture", "correct"))
        and len({n["locator"] for n in steps["recapture"]["certified_nodes"]}) == 3
        and not steps["withdraw"]["certified_nodes"]
        and steps["correct"]["document_sha256"] != steps["recapture"]["document_sha256"]
        and steps["withdraw"]["decisions"] == [held] * 3
        and not steps["withdraw"]["complete"]
        and len({r["id"] for r in steps.values()})
        == len({r["official_url"] for r in steps.values()})
        == 1
        and [v["versions"] for v in steps.values()] == [1, 1, 2, 3, 4]
    )
    report = {
        "writer": RC5,
        "reader": revision(args.candidate),
        "passed": valid,
        "input_sha256": hashlib.sha256(FIXTURE.read_bytes()).hexdigest(),
        "profiles_in_order": ["enrolled", "leave", "graduated"],
        "steps": steps,
    }
    if args.output:
        with args.output.open("x", encoding="utf-8") as out:
            json.dump(report, out, indent=2, ensure_ascii=False)
            out.write("\n")
    else:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if valid else 1


if __name__ == "__main__":
    sys.exit(main())

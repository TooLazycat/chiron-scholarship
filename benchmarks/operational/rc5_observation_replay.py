"""Replay a retained RC4 eligibility observation, a new observation, and its correction."""

import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path

RC4 = "1069369ab65fe3def0ab51fe616a759306e65278"
ROOT = Path(__file__).resolve().parents[2]
TITLE = "합성 자격 재확인"
URL = "https://example.edu/rc5/persistence"
OR = "지원 자격: 재학생 또는 휴학생"
CLOSED = "지원 자격은 위 한 가지가 전부이며 추가 요건, 제외 기준, 첨부 서류는 없습니다."


def probe(engine, folder, phase):
    sys.path.insert(0, str(engine / "src"))
    from chiron.collectors.extraction import extract_detail
    from chiron.core import Health, Record, Scan, Source
    from chiron.matching import eligibility
    from chiron.service import Chiron

    store = Chiron(folder).public
    board = Source(
        "fixture:revision",
        "합성 게시판",
        "university",
        URL,
        "rc5-replay",
        "test-campus",
        official=True,
    )
    seed = Record("entry", URL, TITLE, ("scholarship",), URL)
    if phase != "reopen":
        body = "\n".join([TITLE, OR, CLOSED] if phase != "revised" else [TITLE, OR])
        record = extract_detail(seed, body, source=board, content_type="text/plain").record
        times = {"original": "00", "recaptured": "01", "revised": "02"}
        store.apply(
            [
                Scan(
                    board,
                    Health.WORKING,
                    f"2026-12-01T{times[phase]}:00:00Z",
                    (record,),
                    pages_scanned=1,
                    page_limit=1,
                    listing_parsed=True,
                    mode="fixture",
                )
            ]
        )
    observed = store.get(seed.key, history=True)
    return {
        "identity": [observed["id"], observed["official_url"]],
        "complete": observed["requirements_complete"],
        "history_count": len(observed["versions"]),
        "attested": "requirements_attestation" in observed["evidence"],
        "decisions": {
            status: eligibility(observed, {"enrollment": status})["decision"]
            for status in ("enrolled", "leave", "graduated")
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rc4", type=Path, required=True)
    parser.add_argument("--candidate", type=Path, default=ROOT)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--step", choices=("original", "reopen", "recaptured", "revised"))
    parser.add_argument("--scratch", type=Path)
    args = parser.parse_args()
    if args.step:
        if not args.scratch or not (args.scratch / ".rc5-replay").is_file():
            parser.error("This step requires the isolated replay directory")
        print(json.dumps(probe(args.candidate.resolve(), args.scratch, args.step)))
        return
    old = subprocess.check_output(["git", "-C", args.rc4, "rev-parse", "HEAD"], text=True).strip()
    if old != RC4:
        parser.error("Use the pinned RC4 product checkout")
    for source in (args.rc4, args.candidate):
        if subprocess.check_output(["git", "-C", source, "status", "--porcelain", "--", "src"]):
            parser.error("Record results only from a committed product source")
    candidate = subprocess.check_output(
        ["git", "-C", args.candidate, "rev-parse", "HEAD"], text=True
    ).strip()
    results = {}
    with tempfile.TemporaryDirectory(prefix="chiron-rc5-replay-") as scratch:
        (Path(scratch) / ".rc5-replay").touch(exist_ok=False)
        for step in ("original", "reopen", "recaptured", "revised"):
            source = args.rc4 if step == "original" else args.candidate
            response = subprocess.check_output(
                [
                    sys.executable,
                    "-I",
                    "-B",
                    __file__,
                    "--step",
                    step,
                    "--scratch",
                    scratch,
                    "--rc4",
                    args.rc4,
                    "--candidate",
                    source,
                ]
            )
            results[step] = json.loads(response)
    same_id = len({tuple(row["identity"]) for row in results.values()}) == 1
    labels = ("enrolled", "leave")
    ok = (
        same_id
        and results["original"] == results["reopen"]
        and all(results["original"]["decisions"][s] == "NEEDS_VERIFICATION" for s in labels)
        and all(results["recaptured"]["decisions"][s] == "ELIGIBLE" for s in labels)
        and all(results["revised"]["decisions"][s] == "NEEDS_VERIFICATION" for s in labels)
        and all(r["decisions"]["graduated"] == "INELIGIBLE" for r in results.values())
        and results["recaptured"]["attested"]
        and not results["revised"]["attested"]
        and [r["history_count"] for r in results.values()] == [1, 1, 2, 3]
    )
    report = {
        "scope": "synthetic offline SQLite revision replay",
        "baseline": old,
        "candidate": candidate,
        "identity_preserved": same_id,
        "steps": results,
        "passed": ok,
    }
    data = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    if args.output:
        with args.output.open("x", encoding="utf-8") as file:
            file.write(data)
    else:
        print(data, end="")
    raise SystemExit(0 if ok else 1)


if __name__ == "__main__":
    main()

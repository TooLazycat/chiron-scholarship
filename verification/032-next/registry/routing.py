"""Compare the real collector, scan store and monitor in fresh databases on two committed products."""

import argparse
import hashlib
import io
import json
import subprocess
import sys
import tarfile
from base64 import b64encode
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[3]
BEFORE = "25405d88857bc5b68573e7e3b9ecf6786e2ee901"
SAMPLE = "ff3faae938610fcfbedc21c27c507ca0cc038b44872b65d10fcad0b55af67ba2"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def probe(product, sample, data):
    sys.path.insert(0, str(product / "src"))
    from chiron.cli import execute, parser
    from chiron.collection_admin import Capture
    from chiron.collectors.runtime import run_collection
    from chiron.core import Source
    from chiron.opportunities import OpportunityStore

    home = "https://example.org/board"
    detail, attached = home + "/101", "https://example.org/forms/notice.hwp"
    title = "학부 장학생 모집 안내"
    source = Source("panel", "격리 시험", "external", home, "board-rule")
    rss = "<rss><channel><title>마감</title><item>"
    atom = '<feed xmlns="http://www.w3.org/2005/Atom"><title>마감</title><entry>'
    index = json.dumps({"items": [{"title": title, "url": detail}], "total": 1})
    body = f'<article><h1>{title}</h1><p>지원 자격과 접수 마감일을 확인하세요. <a href="{attached}">모집요강.hwp</a></p></article>'
    binary = sample.read_bytes()
    if sha(binary) != SAMPLE:
        raise ValueError("Expected upstream sample-5017.hwp with the reviewed fingerprint")
    config = {"format": "json", "items": "items", "title": "title", "url": "url", "total": "total"}
    cases = [
        (
            "rss",
            {"format": "rss"},
            Capture({home: {"body": rss, "media_type": "application/rss+xml"}}),
        ),
        (
            "atom",
            {"format": "atom"},
            Capture({home: {"body": atom, "media_type": "application/atom+xml"}}),
        ),
        (
            "hwp",
            config,
            Capture(
                {home: {"body": index, "media_type": "application/json"}, detail: body},
                {
                    attached: {
                        "base64": b64encode(binary).decode("ascii"),
                        "media_type": "application/octet-stream",
                    }
                },
            ),
        ),
    ]
    observations = {}
    for name, rule, fetch in cases:
        # RSS and Atom exercise the same receipt cache. HWP gets a separate DB.
        directory = data / ("feed" if name in ("rss", "atom") else "hwp")
        store = OpportunityStore(directory)
        scan, report = run_collection(
            source,
            rule,
            fetch,
            mode="fixture",
            max_pages=1,
            max_details=1,
            max_attachments=1,
            retries=0,
        )
        (stored,) = store.apply([scan])
        monitor = execute(
            parser().parse_args(
                [
                    "--data-dir",
                    str(directory),
                    "skill-monitor",
                    "--registry",
                    str(product / "configs/skill_registry.json"),
                    "--mode",
                    "fixture",
                ]
            )
        )
        observations[name] = {
            "scan_id": stored["run_id"],
            "scan_code": scan.failure_code,
            "stage_diagnostics": report["failures"],
            "candidates": {
                s["code"]: [c["name"] for c in s["candidates"]] for s in monitor["signals"]
            },
            "evaluations_started": monitor["evaluations_started"],
            "runs": monitor["runs"],
        }
        for run in monitor["runs"]:
            info = execute(
                parser().parse_args(
                    [
                        "--data-dir",
                        str(directory),
                        "skill-inspect",
                        run["name"],
                        "--registry",
                        str(product / "configs/skill_registry.json"),
                    ]
                )
            )
            (receipt,) = info["recent_monitor_runs"]
            run["comparison"] = receipt["result"]
            run["review_state"] = info["state"]
    return {
        "input_sha256": {
            n: sha(v.encode())
            for n, v in {"rss": rss, "atom": atom, "hwp_listing": index, "hwp_detail": body}.items()
        }
        | {"hwp": SAMPLE},
        "observations": observations,
    }


def compare(sample):
    after = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    result = {}
    with TemporaryDirectory(prefix="chiron-032-routing-") as t:
        scratch = Path(t)
        for name, commit in (("before", BEFORE), ("after", after)):
            checkout = scratch / name
            archive = subprocess.check_output(
                ["git", "archive", commit, "src", "configs", "run_chiron.py"], cwd=ROOT
            )
            with tarfile.open(fileobj=io.BytesIO(archive)) as sources:
                sources.extractall(checkout, filter="data")
            output = subprocess.check_output(
                [
                    sys.executable,
                    "-I",
                    "-B",
                    __file__,
                    "--probe",
                    str(checkout),
                    "--hwp-file",
                    str(sample.resolve()),
                    "--data",
                    str(scratch / f"db-{name}"),
                ],
                text=True,
                cwd=scratch,
                env={"HOME": str(scratch), "TMPDIR": str(scratch)},
                timeout=90,
            )
            result[name] = {"commit": commit, **json.loads(output)}
    if result["before"]["input_sha256"] != result["after"]["input_sha256"]:
        raise ValueError("Study inputs differ")
    first = result["before"]["observations"]
    second = result["after"]["observations"]
    assert all(first[name]["evaluations_started"] == 0 for name in ("rss", "atom"))
    assert first["hwp"]["runs"][0]["name"] == "pypdf"
    assert second["rss"]["evaluations_started"] == 1 and second["atom"]["evaluations_started"] == 0
    assert second["rss"]["runs"][0]["name"] == "defusedxml"
    assert second["rss"]["runs"][0]["comparison"]["candidate_passed"] == 4
    assert (
        second["hwp"]["candidates"] == {"HWP_UNSUPPORTED": ["pyhwp"]} and not second["hwp"]["runs"]
    )
    return {
        "measured_at": datetime.now(UTC).isoformat(),
        "hwp_evidence": "verification/032-next/documents/hwp5.json",
        "scope": "Authored truncated XML and listing/detail, upstream HWP5 file. Offline source replay in temporary public databases.",
        **result,
    }


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("--hwp-file", required=True, type=Path)
    cli.add_argument("--output", type=Path)
    cli.add_argument("--probe", type=Path)
    cli.add_argument("--data", type=Path)
    args = cli.parse_args()
    if args.probe:
        print(json.dumps(probe(args.probe, args.hwp_file, args.data), ensure_ascii=False))
    else:
        study = compare(args.hwp_file)
        with args.output.open("x", encoding="utf-8") as target:
            json.dump(study, target, ensure_ascii=False, indent=2)
            target.write("\n")

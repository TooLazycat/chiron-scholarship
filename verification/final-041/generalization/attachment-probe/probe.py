"""고정 후보에서 연세대 대학원 상세 HTML과 영문 요강 PDF 한 건을 오프라인 재생한다."""

import argparse
import hashlib
import io
import json
import subprocess
import sys
import tempfile
from datetime import datetime
from importlib.metadata import version
from pathlib import Path
from urllib.parse import urlsplit
from zipfile import ZipFile

STUDY = Path(__file__).resolve().parents[1]
ROOT = STUDY.parents[2]
PRODUCT = "e545442572fce8cf4b062d649ef28f3b4b72e9b5"
MANIFEST = "612b8ec77888d4caea0579ff678f53f24394e663534c2985f24dd413cf4dde48"


def load_bytes(folder, relative, expected):
    path = (folder / relative).resolve()
    if not path.is_relative_to(folder):
        raise ValueError("보관 폴더 밖의 파일입니다.")
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != expected:
        raise ValueError("등록한 원본과 파일 지문이 다릅니다.")
    return data


def run(folder, db):
    from chiron.collectors.attachments import parse_attachment
    from chiron.collectors.extraction import extract_attachment, extract_detail
    from chiron.core import ChironError, Evidence, EvidenceStatus, Health, Record, Scan, Source
    from chiron.matching import deadline_state
    from chiron.opportunities import OpportunityStore
    from chiron.scholarship import application_window

    manifest = json.loads(load_bytes(STUDY, "sources.json", MANIFEST))
    case = next(c for c in manifest["cases"] if c["id"] == "yonsei-admission")
    attachment = next(a for a in case["attachments"] if a["index"] == 1)
    html = load_bytes(folder, case["raw_html_file"], case["raw_html_sha256"])
    pdf = load_bytes(folder, attachment["raw_file"], attachment["sha256"])
    url = case["official_url"]
    host = urlsplit(url).netloc
    source = Source(
        "yonsei-admission", host, "external", f"https://{host}/", "replay", official=True
    )
    evidence = {
        "published_at": Evidence(
            case["published_at"],
            url,
            case["publication_locator"],
            "official-publication-date",
            EvidenceStatus.VERIFIED,
            "date",
        )
    }
    record = Record(case["id"], url, case["title"], ("general",), url, evidence=evidence)
    detail = extract_detail(record, html, source=source, page_url=url)
    linked = any(a.url == attachment["url"] for a in detail.attachments)
    record = detail.record
    report = {
        "product": PRODUCT,
        "case": case["id"],
        "as_of": manifest["as_of"],
        "raw_html_sha256": case["raw_html_sha256"],
        "pdf_sha256": attachment["sha256"],
        "pdf_bytes": len(pdf),
        "installed_pypdf": version("pypdf"),
        "system": sys.platform,
        "detail": {
            "identity_confirmed": detail.identity_confirmed,
            "parsed": detail.parsed,
            "warnings": list(detail.warnings),
            "attachments_discovered": len(detail.attachments),
            "registered_english_pdf_discovered": linked,
        },
        "pdf": {"calls": 1, "parsed": False},
        "binding": {"attempted": False},
        "model_calls": 0,
        "network_calls": 0,
    }
    # The separately preserved bytes also test decoding when discovery stops early.
    # No synthetic link is added to the evidence used by extract_attachment.
    try:
        document = parse_attachment(
            pdf, filename=attachment["name"], content_type=attachment["media_type"]
        )
    except ChironError as exc:
        report["pdf"]["error"] = exc.code
    else:
        p2 = [line for line in document.lines if line.locator.startswith("PDF p2 ")]
        report["pdf"].update(
            parsed=True,
            backend=document.parser,
            lines=len(document.lines),
            page_2_lines=len(p2),
            page_2_contains_kst=any("KST" in line.text for line in p2),
        )
        captured = extract_attachment(record, document, url=attachment["final_url"], source=source)
        report["binding"] = {
            "attempted": True,
            "parsed": captured.parsed,
            "identity_confirmed": captured.identity_confirmed,
            "warnings": list(captured.warnings),
        }
        if captured.parsed and linked and detail.identity_confirmed and detail.parsed:
            record = captured.record
    store = OpportunityStore(db)
    store.apply(
        [
            Scan(
                source,
                Health.PARTIAL,
                case["observed_at"],
                (record,),
                items_seen=1,
                details_checked=int(detail.parsed and detail.identity_confirmed),
                mode="live_snapshot",
            )
        ]
    )
    item = store.get(record.key)
    clock = datetime.fromisoformat(manifest["as_of"])
    report["availability"] = {
        "window": application_window(item, clock),
        "deadline_state": deadline_state(item, clock),
        "fields": {
            name: {
                k: item["evidence"].get(name, {}).get(k) for k in ("value", "status", "precision")
            }
            for name in ("starts_at", "deadline_at")
        },
    }
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture_folder", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    archive = subprocess.check_output(
        ["git", "archive", "--format=zip", PRODUCT, "src/chiron"], cwd=ROOT
    )
    with tempfile.TemporaryDirectory() as directory:
        tmp = Path(directory)
        with ZipFile(io.BytesIO(archive)) as frozen:
            frozen.extractall(tmp)
        sys.path.insert(0, str(tmp / "src"))
        result = run(args.capture_folder.resolve(), tmp / "db")
    with args.output.open("x", encoding="utf-8") as stream:
        stream.write(json.dumps(result, ensure_ascii=False, indent=2) + "\n")

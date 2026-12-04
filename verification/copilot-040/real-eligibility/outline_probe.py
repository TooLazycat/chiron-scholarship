"""Compare identical synthetic formats and the 10 public development outlines.

Run from the repository, with PYTHONPATH set to one desired engine's src directory.
The sole git object read for fixture data is the team's public development input.
"""

import hashlib
import io
import json
import subprocess
import zipfile
from collections import Counter
from pathlib import Path
from urllib.parse import urlsplit

from chiron.collectors import document_structure, extraction
from chiron.collectors.attachments import parse_attachment
from chiron.collectors.document_structure import document_view
from chiron.collectors.extraction import extract_detail
from chiron.core import ChironError, Record, Source, digest

TEAM = "5ca95c1548d5e4cb5c5f9648c507515739da7884"
DEV = "benchmarks/scholarship/real-notices/development.real.inputs.json"
LAYOUT = ["1. 지원자격", "가. 재학생", "나. 성적 기준", "2. 제출서류"]


def article(key, url, title, body, content_type):
    record = Record(key, url, title, ("scholarship",), url)
    origin = Source(
        f"eval:{digest(url)[:12]}",
        "공식 평가 출처",
        "external",
        f"https://{urlsplit(url).hostname}/",
        "scholarship-evaluation",
        official=True,
    )
    return extract_detail(record, body, source=origin, content_type=content_type).document


def outline(view):
    return {
        "issues": view.issues,
        "items": [[b.value, b.depth, b.parent, b.ordinal] for b in view.blocks if b.kind == "item"],
    }


def samples():
    key, url, title = "sample", "https://example.edu/42", "합성 공고"
    plain = article(key, url, title, "\n".join([title, *LAYOUT]), "text/plain")
    html = article(
        key,
        url,
        title,
        f"<article><h1>{title}</h1><ol><li>지원자격<ol><li>재학생</li><li>성적 기준</li>"
        "</ol></li><li>제출서류</li></ol></article>",
        "text/html",
    )
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as archive:
        archive.writestr(
            "Contents/section0.xml",
            "<sec>" + "".join(f"<p><t>{s}</t></p>" for s in LAYOUT) + "</sec>",
        )
    file = parse_attachment(out.getvalue(), filename="synthetic.hwpx")
    office = document_view(
        file.lines, notice_id=key, url=url, content_sha256=file.content_sha256, title=title
    )
    try:
        parse_attachment(bytes.fromhex("d0cf11e0a1b11ae1"), filename="synthetic.hwp")
    except ChironError as exc:
        legacy = {"code": exc.code, "cause": exc.diagnostic_cause}
    else:
        raise AssertionError("Legacy HWP signature-only fixture unexpectedly parsed")
    return {
        "plain": outline(plain),
        "hwpx": outline(office),
        "semantic_html": outline(html),
        "legacy_hwp_signature": legacy,
    }


def main():
    data = subprocess.check_output(["git", "show", f"{TEAM}:{DEV}"])
    reports = {}
    for c in json.loads(data)["cases"]:
        doc = article(
            c["id"], c["official_url"], c["title"], c["body"], c.get("content_type", "text/plain")
        )
        reports[c["id"]] = {
            "issues": doc.issues,
            "items": sum(b.kind == "item" for b in doc.blocks),
        }
    print(
        json.dumps(
            {
                "development_sha256": hashlib.sha256(data).hexdigest(),
                "modules_sha256": {
                    m.__name__: hashlib.sha256(Path(m.__file__).read_bytes()).hexdigest()
                    for m in (document_structure, extraction)
                },
                "synthetic_formats": samples(),
                "development": reports,
                "issue_counts": Counter(
                    issue for case in reports.values() for issue in case["issues"]
                ),
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()

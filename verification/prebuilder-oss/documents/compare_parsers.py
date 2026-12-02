"""Cold-process comparison on fixed authored documents. No publisher or career DB is opened."""

import argparse
import hashlib
import io
import json
import os
import platform
import resource
import statistics
import subprocess
import sys
import tempfile
import time
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
ALPHA = "13a8d814a75d58b34c5c038f580eb86c543a6747"
TITLE = "지원 안내"
KOREAN = "접수 마감: 2027년 1월 15일 17:00"
EXPECTED_CELLS = [["Type", "Credit"], ["A", "12"]]


def digest(data):
    return hashlib.sha256(data).hexdigest()


def authored_pdf():
    # Standard font, two numbered list items, a footer, and four physically ruled cells.
    def label(x, y, value):
        return f"BT /F1 12 Tf {x} {y} Td ({value}) Tj ET\n"

    page1 = label(40, 760, "1. Current students") + label(40, 730, "2. Approved leave")
    page1 += label(40, 40, "Footnote: Apply once.")
    shape = (
        "40 720 m 240 720 l 240 640 l 40 640 l h S\n140 720 m 140 640 l S\n40 680 m 240 680 l S\n"
    )
    page2 = (
        shape
        + label(50, 695, "Type")
        + label(150, 695, "Credit")
        + label(50, 655, "A")
        + label(150, 655, "12")
    )
    objects = [
        "<< /Type /Catalog /Pages 2 0 R >>",
        "<< /Type /Pages /Count 2 /Kids [3 0 R 4 0 R] >>",
    ]
    for content in (6, 7):
        objects.append(
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 5 0 R >> >> /Contents {content} 0 R >>"
        )
    objects.append("<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    for page in (page1, page2):
        objects.append(f"<< /Length {len(page)} >>\nstream\n{page}endstream")
    data = bytearray(b"%PDF-1.4\n")
    starts = [0]
    for number, obj in enumerate(objects, 1):
        starts.append(len(data))
        data.extend(f"{number} 0 obj\n{obj}\nendobj\n".encode())
    xref = len(data)
    data.extend(f"xref\n0 {len(starts)}\n0000000000 65535 f \n".encode())
    for offset in starts[1:]:
        data.extend(f"{offset:010} 00000 n \n".encode())
    data.extend(
        f"trailer << /Size {len(starts)} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    )
    return bytes(data)


def make_inputs(folder):
    bodies = {
        "layout.pdf": authored_pdf(),
        "korean.pdf": (ROOT / "tests/fixtures/portable-korean-notice.pdf").read_bytes(),
        "image.pdf": (ROOT / "tests/fixtures/portable-image-only.pdf").read_bytes(),
        "scope.html": (
            f"<article><h1>{TITLE}</h1><ol><li>재학생</li><li>휴학생</li></ol>"
            "<table><tr><td>유형</td><td>기준</td></tr><tr><td>A</td><td>12학점</td></tr></table>"
            "<p>※ 각주: 중복 신청 불가</p></article>"
        ).encode(),
    }
    with io.BytesIO() as buffer:
        with zipfile.ZipFile(buffer, "w") as archive:
            # Fix ZIP timestamp for reproducible input identity.
            archive.writestr(
                zipfile.ZipInfo("Contents/section0.xml", (2026, 1, 1, 0, 0, 0)),
                "<sec><p><t>1. 재학생</t></p><p><t>2. 휴학생</t></p><tbl><tr><tc><p><t>유형</t></p></tc>"
                "<tc><p><t>기준</t></p></tc></tr><tr><tc><p><t>A</t></p></tc><tc><p><t>12학점</t></p></tc></tr>"
                "</tbl><p><footNote><p><t>중복 신청 불가</t></p></footNote></p></sec>",
            )
        bodies["scope.hwpx"] = buffer.getvalue()
    for name, data in bodies.items():
        (folder / name).write_bytes(data)
    return {name: digest(data) for name, data in bodies.items()}


def pdf_checks(pages, cells, ocr_required):
    layout, korean = pages["layout"], pages["korean"]
    return {
        "pdf_korean_deadline_on_first_page": bool(korean and KOREAN in korean[0]),
        "pdf_list_items_in_reading_order": bool(
            layout
            and "1. Current students" in layout[0]
            and "2. Approved leave" in layout[0]
            and layout[0].index("1. Current") < layout[0].index("2. Approved")
        ),
        "pdf_footnote_on_first_page_only": len(layout) == 2
        and "Footnote: Apply once." in layout[0]
        and "Footnote: Apply once." not in layout[1],
        "pdf_second_page_contains_table_text": len(layout) == 2
        and all(text in layout[1] for row in EXPECTED_CELLS for text in row),
        "pdf_supplies_structured_table_cells": cells == EXPECTED_CELLS,
        "image_only_explicit_ocr_required": ocr_required,
    }


def structure_checks(name, view):
    return {
        name + "_list": [b.value for b in view.blocks if b.kind == "item"] == ["재학생", "휴학생"],
        name + "_table": [[cell.text for cell in b.cells] for b in view.blocks if b.cells]
        == [["유형", "기준"], ["A", "12학점"]],
        name + "_footnote": any(
            b.kind == "footnote" and "중복 신청 불가" in b.text for b in view.blocks
        ),
        name + "_cited_rows": all(b.locator for b in view.blocks) and bool(view.blocks),
    }


def chiron_worker(args):
    sys.path.insert(0, str(args.engine / "src"))
    from chiron.collectors.attachments import parse_attachment
    from chiron.core import ChironError

    pages = {}
    ocr = False
    for name in ("layout", "korean", "image"):
        try:
            doc = parse_attachment(
                (args.folder / (name + ".pdf")).read_bytes(),
                filename=name + ".pdf",
                pdf_backend="pypdf",
            )
        except ChironError as exc:
            if name != "image":
                raise
            ocr = exc.code == "ATTACHMENT_OCR_REQUIRED"
            continue
        observed = {}
        for line in doc.lines:
            page = int(line.locator.split()[1][1:])
            observed.setdefault(page, []).append(line.text)
        pages[name] = ["\n".join(lines) for _, lines in sorted(observed.items())]
    return pdf_checks(pages, None, ocr)


def chiron_structure(args):
    sys.path.insert(0, str(args.engine / "src"))
    from chiron.collectors.attachments import parse_attachment
    from chiron.collectors.document_structure import document_view
    from chiron.collectors.extraction import extract_detail
    from chiron.core import Record, Source

    url = "https://example.edu/test/1"
    source = Source("dev:parser", "합성", "external", url, "fixture", official=True)
    record = Record("1", url, TITLE, ("scholarship",), url)
    html = extract_detail(record, (args.folder / "scope.html").read_text(), source=source).document
    if args.backend == "chiron_html":
        return structure_checks("html", html)
    body = (args.folder / "scope.hwpx").read_bytes()
    office = parse_attachment(body, filename="scope.hwpx")
    hwpx = document_view(
        office.lines, notice_id="test", url=url, title=TITLE, content_sha256=digest(body)
    )
    return structure_checks("html", html) | structure_checks("hwpx", hwpx)


def docling_html(args):
    from docling.backend.html_backend import HTMLDocumentBackend
    from docling.datamodel.backend_options import HTMLBackendOptions
    from docling.datamodel.base_models import InputFormat
    from docling.datamodel.document import InputDocument

    options = HTMLBackendOptions(
        enable_remote_fetch=False, enable_local_fetch=False, render_page=False
    )
    source = InputDocument(
        args.folder / "scope.html", InputFormat.HTML, HTMLDocumentBackend, options
    )
    if not source.valid or not isinstance(source._backend, HTMLDocumentBackend):
        raise ValueError("Docling could not open the authored HTML")
    try:
        doc = source._backend.convert()
        labels = [(item.label.value, item.text) for item in doc.texts]
        checks = {
            "html_list": [text for label, text in labels if label == "list_item"]
            == ["재학생", "휴학생"],
            "html_table": len(doc.tables) == 1
            and [[cell.text for cell in row] for row in doc.tables[0].data.grid]
            == [["유형", "기준"], ["A", "12학점"]],
            "html_footnote": any(
                label == "footnote" and "중복 신청 불가" in text for label, text in labels
            ),
            "html_cited_rows": bool(doc.texts)
            and all(item.prov for item in [*doc.texts, *doc.tables]),
        }
        observed = {
            "text_labels": labels,
            "structured_table_count": len(doc.tables),
            "page_count": len(doc.pages),
            "source_locations": sum(bool(item.prov) for item in [*doc.texts, *doc.tables]),
            "markdown": doc.export_to_markdown(),
        }
        return checks, observed
    finally:
        source.release()


def candidate_worker(args):
    pages = {}
    table = None
    if args.backend == "pdfplumber":
        import pdfplumber

        for name in ("layout", "korean", "image"):
            with pdfplumber.open(args.folder / (name + ".pdf")) as document:
                pages[name] = [page.extract_text() for page in document.pages]
                if name == "layout":
                    table = document.pages[1].extract_table()
    else:
        for name in ("layout", "korean", "image"):
            result = subprocess.run(
                [
                    str(args.poppler),
                    "-layout",
                    "-enc",
                    "UTF-8",
                    str(args.folder / (name + ".pdf")),
                    "-",
                ],
                check=True,
                capture_output=True,
                timeout=10,
            )
            pages[name] = result.stdout.decode().rstrip("\f").split("\f")
    # An empty extraction alone cannot distinguish a genuinely blank page from an OCR requirement.
    return pdf_checks(pages, table, False)


def run_worker(args):
    observed = {}
    if args.backend == "docling_html":
        checks, observed = docling_html(args)
    elif args.backend in ("chiron_markup", "chiron_html"):
        checks = chiron_structure(args)
    elif args.backend == "chiron":
        checks = chiron_worker(args)
    else:
        checks = candidate_worker(args)
    rss = max(
        resource.getrusage(who).ru_maxrss
        for who in (resource.RUSAGE_SELF, resource.RUSAGE_CHILDREN)
    )
    unit = 1 if sys.platform == "darwin" else 1024
    print(
        json.dumps(
            {
                "checks": checks,
                "observed": observed,
                "peak_process_rss_bytes": int(rss * unit),
                "python": sys.version.split()[0],
            }
        )
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--alpha", type=Path)
    parser.add_argument("--candidate-python", type=Path)
    parser.add_argument("--poppler", type=Path)
    parser.add_argument("--docling-python", type=Path, help="Run only the paired HTML comparison")
    parser.add_argument("--output", type=Path)
    parser.add_argument(
        "--backend",
        choices=("chiron", "chiron_markup", "chiron_html", "docling_html", "pdfplumber", "poppler"),
    )
    parser.add_argument("--engine", type=Path)
    parser.add_argument("--folder", type=Path)
    args = parser.parse_args()
    if args.backend:
        return run_worker(args)
    if not args.alpha or not args.output:
        parser.error("supply alpha and output")
    if not args.docling_python and not (args.candidate_python and args.poppler):
        parser.error("supply either docling-python or both candidate-python and poppler")
    if (
        subprocess.check_output(["git", "-C", args.alpha, "rev-parse", "HEAD"], text=True).strip()
        != ALPHA
    ):
        parser.error("baseline must be the published product")
    with tempfile.TemporaryDirectory(prefix="chiron-parser-eval-") as scratch:
        root = Path(scratch)
        results = {}
        hashes = make_inputs(root)
        env = {
            "HOME": scratch,
            "TMPDIR": scratch,
            "PATH": os.defpath,
            "LC_ALL": "C",
        }
        routes = (
            ("v0.3.1", "chiron", args.alpha, sys.executable),
            ("development", "chiron", ROOT, sys.executable),
            ("v0.3.1_markup", "chiron_markup", args.alpha, sys.executable),
            ("development_markup", "chiron_markup", ROOT, sys.executable),
            ("poppler_layout", "poppler", ROOT, sys.executable),
            ("pdfplumber", "pdfplumber", ROOT, args.candidate_python),
        )
        worker_options = []
        if args.docling_python:
            routes = (
                ("v0.3.1_html", "chiron_html", args.alpha, sys.executable),
                ("development_html", "chiron_html", ROOT, sys.executable),
                ("docling_slim_html", "docling_html", ROOT, args.docling_python),
            )
            hashes = {"scope.html": hashes["scope.html"]}
        else:
            env["DYLD_FALLBACK_LIBRARY_PATH"] = str(args.poppler.resolve().parents[1] / "lib")
            worker_options = ["--poppler", str(args.poppler.resolve())]
        for name, backend, engine, python in routes:
            times = []
            rss = []
            expected = None
            for _ in range(3):
                start = time.perf_counter()
                completed = subprocess.run(
                    [
                        str(python),
                        "-I",
                        str(Path(__file__).resolve()),
                        "--backend",
                        backend,
                        "--engine",
                        str(engine.resolve()),
                        "--folder",
                        scratch,
                        *worker_options,
                    ],
                    cwd=scratch,
                    env=env,
                    check=True,
                    capture_output=True,
                    timeout=45,
                )
                times.append(round((time.perf_counter() - start) * 1000, 2))
                result = json.loads(completed.stdout)
                if expected is not None and expected != result["checks"]:
                    raise ValueError("inconsistent outputs between repeats")
                expected = result["checks"]
                rss.append(result["peak_process_rss_bytes"])
            results[name] = {
                "checks": expected,
                "python": result["python"],
                "cold_process_wall_ms": times,
                "median_ms": statistics.median(times),
                "peak_process_rss_bytes": rss,
            }
            if result["observed"]:
                results[name]["observed"] = result["observed"]
        report = {
            "input_sha256": hashes,
            "host": platform.platform(),
            "machine": platform.machine(),
            "baseline": ALPHA,
            "results": results,
            "measurement": "Median of 3 serial cold workers per backend, including process startup. PDF and markup are separate worker processes; each PDF backend sees the same three documents. RSS is maximum reported process RSS, not combined simultaneous tree memory. Outputs are development cases. No remote calls or DB.",
        }
        if args.docling_python:
            report["measurement"] = (
                "Three serial cold runs on the same authored HTML. Native offline Docling HTML backend, render_page=False, no PDF model or external resource fetches. CHIRON citations are source locators; Docling self_refs are output pointers and only source provenance qualifies."
            )
    args.output.write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    main()

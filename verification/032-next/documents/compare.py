"""Compare fixed development inputs through the public service and attachment parser."""

import argparse
import hashlib
import importlib.util
import json
import resource
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
PDF = HERE / "korean-form.pdf"
PAGES = [
    ("가형", "재학생", "각주 가형은 별도 심사"),
    ("나형", "휴학생", "각주 나형은 별도 서류 필요"),
]


def compare_pdf(pages, grids):
    return {
        "same_page_track_requirement": [
            all(term in text for term in pair[:2]) for text, pair in zip(pages, PAGES, strict=True)
        ],
        "same_page_distinct_footnotes": [
            PAGES[i][2] in text and PAGES[1 - i][2] not in text for i, text in enumerate(pages)
        ],
        "exact_cell_grids": [
            grid == [["유형", "학적"], list(pair[:2])]
            for grid, pair in zip(grids, PAGES, strict=True)
        ],
    }


def engine(tree, hwp_folder):
    sys.path[:0] = [str(tree / "src"), str(ROOT)]
    from chiron.collectors.attachments import parse_attachment
    from chiron.collectors.extraction import extract_attachment, extract_detail
    from chiron.core import ChironError
    from chiron.hybrid_extraction import review_proposal
    from chiron.matching import eligibility
    from tests.support import notice, source
    from tests.test_hybrid_year_scope import ENROLLED, YearScopeTests, alternatives, years
    from tests.test_office_cell_notes import authored_hwpx

    test = YearScopeTests()
    test.setUp()
    try:
        row = test.capture()
        valid = test.proposal(row, alternatives(years(4), ENROLLED, years(2, 3)))
        review = review_proposal(row, valid)
        cases = {
            "omitted_year": alternatives(years(2, 3), ENROLLED),
            "extra_year": alternatives(years(2, 3, 4, 5), ENROLLED),
            "missing_enrollment": years(2, 3, 4),
            "conjunction": {"operator": "all", "conditions": [years(2), years(3, 4), ENROLLED]},
        }
        negatives = {
            k: review_proposal(row, test.proposal(row, rule))["status"] for k, rule in cases.items()
        }
        if review["requirements_complete"]:
            test.store.apply_eligibility_proposal(row["id"], valid)
        stored = test.store.get(row["id"])
        profiles = [
            {"year": 3, "enrollment": "leave"},
            {"year": 5, "enrollment": "enrolled"},
            {"year": 5, "enrollment": "leave"},
            {"enrollment": "leave"},
            {"year": 5},
        ]
        decisions = [eligibility(stored, profile)["decision"] for profile in profiles]
        open_row = test.capture("<p>단, 별도 지역 기준이 적용됩니다.</p>")
        unclosed = review_proposal(open_row, test.proposal(open_row, valid["claims"][0]["rule"]))
        hybrid = {
            "source_sha256": row["evidence"]["eligibility"]["content_sha256"],
            "source_quote": row["evidence"]["eligibility"]["quote"],
            "proposal": valid["claims"][0]["rule"],
            "valid_review": review["status"],
            "valid_complete": review["requirements_complete"],
            "wrong_reviews": negatives,
            "extra_restriction_complete": unclosed["requirements_complete"],
            "profiles": profiles,
            "decisions": decisions,
            "expected": [
                "ELIGIBLE",
                "ELIGIBLE",
                "INELIGIBLE",
                "NEEDS_VERIFICATION",
                "NEEDS_VERIFICATION",
            ],
        }
    finally:
        test.doCleanups()

    detail = extract_detail(
        notice(title="학업 지원"),
        "<article><h1>학업 지원</h1><a href='/files/guide.hwpx'>세부 안내.hwpx</a></article>",
        source=source(),
    )
    office = parse_attachment(authored_hwpx(), filename="guide.hwpx")
    linked = extract_attachment(
        detail.record, office, url=detail.attachments[0].url, source=source()
    )
    blocks = linked.document.blocks
    start = perf_counter()
    pdf = parse_attachment(PDF.read_bytes(), filename=PDF.name, pdf_backend="pypdf")
    parse_ms = round((perf_counter() - start) * 1000, 2)
    pages = [
        "\n".join(line.text for line in pdf.lines if line.locator.startswith(f"PDF p{i} "))
        for i in (1, 2)
    ]
    hwp = {}
    grids = [
        [
            [cell.text for cell in line.cells]
            for line in pdf.lines
            if line.locator.startswith(f"PDF p{i} ") and line.cells
        ]
        for i in (1, 2)
    ]
    if hwp_folder:
        for name in ("sample-5017", "footnote-endnote"):
            path = hwp_folder / (name + ".hwp")
            try:
                doc = parse_attachment(path.read_bytes(), filename=path.name)
            except ChironError as exc:
                hwp[name] = exc.code
            else:
                hwp[name] = doc.format
    return {
        "reviewed_nodes_sha256": hashlib.sha256(
            (tree / "src/chiron/reviewed_nodes.py").read_bytes()
        ).hexdigest(),
        "office_rows_sha256": hashlib.sha256(
            (tree / "src/chiron/collectors/office_rows.py").read_bytes()
        ).hexdigest(),
        "hybrid": hybrid,
        "pdf": {"reader": pdf.parser, "parse_ms": parse_ms, **compare_pdf(pages, grids)},
        "hwp": hwp,
        "hwpx": {
            "source_sha256": office.content_sha256,
            "identity_confirmed": linked.identity_confirmed,
            "cell_text": [[c.text for c in b.cells] for b in blocks if b.cells],
            "notes": [
                {"text": b.text, "locator": b.locator, "review": b.review}
                for b in blocks
                if b.kind == "footnote"
            ],
            "requirements_complete": linked.record.requirements_complete,
        },
    }


def pdfplumber_result():
    import pdfplumber

    start = perf_counter()
    with pdfplumber.open(PDF) as doc:
        texts = [page.extract_text() or "" for page in doc.pages]
        grids = [page.extract_table() for page in doc.pages]
    return {
        "pdf": {
            "reader": "pdfplumber-" + pdfplumber.__version__,
            "parse_ms": round((perf_counter() - start) * 1000, 2),
            **compare_pdf(texts, grids),
            "grids": grids,
        }
    }


def development_panel(baseline):
    revision = subprocess.check_output(["git", "-C", baseline, "rev-parse", "HEAD"], text=True)
    if revision.strip() != "966489024e0f5d098838cb825de0829ece8d6045" or subprocess.check_output(
        ["git", "-C", baseline, "status", "--porcelain", "--", "src", "benchmarks", "verification"]
    ):
        raise ValueError("Use a clean rc1 comparison checkout")
    path = baseline / "verification/prebuilder-oss/documents/replay_hybrid.py"
    spec = importlib.util.spec_from_file_location("replay", path)
    replay = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(replay)
    result = {
        "study": "13 public synthetic notices x four synthetic profiles; recorded proposals, zero new model calls",
        "scorer_sha256": replay.sha(replay.STUDY),
    }
    for name, tree in (("rc1", baseline), ("development", ROOT)):
        with TemporaryDirectory(prefix="chiron-hybrid-panel-") as folder:
            result[name] = replay.evaluate(tree, Path(folder))
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    choice = parser.add_mutually_exclusive_group(required=True)
    choice.add_argument("--engine", type=Path)
    choice.add_argument("--pdfplumber", action="store_true")
    choice.add_argument("--panel-against", type=Path)
    parser.add_argument("--hwp-folder", type=Path)
    args = parser.parse_args()
    if args.panel_against:
        print(
            json.dumps(
                development_panel(args.panel_against.resolve()), ensure_ascii=False, indent=2
            )
        )
        sys.exit(0)
    result = engine(args.engine.resolve(), args.hwp_folder) if args.engine else pdfplumber_result()
    result.update(
        pdf_sha256=hashlib.sha256(PDF.read_bytes()).hexdigest(),
        python=sys.version.split()[0],
        process_peak_rss_bytes=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        * (1 if sys.platform == "darwin" else 1024),
        child_peak_rss_bytes=resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss
        * (1 if sys.platform == "darwin" else 1024),
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))

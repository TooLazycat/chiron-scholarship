"""Offline comparisons for explicitly supported, previously reviewed local components."""

import hashlib
import sys
from importlib.metadata import PackageNotFoundError, distribution
from pathlib import Path
from time import monotonic

from .collectors import pdf_worker
from .collectors.attachments import _run_pdf, parse_attachment
from .collectors.formats import _xml
from .collectors.network import Page
from .core import ChironError, digest
from .skill_xml_probe import projection

# A provider or operator catalog can supply metadata but cannot supply an evaluator or command.
PINS = {
    "pypdf": (
        "https://github.com/py-pdf/pypdf",
        pdf_worker.PDF_VERSION,
        "1aa10eccead290884dde46849bead23ed0fdee2a",
    ),
    "defusedxml": (
        "https://github.com/tiran/defusedxml",
        "0.7.1",
        "ebff1b493751e2f0775314bdd4188d64f07ea184",
    ),
}
# Serialized path + NUL + SHA-256 bytes, sorted by path, in the official wheel
# (pypdf) or matching the exact upstream release commit (defusedxml).
PACKAGE_TREES = {
    "pypdf": "be583183d7faa25d7dc8157fbf25b9729967a29a9e148d063ae33bf12d16e37c",
    "defusedxml": "6f15ebd61a0327d4ed87fafcf4f2c4c14d1f643f34256dbf9c9735dd566362c3",
}


def _package_tree(root: Path):
    if not root.is_dir() or root.is_symlink():
        return None
    h = hashlib.sha256()
    size = count = 0
    for entry in sorted(root.rglob("*"), key=lambda p: p.as_posix()):
        if "__pycache__" in entry.relative_to(root).parts:
            continue
        if entry.is_symlink():
            return None
        if entry.is_dir():
            continue
        if not entry.is_file():
            return None
        size += entry.stat().st_size
        count += 1
        if size > 8_000_000 or count > 256:
            return None
        name = entry.relative_to(root.parent).as_posix()
        with entry.open("rb") as handle:
            h.update(name.encode() + b"\0" + hashlib.file_digest(handle, "sha256").digest())
    return h.hexdigest()


PDF_CASES = (
    (
        "portable-korean-notice.pdf",
        "62ed3453654f283c7b7928a68b293c56b78009a914154bc9256217f110e051d8",
        ["공고 안내", "접수 마감: 2027년 1월 15일 17:00"],
    ),
    (
        "portable-image-only.pdf",
        "2a6e6d304258267bdc506e816bbf8d2a8f4afc255b15b58a54285ce24e7cded8",
        "ATTACHMENT_OCR_REQUIRED",
    ),
)
XML_CASES = (
    (
        "atom",
        '<feed xmlns="http://www.w3.org/2005/Atom"><title>공지</title><entry><title>장학</title></entry></feed>',
        ["공지", "장학"],
    ),
    (
        "rss-cdata",
        "<rss><channel><title>학교</title><item><title><![CDATA[A & B]]></title></item></channel></rss>",
        ["학교", "A & B"],
    ),
    ("malformed", "<rss><title>미완료", "REJECTED"),
    ("document-type", "<!DOCTYPE rss><rss><title>제목</title></rss>", "REJECTED"),
)
UNAVAILABLE = {
    "ATTACHMENT_DEPENDENCY_VERSION",
    "ATTACHMENT_ISOLATION_UNAVAILABLE",
    "ATTACHMENT_LIMIT",
    "ATTACHMENT_UNSUPPORTED",
    "CANDIDATE_UNAVAILABLE",
    "VERSION_MISMATCH",
    "PROBE_LIMIT",
    "PROBE_FAILED",
}


def _row(name, fingerprint, expected, before, after):
    return {
        "case": name,
        "input_sha256": fingerprint,
        "expected": expected,
        "baseline": before,
        "candidate": after,
        "baseline_passed": before == expected,
        "candidate_passed": after == expected,
    }


def _summary(rows):
    before = sum(row["baseline_passed"] for row in rows)
    after = sum(row["candidate_passed"] for row in rows)
    unavailable = any(
        isinstance(row[k], str) and row[k] in UNAVAILABLE
        for row in rows
        for k in ("baseline", "candidate")
    )
    if unavailable:
        outcome = "INCONCLUSIVE"
    elif any(row["baseline_passed"] and not row["candidate_passed"] for row in rows):
        outcome = "REGRESSION"
    elif after > before:
        outcome = "IMPROVED_ON_SAMPLE"
    else:
        outcome = "NO_MEASURED_GAIN"
    return {
        "status": outcome,
        "cases": rows,
        "total": len(rows),
        "baseline_passed": before,
        "candidate_passed": after,
        "delta": None if unavailable else after - before,
    }


def _pdf_outcome(data, backend):
    try:
        doc = parse_attachment(data, filename="probe.pdf", pdf_backend=backend)
    except ChironError as exc:
        return exc.code
    return [line.text for line in doc.lines]


def _pdf_comparison():
    samples = Path(__file__).with_name("skill_samples")
    rows = []
    for name, expected_hash, expected in PDF_CASES:
        try:
            with (samples / name).open("rb") as handle:
                data = handle.read(4097)
        except OSError:
            return {"status": "MISSING_BENCHMARK"}
        if len(data) > 4096 or digest(data) != expected_hash:
            return {"status": "BENCHMARK_MISMATCH"}
        rows.append(
            _row(
                name,
                expected_hash,
                expected,
                _pdf_outcome(data, "pdfkit"),
                _pdf_outcome(data, "pypdf"),
            )
        )
    return {
        "benchmark": "synthetic-pdf-text-and-ocr-routing-v1",
        "baseline_backend": "pdfkit",
        "candidate_backend": "pypdf",
        "product_default_with_candidate_installed": "pypdf",
        **_summary(rows),
    }


def _xml_comparison():
    rows = []
    worker = str(Path(__file__).with_name("skill_xml_probe.py"))
    for name, xml, expected in XML_CASES:
        try:
            baseline = projection(_xml(Page("https://example.org/feed", xml, "application/xml")))
        except ChironError as exc:
            baseline = "REJECTED" if exc.code == "INVALID_RESPONSE" else "PROBE_FAILED"
        try:
            # The existing JSON reader harness bounds child time, output and process memory.
            reply = _run_pdf([sys.executable, "-I", "-B", worker], xml.encode(), monotonic() + 4)
            actual = reply["observed"] if "observed" in reply else reply["error"]
            if actual not in ("REJECTED", *UNAVAILABLE) and not isinstance(actual, list):
                actual = "PROBE_FAILED"
        except (ChironError, KeyError, TypeError):
            actual = "PROBE_FAILED"
        rows.append(_row(name, digest(xml), expected, baseline, actual))
    return {
        "benchmark": "synthetic-feed-xml-titles-v1",
        "baseline_backend": "chiron.formats._xml",
        "candidate_backend": "defusedxml",
        **_summary(rows),
    }


def _evaluate(candidate, capability):
    name = candidate["name"]
    pin = PINS.get(name)
    if not pin or candidate["source"] != "registry":
        return {"status": "NO_LOCAL_EVALUATOR"}
    if name == "defusedxml" and capability != "feed-parsing":
        return {"status": "NO_LOCAL_EVALUATOR"}
    if candidate["state"] not in {
        "REVIEWED",
        "EVALUATED",
        "APPROVED",
        "TESTED",
        "ACTIVE",
    } or pin != (candidate["origin"], candidate["version"], candidate["commit"]):
        return {"status": "REVISION_NOT_REVIEWED"}
    try:
        dist = distribution(name)
        installed = dist.version
    except PackageNotFoundError:
        return {"status": "CANDIDATE_UNAVAILABLE", "required_version": pin[1]}
    if installed != pin[1]:
        return {
            "status": "VERSION_MISMATCH",
            "required_version": pin[1],
            "installed_version": installed,
        }
    try:
        observed = _package_tree(Path(dist.locate_file(name)))
    except OSError:
        observed = None
    if observed != PACKAGE_TREES[name]:
        return {"status": "ARTIFACT_MISMATCH", "expected_package_sha256": PACKAGE_TREES[name]}
    comparison = _pdf_comparison() if name == "pypdf" else _xml_comparison()
    return {
        "installed_version": installed,
        "catalog_commit": pin[2],
        "package_sha256": observed,
        **comparison,
    }


def evaluate_candidates(report):
    return {
        "scope": "fixed synthetic development inputs; no package installation or activation",
        "results": [
            {"name": row["name"], **_evaluate(row, report["capability"])}
            for row in report["candidates"]
        ],
    }

"""Offline comparisons for explicitly supported, previously reviewed local components."""

import platform
import sys
from importlib.metadata import PackageNotFoundError, distribution
from pathlib import Path
from time import monotonic

from .collectors import pdf_worker
from .collectors.attachments import _pdf, _run_pdf
from .collectors.formats import _xml
from .collectors.network import Page
from .core import ChironError, digest, json_text
from .skill_artifacts import PACKAGE_TREES
from .skill_artifacts import package_tree as _package_tree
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
    "ARTIFACT_MISMATCH",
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
        lines, _ = _pdf(data, monotonic() + 4, backend, review_package=backend == "pypdf")
    except ChironError as exc:
        return exc.code
    return [line.text for line in lines]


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
            reply = _run_pdf(
                [sys.executable, "-I", "-B", worker],
                xml.encode(),
                monotonic() + 4,
                reviewed_python=True,
            )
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


def probe_available(candidate, capability):
    capabilities = {
        "pypdf": {"attachment-text", "attachment-format-review"},
        "defusedxml": {"feed-parsing"},
    }
    return candidate["source"] == "registry" and capability in capabilities.get(
        candidate["name"], set()
    )


def pin_reviewed(candidate):
    return candidate["state"] in {"REVIEWED", "EVALUATED", "APPROVED", "TESTED", "ACTIVE"} and (
        candidate["origin"],
        candidate["version"],
        candidate["commit"],
    ) == PINS.get(candidate["name"])


def probe_revision(name):
    """Identify the local runner, installed tree, platform and panel used for cache reuse."""
    root = Path(__file__).parent
    inputs = [
        "skill_evaluation.py",
        "skill_artifacts.py",
        "collectors/attachments.py",
        "collectors/pdf_worker.py",
    ]
    if name == "pypdf":
        inputs.extend(f"skill_samples/{row[0]}" for row in PDF_CASES)
    else:
        inputs.extend(["skill_xml_probe.py", "collectors/formats.py"])
    try:
        dist = distribution(name)
        installed = [dist.version, _package_tree(Path(dist.locate_file(name)))]
    except (PackageNotFoundError, OSError):
        installed = None
    files = {f: digest((root / f).read_bytes()) if (root / f).is_file() else None for f in inputs}
    return digest(
        json_text(
            [
                files,
                installed,
                list(sys.version_info[:3]),
                platform.system(),
                platform.machine(),
                platform.release(),
            ]
        )
    )


def _evaluate(candidate, capability):
    name = candidate["name"]
    if not probe_available(candidate, capability):
        return {"status": "NO_LOCAL_EVALUATOR"}
    if not pin_reviewed(candidate):
        return {"status": "REVISION_NOT_REVIEWED"}
    pin = PINS[name]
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

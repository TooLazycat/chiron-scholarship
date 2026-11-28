"""Read visible text only. No archive member is extracted to disk or followed as a link."""

from __future__ import annotations

import io
import json
import os
import platform
import re
import subprocess
import sys
import zipfile
import zlib
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from tempfile import TemporaryDirectory, TemporaryFile
from time import monotonic, sleep
from xml.etree.ElementTree import Element, TreeBuilder
from xml.parsers import expat

from ..core import ChironError, digest
from . import pdf_worker

MAX_INPUT = 2_000_000
MAX_UNPACKED = 8_000_000
MAX_TEXT = 180_000
MAX_MEMBERS = 180
MAX_SECONDS = 4
MAX_LINES = 4000


@dataclass(frozen=True, slots=True)
class DocumentLine:
    locator: str
    text: str


@dataclass(frozen=True, slots=True)
class AttachmentDocument:
    format: str
    lines: tuple[DocumentLine, ...]
    content_sha256: str
    parser: str | None = None


def _fail(code: str) -> ChironError:
    return ChironError(code, "Attachment could not be read within the configured format and limits")


def _xml(raw: bytes, deadline: float) -> Element:
    builder = TreeBuilder()
    parser = expat.ParserCreate(namespace_separator="}")
    count = depth = 0

    def start(name, attrs):
        nonlocal count, depth
        count += 1
        depth += 1
        if depth > 80 or count > 40_000 or monotonic() >= deadline:
            raise _fail("ATTACHMENT_LIMIT")
        # Use only local names. Attribute values and relations are never dereferenced.
        builder.start(name.rsplit("}", 1)[-1], {k.rsplit("}", 1)[-1]: v for k, v in attrs.items()})

    def end(name):
        nonlocal depth
        depth -= 1
        builder.end(name.rsplit("}", 1)[-1])

    def deny(*args):
        raise _fail("ATTACHMENT_UNSAFE")

    parser.StartElementHandler = start
    parser.EndElementHandler = end
    parser.CharacterDataHandler = builder.data
    parser.StartDoctypeDeclHandler = deny
    parser.ExternalEntityRefHandler = deny
    try:
        parser.Parse(raw, True)
        return builder.close()
    except expat.ExpatError as exc:
        raise _fail("ATTACHMENT_INVALID") from exc


def _runs(node):
    return "".join(child.text or "" for child in node.iter("t"))


def _archive(data: bytes, suffix: str, deadline: float):
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        members = archive.infolist()
        if len(members) > MAX_MEMBERS or sum(i.file_size for i in members) > MAX_UNPACKED:
            raise _fail("ATTACHMENT_LIMIT")
        names = set()
        for entry in members:
            path = PurePosixPath(entry.filename)
            if (
                path.is_absolute()
                or ".." in path.parts
                or "\\" in entry.filename
                or entry.filename in names
                or entry.flag_bits & 1
                or entry.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)
            ):
                raise _fail("ATTACHMENT_UNSAFE")
            if entry.file_size > MAX_INPUT or entry.file_size > 200 * max(1, entry.compress_size):
                raise _fail("ATTACHMENT_LIMIT")
            if entry.filename.casefold().endswith("vbaproject.bin"):
                raise _fail("ATTACHMENT_UNSAFE")
            names.add(entry.filename)
        hwpx = sorted(
            (n for n in names if re.fullmatch(r"Contents/section\d+\.xml", n)),
            key=lambda n: int(re.search(r"\d+", n)[0]),
        )
        sheets = sorted(
            (n for n in names if re.fullmatch(r"xl/worksheets/sheet\d+\.xml", n)),
            key=lambda n: int(re.search(r"\d+", n)[0]),
        )
        kinds = [
            kind
            for kind, found in (
                ("docx", "word/document.xml" in names),
                ("hwpx", hwpx),
                ("xlsx", sheets),
            )
            if found
        ]
        if len(kinds) != 1 or (suffix in {"docx", "hwpx", "xlsx", "pdf"} and kinds[0] != suffix):
            raise _fail("ATTACHMENT_INVALID")
        kind = kinds[0]

        def root(name):
            if monotonic() >= deadline:
                raise _fail("ATTACHMENT_LIMIT")
            with archive.open(name) as stream:
                raw = stream.read(MAX_INPUT + 1)
            if len(raw) > MAX_INPUT:
                raise _fail("ATTACHMENT_LIMIT")
            return _xml(raw, deadline)

        def rows():
            if kind == "xlsx":
                shared = (
                    [_runs(v) for v in root("xl/sharedStrings.xml").iter("si")]
                    if "xl/sharedStrings.xml" in names
                    else []
                )
                for sheet in sheets:
                    for number, row in enumerate(root(sheet).iter("row"), start=1):
                        cells = []
                        chars = 0
                        for cell in row.findall("c"):
                            if (
                                cell.find("f") is not None
                            ):  # Calculated or external formula values are not source text.
                                continue
                            value = cell.findtext("v", "")
                            if cell.get("t") == "s":
                                if (
                                    not value.isdecimal()
                                    or len(value) > 6
                                    or int(value) >= len(shared)
                                ):
                                    raise _fail("ATTACHMENT_INVALID")
                                value = shared[int(value)]
                            elif cell.get("t") == "inlineStr":
                                value = _runs(cell)
                            if value:
                                chars += len(value) + 1
                                if chars > MAX_TEXT:
                                    raise _fail("ATTACHMENT_LIMIT")
                                cells.append(value)
                        label = row.get("r") or str(number)
                        if not re.fullmatch(r"[1-9][0-9]{0,6}", label):
                            raise _fail("ATTACHMENT_INVALID")
                        yield DocumentLine(f"{sheet} row {label}", " ".join(cells))
            else:
                for part in hwpx if kind == "hwpx" else ["word/document.xml"]:
                    for number, paragraph in enumerate(root(part).iter("p"), start=1):
                        yield DocumentLine(f"{part} p{number}", _runs(paragraph))

        return kind, _limited(rows(), deadline)


def _limited(rows, deadline):
    selected = []
    total = 0
    for row in rows:
        if monotonic() >= deadline:
            raise _fail("ATTACHMENT_LIMIT")
        text = " ".join(row.text.split())
        if text:
            total += len(text)
            if total > MAX_TEXT or len(selected) >= MAX_LINES:
                raise _fail("ATTACHMENT_LIMIT")
            selected.append(DocumentLine(row.locator, text))
    if not selected:
        raise _fail("ATTACHMENT_NO_TEXT")
    return tuple(selected)


# PDFKit reads a document from stdin and returns the page text. No web view, scripting
# annotation, action, URL or embedded file is evaluated. Input is never inserted into code.
_PDFKIT = """
ObjC.import('PDFKit')
ObjC.import('Foundation')
function run() {
    const bytes = $.NSFileHandle.fileHandleWithStandardInput.readDataToEndOfFile
    const pdf = $.PDFDocument.alloc.initWithData(bytes)
    if (!pdf || !pdf.js && !pdf.respondsToSelector('pageCount')) return 'null'
    if (pdf.isLocked) return '"locked"'
    const count = Number(pdf.pageCount)
    if (!count || count > 40) return '"limit"'
    let size = 0, pages = []
    for (let i = 0; i < count; i++) {
        const value = pdf.pageAtIndex(i).string
        const text = value ? ObjC.unwrap(value) || '' : ''
        size += text.length
        if (size > 180000) return '"limit"'
        pages.push(text)
    }
    return JSON.stringify(pages)
}
"""


def _run_pdf(command: list[str], data: bytes, deadline: float) -> object:
    with (
        TemporaryDirectory(prefix="chiron-pdf-") as directory,
        TemporaryFile() as source,
        TemporaryFile() as result,
    ):
        source.write(data)
        source.seek(0)
        env = {"HOME": directory, "TMPDIR": directory, "TEMP": directory, "TMP": directory}
        if os.name == "nt":
            env["SYSTEMROOT"] = os.environ["SYSTEMROOT"]
        try:
            proc = subprocess.Popen(
                command,
                stdin=source,
                stdout=result,
                stderr=subprocess.DEVNULL,
                cwd=directory,
                env=env,
            )
        except OSError as exc:
            raise _fail("ATTACHMENT_UNSUPPORTED") from exc
        last_sample = monotonic()
        try:
            while proc.poll() is None:
                if (
                    monotonic() >= deadline
                    or os.fstat(result.fileno()).st_size > pdf_worker.MAX_OUTPUT
                ):
                    raise _fail("ATTACHMENT_LIMIT")
                if sys.platform == "darwin":
                    try:
                        resident = pdf_worker.mac_resident_bytes(proc.pid)
                    except OSError as exc:
                        raise _fail("ATTACHMENT_ISOLATION_UNAVAILABLE") from exc
                    if resident is not None:
                        last_sample = monotonic()
                        if resident > pdf_worker.MEMORY_BYTES:
                            raise _fail("ATTACHMENT_LIMIT")
                    elif monotonic() - last_sample > 0.15 and proc.poll() is None:
                        raise _fail("ATTACHMENT_ISOLATION_UNAVAILABLE")
                sleep(min(0.01, max(0, deadline - monotonic())))
        finally:
            if proc.poll() is None:
                proc.kill()
            proc.wait()
        if proc.returncode:
            raise _fail("ATTACHMENT_LIMIT" if proc.returncode < 0 else "ATTACHMENT_INVALID")
        result.seek(0)
        raw = result.read(pdf_worker.MAX_OUTPUT + 1)
    if len(raw) > pdf_worker.MAX_OUTPUT:
        raise _fail("ATTACHMENT_LIMIT")
    try:
        return json.loads(raw)
    except (UnicodeError, ValueError) as exc:
        raise _fail("ATTACHMENT_INVALID") from exc


def _pdf(data: bytes, deadline: float, backend: str):
    if backend not in {"auto", "pypdf", "pdfkit"}:
        raise ValueError("Unknown PDF backend")
    installed = pdf_worker.installed_version() if backend != "pdfkit" else None
    if backend == "auto":
        backend = "pypdf" if installed is not None or sys.platform != "darwin" else "pdfkit"
    if backend == "pypdf":
        if installed is None:
            raise _fail("ATTACHMENT_UNSUPPORTED")
        if installed != pdf_worker.PDF_VERSION:
            raise _fail("ATTACHMENT_DEPENDENCY_VERSION")
        worker = str(Path(pdf_worker.__file__).resolve())
        output = _run_pdf([sys.executable, "-I", "-B", worker], data, deadline)
        if not isinstance(output, dict):
            raise _fail("ATTACHMENT_INVALID")
        if output.get("error") in {
            "ATTACHMENT_DEPENDENCY_VERSION",
            "ATTACHMENT_INVALID",
            "ATTACHMENT_LIMIT",
            "ATTACHMENT_LOCKED",
            "ATTACHMENT_NO_TEXT",
            "ATTACHMENT_OCR_REQUIRED",
            "ATTACHMENT_UNSUPPORTED",
            "ATTACHMENT_ISOLATION_UNAVAILABLE",
        }:
            raise _fail(output["error"])
        pages = output.get("pages")
        parser = f"pypdf-{installed}"
    else:
        if sys.platform != "darwin":
            raise _fail("ATTACHMENT_UNSUPPORTED")
        parser = "pdfkit-macos-" + (platform.mac_ver()[0] or "unknown")
        pages = _run_pdf(["/usr/bin/osascript", "-l", "JavaScript", "-e", _PDFKIT], data, deadline)
        if pages == "locked":
            raise _fail("ATTACHMENT_LOCKED")
        if pages == "limit":
            raise _fail("ATTACHMENT_LIMIT")
    if (
        not isinstance(pages, list)
        or not 1 <= len(pages) <= pdf_worker.MAX_PAGES
        or not all(isinstance(p, str) for p in pages)
    ):
        raise _fail("ATTACHMENT_INVALID")
    lines = _limited(
        (
            DocumentLine(f"PDF p{page} line {line}", value)
            for page, text in enumerate(pages, 1)
            for line, value in enumerate(text.splitlines(), 1)
        ),
        deadline,
    )
    return lines, parser


def parse_attachment(
    data: bytes, *, filename: str, content_type: str = "", pdf_backend: str = "auto"
) -> AttachmentDocument:
    """Parse actual bytes, not a filename's claim. Raise ChironError for unavailable/limited formats."""
    if not isinstance(data, bytes) or not data:
        raise _fail("ATTACHMENT_INVALID")
    if len(data) > MAX_INPUT:
        raise _fail("ATTACHMENT_LIMIT")
    deadline = monotonic() + MAX_SECONDS
    suffix = PurePosixPath(filename).suffix.lower().lstrip(".")
    mime = content_type.split(";", 1)[0].strip().lower()
    parser = None
    if data.startswith(b"%PDF-"):
        if suffix in {"docx", "hwpx", "xlsx"}:
            raise _fail("ATTACHMENT_INVALID")
        kind = "pdf"
        lines, parser = _pdf(data, deadline, pdf_backend)
    elif data.startswith(b"PK\x03\x04"):
        try:
            kind, lines = _archive(data, suffix, deadline)
        except (
            zipfile.BadZipFile,
            RuntimeError,
            EOFError,
            OSError,
            UnicodeError,
            zlib.error,
        ) as exc:
            raise _fail("ATTACHMENT_INVALID") from exc
    elif (
        suffix == "txt"
        or mime == "text/plain"
        and suffix not in {"docx", "xlsx", "hwpx", "hwp", "pdf"}
    ):
        try:
            text = data.decode("utf-8-sig")
        except UnicodeError as exc:
            raise _fail("ATTACHMENT_INVALID") from exc
        if "\x00" in text:
            raise _fail("ATTACHMENT_INVALID")
        kind = "text"
        lines = _limited(
            (DocumentLine(f"text line {n}", t) for n, t in enumerate(text.splitlines(), 1)),
            deadline,
        )
    elif suffix in {"png", "jpg", "jpeg", "webp", "gif", "tif", "tiff"} or mime.startswith(
        "image/"
    ):
        raise _fail("ATTACHMENT_OCR_REQUIRED")
    elif suffix in {"docx", "hwpx", "xlsx", "pdf"}:
        raise _fail("ATTACHMENT_INVALID")
    else:
        raise _fail("ATTACHMENT_UNSUPPORTED")
    return AttachmentDocument(kind, lines, digest(data), parser)

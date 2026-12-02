"""Fixed subprocess entry point for the optional, pinned PDF text reader. Input is stdin."""

from __future__ import annotations

import ctypes
import io
import json
import os
import struct
import sys
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

PDF_PACKAGE = "pypdf"
PDF_VERSION = "7.2.0"
MEMORY_BYTES = 256 * 1024 * 1024
INPUT_BYTES = 2_000_000
TEXT_CHARS = 180_000
MAX_PAGES = 40
MAX_OUTPUT = TEXT_CHARS * 6 + 4096


def installed_version() -> str | None:
    try:
        return version(PDF_PACKAGE)
    except PackageNotFoundError:
        return None


def mac_resident_bytes(pid: int) -> int | None:
    """Read the resident size from macOS proc_taskinfo, not its shared address reservation."""
    lib = ctypes.CDLL("/usr/lib/libproc.dylib", use_errno=True)
    read_info = lib.proc_pidinfo
    read_info.argtypes = [
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_uint64,
        ctypes.c_void_p,
        ctypes.c_int,
    ]
    data = ctypes.create_string_buffer(256)
    count = read_info(pid, 4, 0, data, len(data))  # PROC_PIDTASKINFO, pti_resident_size
    return struct.unpack_from("=Q", data, 8)[0] if count >= 16 else None


def _windows_limits():
    from ctypes import wintypes

    size_t = ctypes.c_size_t

    class BasicLimits(ctypes.Structure):
        _fields_ = [
            ("process_time", ctypes.c_int64),
            ("job_time", ctypes.c_int64),
            ("flags", wintypes.DWORD),
            ("min_ws", size_t),
            ("max_ws", size_t),
            ("max_processes", wintypes.DWORD),
            ("affinity", size_t),
            ("priority", wintypes.DWORD),
            ("scheduling", wintypes.DWORD),
        ]

    class ExtendedLimits(ctypes.Structure):
        _fields_ = [
            ("basic", BasicLimits),
            ("io_counters", ctypes.c_uint64 * 6),
            ("process_memory", size_t),
            ("job_memory", size_t),
            ("peak_process_memory", size_t),
            ("peak_job_memory", size_t),
        ]

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    create = kernel.CreateJobObjectW
    create.argtypes, create.restype = [ctypes.c_void_p, wintypes.LPCWSTR], wintypes.HANDLE
    configure = kernel.SetInformationJobObject
    configure.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    assign = kernel.AssignProcessToJobObject
    assign.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    current = kernel.GetCurrentProcess
    current.argtypes, current.restype = [], wintypes.HANDLE
    job = create(None, None)
    limits = ExtendedLimits()
    # JOB_OBJECT_LIMIT_PROCESS_MEMORY, ACTIVE_PROCESS and PROCESS_TIME.
    limits.basic.flags = 0x100 | 0x8 | 0x2
    limits.basic.max_processes = 1
    limits.basic.process_time = 3 * 10_000_000
    limits.process_memory = MEMORY_BYTES
    if (
        not job
        or not configure(job, 9, ctypes.byref(limits), ctypes.sizeof(limits))
        or not assign(job, current())
    ):
        raise OSError("Cannot apply process memory job")
    # The job handle stays open for the lifetime of this short-lived child.


def _limits():
    if os.name == "nt":
        _windows_limits()
        return
    import resource

    def lower(kind, limit):
        old_soft, old_hard = resource.getrlimit(kind)
        candidates = [limit] + [v for v in (old_soft, old_hard) if v != resource.RLIM_INFINITY]
        value = min(candidates)
        resource.setrlimit(kind, (value, value))

    lower(resource.RLIMIT_CPU, 3)
    if sys.platform != "darwin":
        lower(resource.RLIMIT_AS, MEMORY_BYTES)
    # The parent supervises macOS RSS. Darwin's RLIMIT_AS is not an allocation limit.


def _disable_external_io(pypdf_root):
    # Allow lazy imports of trusted interpreter modules and the installed parser's packaged
    # fonts/character maps. PDF processing does not need arbitrary data paths or network.
    import sysconfig

    parser = Path(pypdf_root).resolve()
    stdlib = Path(sysconfig.get_path("stdlib")).resolve()
    standard_extensions = Path(sys.base_exec_prefix).resolve() / "DLLs"

    def guard(name, args):
        if name == "open":
            obj, _, flags = args
            if isinstance(obj, int):
                return
            if flags & (os.O_RDWR | os.O_WRONLY | os.O_CREAT | os.O_TRUNC):
                raise PermissionError("PDF worker: write denied")
            candidate = Path(obj).resolve()
            if candidate.is_relative_to(parser) or candidate.is_relative_to(standard_extensions):
                return
            if candidate.is_relative_to(stdlib) and not {
                "site-packages",
                "dist-packages",
            }.intersection(candidate.relative_to(stdlib).parts):
                return
            raise PermissionError("PDF worker: non-library file denied")
        if name.startswith(
            (
                "socket.",
                "subprocess.",
                "ctypes.dlopen",
                "os.spawn",
                "os.exec",
                "os.posix_spawn",
                "os.startfile",
                "os.system",
            )
        ):
            raise PermissionError("PDF worker: external operation denied")

    sys.addaudithook(guard)


def _read(data: bytes):
    # The parent starts this worker in an empty temporary directory with -B.
    sys.pycache_prefix = str(Path.cwd() / "bytecode")
    import pypdf
    from pypdf import PdfReader, apply_configuration
    from pypdf.errors import DependencyError, FileNotDecryptedError, LimitReachedError

    if pypdf.__version__ != PDF_VERSION:
        return {"error": "ATTACHMENT_DEPENDENCY_VERSION"}
    _disable_external_io(Path(pypdf.__file__).parent)
    size = 8_000_000
    with apply_configuration(
        maximum_declared_stream_length=size,
        array_based_stream_maximum_output_length=size,
        zlib_maximum_output_length=size,
        lzw_maximum_output_length=size,
        run_length_maximum_output_length=size,
        jbig2_maximum_output_length=size,
        brotli_maximum_output_length=size,
        stream_decoding_work_maximum_length=size * 3,
        zlib_maximum_recovery_input_length=250_000,
        array_maximum_element_count=25_000,
        dictionary_maximum_element_count=10_000,
        stream_filters_maximum_length=6,
        stream_parsing_work_maximum_count=350_000,
        page_tree_maximum_depth=32,
        page_tree_maximum_entries=1000,
        page_tree_maximum_page_entries=1000,
        image_maximum_buffer_size=size,
        xform_maximum_invocations_per_extraction=128,
        jbig2dec_binary=None,
    ):
        try:
            reader = PdfReader(
                io.BytesIO(data),
                strict=True,
                root_object_recovery_limit=1000,
                xref_stream_maximum_entries=30_000,
                xref_rebuild_maximum_entries=30_000,
            )
            if reader.is_encrypted:
                return {"error": "ATTACHMENT_LOCKED"}
            if not 1 <= len(reader.pages) <= MAX_PAGES:
                return {"error": "ATTACHMENT_LIMIT"}
            pages = []
            total = 0
            image = False
            for page in reader.pages:
                text = page.extract_text() or ""
                total += len(text)
                if total > TEXT_CHARS:
                    return {"error": "ATTACHMENT_LIMIT"}
                pages.append(text)
                if not text.strip():
                    resources = page.get("/Resources", {})
                    resources = (
                        resources.get_object() if hasattr(resources, "get_object") else resources
                    )
                    xobjects = resources.get("/XObject", {})
                    xobjects = (
                        xobjects.get_object() if hasattr(xobjects, "get_object") else xobjects
                    )
                    contents = page.get_contents()
                    if contents is not None:
                        for operands, operation in contents.operations:
                            if operation == b"INLINE IMAGE":
                                image = True
                                break
                            if operation == b"Do" and operands:
                                drawn = xobjects.get(operands[0])
                                if (
                                    drawn is not None
                                    and drawn.get_object().get("/Subtype") == "/Image"
                                ):
                                    image = True
                                    break
            if not any(p.strip() for p in pages):
                return {"error": "ATTACHMENT_OCR_REQUIRED" if image else "ATTACHMENT_NO_TEXT"}
            return {"pages": pages}
        except FileNotDecryptedError:
            return {"error": "ATTACHMENT_LOCKED"}
        except LimitReachedError:
            return {"error": "ATTACHMENT_LIMIT"}
        except DependencyError:
            return {"error": "ATTACHMENT_UNSUPPORTED"}


def main(*, review_package=False):
    try:
        _limits()
    except (OSError, AttributeError, ValueError):
        return {"error": "ATTACHMENT_ISOLATION_UNAVAILABLE"}
    data = sys.stdin.buffer.read(INPUT_BYTES + 1)
    if len(data) > INPUT_BYTES:
        return {"error": "ATTACHMENT_LIMIT"}
    if not data.startswith(b"%PDF-"):
        return {"error": "ATTACHMENT_INVALID"}
    try:
        if review_package:
            sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
            from chiron.skill_artifacts import reviewed_import

            _, error = reviewed_import(PDF_PACKAGE)
            if error:
                return {"error": error}
        return _read(data)
    except MemoryError:
        return {"error": "ATTACHMENT_LIMIT"}
    except ImportError:
        return {"error": "ATTACHMENT_UNSUPPORTED"}
    except Exception:
        # Document-controlled exception text and parser diagnostics must stay out of logs.
        return {"error": "ATTACHMENT_INVALID"}


if __name__ == "__main__":
    output = json.dumps(
        main(review_package=sys.argv[1:] == ["--review-package"]),
        ensure_ascii=True,
        separators=(",", ":"),
    ).encode("ascii")
    sys.stdout.buffer.write(
        output if len(output) <= MAX_OUTPUT else b'{"error":"ATTACHMENT_LIMIT"}'
    )

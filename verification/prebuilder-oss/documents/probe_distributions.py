"""Inspect the reviewed archives and exercise pyhwp's paragraph reader on authored HWP5 records."""

import argparse
import hashlib
import io
import json
import os
import shutil
import struct
import subprocess
import sys
import tarfile
import tempfile
import time
import zipfile
from email.parser import Parser
from pathlib import Path

ARCHIVES = {
    "docling-2.155.0-py3-none-any.whl": "37dd8d713fe0961b6ad6c9ade62b19a572a85b440644e8f3c717d415dda925d8",
    "docling_slim-2.155.0-py3-none-any.whl": "49706bb18d7935da78944ddf91b80dc06cfc3b9d0c561feff801d4a7fc42e77a",
    "docling_core-2.109.0-py3-none-any.whl": "b1dcf44a288561f1d66d8d79fcbbd88c5e35ba51acaff1844cc5be185e4b1782",
    "tesseract-5.5.5.tar.gz": "b02cf6f37cfc95be5bf7e4b2d39e51997b1ac41f7beb4e2bd16777bb67561c79",
    "pyhwp-0.1b15.tar.gz": "85146a1d0ef2a4bd356b2f15f78d172fbe85f9f1fc8c2d8d2a9f65ed23113328",
}


def hexdigest(data):
    return hashlib.sha256(data).hexdigest()


def record_trial(module_dir):
    import resource

    resource.setrlimit(resource.RLIMIT_CPU, (5, 5))
    resource.setrlimit(resource.RLIMIT_FSIZE, (1024 * 1024, 1024 * 1024))
    sys.path.insert(0, str(module_dir))
    import six
    from hwp5.binmodel.tagid51_para_text import ParaTextChunks
    from hwp5.recordstream import read_records
    from hwp5.tagids import HWPTAG_PARA_TEXT

    texts = ["1. 재학생", "2. 휴학생", "각주: 중복 신청 불가"]
    binary = bytearray()
    for text in texts:
        payload = text.encode("utf-16le")
        binary.extend(struct.pack("<I", 67 | (len(payload) << 20)) + payload)
    output = []
    for rec in read_records(io.BytesIO(binary)):
        chunks = list(ParaTextChunks.parse_chunks(rec["payload"]))
        (start, end), text = chunks[0]
        output.append({"tag": rec["tagid"], "text": text, "utf16_span": [start, end]})
    hits = sum(
        r["tag"] == HWPTAG_PARA_TEXT and r["text"] == text and r["utf16_span"] == [0, len(text)]
        for r, text in zip(output, texts, strict=True)
    )
    print(
        json.dumps(
            {
                "reader": "pyhwp 0.1b15 recordstream + ParaTextChunks",
                "python": sys.version.split()[0],
                "six_version": six.__version__,
                "six_module_sha256": hexdigest(Path(six.__file__).read_bytes()),
                "input_sha256": hexdigest(binary),
                "records": output,
                "exact": hits,
                "total": len(texts),
                "rss_bytes": int(
                    resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
                    * (1 if sys.platform == "darwin" else 1024)
                ),
            }
        )
    )


def main():
    opt = argparse.ArgumentParser(description=__doc__)
    opt.add_argument("--archives", type=Path)
    opt.add_argument("--record-python", type=Path)
    opt.add_argument("--offline-python", type=Path)
    opt.add_argument("--output", type=Path)
    opt.add_argument("--record-worker", type=Path)
    args = opt.parse_args()
    if args.record_worker:
        return record_trial(args.record_worker)
    if not all((args.archives, args.record_python, args.offline_python, args.output)):
        opt.error("supply archives, record-python, offline-python and output")
    details = {}
    with tempfile.TemporaryDirectory(prefix="chiron-verified-doc-") as tmp:
        folder = Path(tmp)
        registry = folder / "registry"
        registry.mkdir()
        for name, expected in ARCHIVES.items():
            archive = args.archives / name
            data = archive.read_bytes()
            if hexdigest(data) != expected:
                raise ValueError("Source digest differs from the reviewed artifact")
            details[name] = {"sha256": expected, "bytes": len(data)}
            if name.endswith(".whl"):
                with zipfile.ZipFile(io.BytesIO(data)) as wheel:
                    msg = Parser().parsestr(
                        wheel.read(
                            next(n for n in wheel.namelist() if n.endswith(".dist-info/METADATA"))
                        ).decode()
                    )
                    details[name]["base_requires"] = [
                        req for req in msg.get_all("Requires-Dist", []) if "extra ==" not in req
                    ]
                shutil.copyfile(archive, registry / name)
            elif name == "pyhwp-0.1b15.tar.gz":
                prefix = "pyhwp-0.1b15/src/"
                with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as tar:
                    for member in tar:
                        if (
                            not member.isfile()
                            or not member.name.startswith(prefix + "hwp5/")
                            or not member.name.endswith(".py")
                        ):
                            continue
                        path = Path(member.name.removeprefix(prefix))
                        if (
                            path.is_absolute()
                            or ".." in path.parts
                            or not 0 < member.size <= 200_000
                        ):
                            raise ValueError("Unexpected Python module in reviewed archive")
                        dest = folder / path
                        dest.parent.mkdir(parents=True, exist_ok=True)
                        dest.write_bytes(tar.extractfile(member).read())
        env = {
            "HOME": tmp,
            "TMPDIR": tmp,
            "PATH": os.defpath,
            "LC_ALL": "C",
            "PIP_CONFIG_FILE": os.devnull,
        }
        started = time.perf_counter()
        trial = subprocess.run(
            [str(args.record_python), "-I", str(Path(__file__).resolve()), "--record-worker", tmp],
            cwd=tmp,
            env=env,
            check=True,
            capture_output=True,
            timeout=15,
        )
        pyhwp = json.loads(trial.stdout) | {
            "cold_wall_ms": round((time.perf_counter() - started) * 1000, 2)
        }
        docling = {}
        for variant in ("docling==2.155.0", "docling-slim[format-html]==2.155.0"):
            probe = subprocess.run(
                [
                    str(args.offline_python),
                    "-I",
                    "-m",
                    "pip",
                    "--isolated",
                    "--disable-pip-version-check",
                    "install",
                    "--dry-run",
                    "--no-index",
                    "--only-binary=:all:",
                    "--no-cache-dir",
                    "--find-links",
                    str(registry),
                    variant,
                ],
                cwd=tmp,
                env=env,
                capture_output=True,
                text=True,
                timeout=45,
            )
            docling[variant] = {
                "resolver_exit": probe.returncode,
                "first_errors": [
                    line.removeprefix("ERROR: ")
                    for line in probe.stderr.splitlines()
                    if line.startswith("ERROR: ")
                ][:2],
                "converted_documents": 0,
            }
    args.output.write_text(
        json.dumps(
            {
                "archives": details,
                "docling_offline_resolution": docling,
                "pyhwp_record_only": pyhwp,
                "scope": "Authored HWP5 paragraph record payloads, not an OLE HWP file, HWPX, OCR, or eligibility inference.",
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n"
    )


if __name__ == "__main__":
    main()

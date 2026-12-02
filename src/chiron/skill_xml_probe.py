"""Run only the pinned XML candidate against bounded bytes from the parent."""

import json
import sys
from pathlib import Path


def projection(root):
    """The benchmark grades visible feed titles in document order."""
    return [
        "".join(node.itertext()) for node in root.iter() if node.tag.rpartition("}")[2] == "title"
    ]


def main():
    # -I ignores PYTHONPATH. Only the sibling trusted CHIRON source is added.
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from chiron.collectors import pdf_worker
    from chiron.skill_artifacts import reviewed_import

    pdf_worker._limits()
    data = sys.stdin.buffer.read(4097)
    if len(data) > 4096:
        return {"error": "PROBE_LIMIT"}
    # Read the reviewed source from disk, independently of installed bytecode caches.
    sys.pycache_prefix = str(Path.cwd() / "bytecode")
    root, error = reviewed_import("defusedxml")
    if error:
        return {"error": error}
    pdf_worker._disable_external_io(root)
    import defusedxml

    if defusedxml.__version__ != "0.7.1":
        return {"error": "VERSION_MISMATCH"}
    from xml.etree.ElementTree import ParseError

    from defusedxml import DefusedXmlException
    from defusedxml.ElementTree import fromstring

    try:
        return {"observed": projection(fromstring(data, forbid_dtd=True))}
    except (ParseError, DefusedXmlException):
        return {"observed": "REJECTED"}


if __name__ == "__main__":
    print(json.dumps(main(), ensure_ascii=True))

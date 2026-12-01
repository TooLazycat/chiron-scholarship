"""Export and check the architecture drawing. Edit docs/architecture/system.svg only."""

import argparse
import hashlib
import json
import re
import shutil
import struct
import subprocess
import tempfile
import xml.etree.ElementTree as ET
import zlib
from pathlib import Path

ASSETS = Path(__file__).resolve().parents[1] / "docs" / "architecture"
SVG_NS = "{http://www.w3.org/2000/svg}"
SOURCE_KEY = b"CHIRON-source-sha256\0"
PNG_MAGIC = b"\x89PNG\r\n\x1a\n"


def mermaid(svg):
    graph = ET.fromstring(svg)
    width, height = (int(graph.attrib[k]) * 2 for k in ("width", "height"))
    nodes = [n for n in graph.iter(SVG_NS + "g") if "data-zone" in n.attrib]
    ids = [node.attrib["id"] for node in nodes]
    if len(ids) != len(set(ids)) or not all(re.fullmatch(r"[a-z][a-z0-9_]*", i) for i in ids):
        raise ValueError("Invalid or duplicate architecture node ID")
    lines = [
        "%% Generated from system.svg. Edit the SVG, then run scripts/render_architecture.py.",
        "flowchart TD",
    ]
    zones = [z for z in graph.iter(SVG_NS + "text") if "data-zone-name" in z.attrib]
    zone_ids = [z.attrib["data-zone-name"] for z in zones]
    if len(zone_ids) != len(set(zone_ids)) or {node.get("data-zone") for node in nodes} != set(
        zone_ids
    ):
        raise ValueError("Unknown, duplicate or empty architecture zone")
    for zone in zones:
        zone_id = zone.attrib["data-zone-name"]
        lines.append(f'    subgraph {zone_id}["{zone.text}"]')
        for node in (n for n in nodes if n.get("data-zone") == zone_id):
            texts = [n.text or "" for n in node.findall(SVG_NS + "text")]
            label = json.dumps(texts[0], ensure_ascii=False)
            lines.extend(
                [f"        %% {' / '.join(texts[1:])}", f"        {node.attrib['id']}[{label}]"]
            )
        lines.append("    end")
    for wire in graph.findall(SVG_NS + "path"):
        a, b = wire.get("data-from"), wire.get("data-to")
        if a not in ids or b not in ids:
            raise ValueError("Architecture edge references an unknown node")
        label = json.dumps(wire.attrib["data-label"], ensure_ascii=False)
        lines.append(f"    {a} -->|{label}| {b}")
    for text in graph.iter(SVG_NS + "text"):
        if text.get("data-note") == "true":
            lines.append(f"    %% {text.text}")
    return "\n".join(lines) + "\n", (width, height)


def png_chunks(data):
    if not data.startswith(PNG_MAGIC):
        raise ValueError("Invalid PNG signature")
    offset = len(PNG_MAGIC)
    while offset < len(data):
        size = int.from_bytes(data[offset : offset + 4], "big")
        kind = data[offset + 4 : offset + 8]
        body = data[offset + 8 : offset + 8 + size]
        checksum = data[offset + 8 + size : offset + 12 + size]
        if len(checksum) != 4 or zlib.crc32(kind + body) != int.from_bytes(checksum, "big"):
            raise ValueError("Corrupt PNG chunk")
        yield kind, body, offset
        offset += size + 12


def export_png(svg, size, fingerprint):
    width, height = size
    with tempfile.TemporaryDirectory(prefix="chiron-arch-") as work:
        target = Path(work) / "diagram.png"
        renderer = shutil.which("rsvg-convert")
        if renderer:
            subprocess.run(
                [renderer, "-w", str(width), "-h", str(height), "-o", target, svg], check=True
            )
        elif node := shutil.which("node"):
            # sharp is an optional, preinstalled documentation tool. No package download.
            code = (
                "const sharp = require('sharp');"
                "sharp(process.argv[1], {density:144}).resize(+process.argv[3],+process.argv[4])"
                ".png().toFile(process.argv[2]).catch(e=>{console.error(e);process.exit(1)});"
            )
            subprocess.run([node, "-e", code, svg, target, str(width), str(height)], check=True)
        else:
            raise SystemExit(
                "PNG export requires rsvg-convert or Node.js with sharp. The check needs only Python."
            )
        data = target.read_bytes()
    tag = b"tEXt" + SOURCE_KEY + fingerprint
    end = next(offset for kind, _, offset in png_chunks(data) if kind == b"IEND")
    entry = struct.pack(">I", len(tag) - 4) + tag + struct.pack(">I", zlib.crc32(tag))
    return data[:end] + entry + data[end:]


def verify_png(data, size, fingerprint):
    chunks = list(png_chunks(data))
    if (
        not chunks
        or chunks[0][0] != b"IHDR"
        or chunks[-1][0] != b"IEND"
        or struct.unpack(">II", chunks[0][1][:8]) != size
        or not any(kind == b"tEXt" and body == SOURCE_KEY + fingerprint for kind, body, _ in chunks)
    ):
        raise ValueError("PNG is stale or the dimensions do not match the SVG")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--check", action="store_true", help="Verify committed assets without rendering or writing"
    )
    check = parser.parse_args().check
    source = ASSETS / "system.svg"
    mmd = source.with_suffix(".mmd")
    png = source.with_suffix(".png")
    svg = source.read_bytes()
    digest = hashlib.sha256(svg).hexdigest().encode("ascii")
    graph, size = mermaid(svg)
    if check:
        if mmd.read_text(encoding="utf-8") != graph:
            raise SystemExit("Mermaid export is stale; regenerate from system.svg")
        verify_png(png.read_bytes(), size, digest)
    else:
        image = export_png(source, size, digest)
        verify_png(image, size, digest)
        mmd.write_text(graph, encoding="utf-8")
        png.write_bytes(image)
    print(f"system.svg / system.mmd / system.png  {size[0]} x {size[1]}  {digest.decode()}")


if __name__ == "__main__":
    main()

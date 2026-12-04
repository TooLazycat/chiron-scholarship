"""Render synthetic hiring documents through CHIRON and a separate office layout engine."""

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path

from docx import Document
from PIL import Image, ImageDraw
from pypdf import PdfReader

from chiron import application_documents as packets
from chiron import application_render
from chiron.job_application import analyze_job

FIXTURE = Path(__file__).resolve().parents[1] / "tasks.json"


def run(*args):
    return subprocess.check_output(args, stderr=subprocess.STDOUT, text=True)


def scenario(task, facts, blind=False):
    lines = [
        f"기업명: {task['company']}",
        f"모집 직무: {task['role']}",
        f"주요 업무: {task['duties']}",
    ]
    lines.extend(f"Q{i}: {q}" for i, q in enumerate(task["questions"], 1))
    if blind:
        lines.append("블라인드 규칙: 성명, 학교명 및 연락처 기재 금지")
    job = analyze_job("\n".join(lines))
    selected = [{"experience_id": fact["id"], "source_version": fact["version"]} for fact in facts]
    assignments = [
        sel | {"question_id": q["id"]} for q, sel in zip(job["questions"], selected, strict=False)
    ]
    return job, selected, assignments


def generate(folder):
    data = json.loads(FIXTURE.read_bytes())
    facts = [
        {
            **fact,
            "id": str(i),
            "status": "user_confirmed",
            "version": 1,
            "period": "2025년 3월부터 6월",
        }
        for i, fact in enumerate(data["portfolio"])
    ]
    wave, desk = data["tasks"]
    public = {**desk, "company": "가상시민지원원", "role": "공공서비스 안내 실습생"}
    # Stress only: five verbose synthetic records force both layout engines to paginate.
    long_records = []
    for i in range(1, 6):
        unit = (
            f"시험 구획 {i}에서 보호계전기의 입력과 측정표 사이에 차이가 있는 구간을 기록했습니다. "
        )
        long_records.append(
            {**facts[0], "id": f"long-{i}", "title": f"검증 구획 {i}", "action": (unit * 8).strip()}
        )
    identity = {
        "id": "syntheticonly",
        "version": 1,
        "field": "name",
        "value": "시험인물",
        "usable": True,
        "origin": "extracted",
        "status": "user_confirmed",
    }
    img = folder / "template-marker.png"
    Image.new("RGB", (21, 15), "red").save(img)
    template = folder / "fixture-template.docx"
    source = Document()
    source.add_paragraph("템플릿 원본 전용 문장")
    source.add_picture(str(img))
    source.save(template)
    before = hashlib.sha256(template.read_bytes()).hexdigest()
    rows = {}
    for key, kind, task, material in [
        ("resume", "resume", desk, facts[2:]),
        ("technical", "experience", wave, facts[:2]),
        ("portfolio", "portfolio", wave, facts[:2]),
        ("blind", "cover_letter", public, facts[2:]),
        ("pagination", "experience", wave, long_records),
    ]:
        job, rank, assignments = scenario(task, material, key == "blind")
        assert (key != "blind") or job["blind_rules"]
        options = dict(
            role_matches=rank,
            profile_facts=[identity],
            blind_reviewed=key == "blind",
            template=template if key == "blind" else None,
        )
        packet = packets.generate_packet(
            folder / "packets", key, job, material, assignments, **options
        )
        assert packet["verified"], packet["issues"]
        root = Path(packet["directory"])
        if key == "blind":
            assert identity["value"] not in application_render.readback(root / "resume.docx")
            assert not Document(root / "resume.docx").inline_shapes
        stems = [task["company"], task["role"], material[0]["action"]]
        if kind in {"experience", "portfolio"}:
            stems.append(material[-1]["title"])
        rows[key] = (kind, root, stems)
    assert hashlib.sha256(template.read_bytes()).hexdigest() == before
    return rows


def tight(s):
    return "".join(s.split())


def inspect_pdf(path, needles, raster_dir):
    pdf = PdfReader(path)
    content = tight("".join(page.extract_text() for page in pdf.pages))
    assert all(tight(s) in content for s in needles), (
        path,
        [s[:38] for s in needles if tight(s) not in content],
    )
    assert "템플릿원본전용문장" not in content
    bbox = ET.fromstring(run("pdftotext", "-bbox", str(path), "-"))
    pages = []
    for page in bbox.findall(".//{*}page"):
        width, height = float(page.get("width")), float(page.get("height"))
        assert abs(width - 595.28) < 1 and abs(height - 841.89) < 1
        words = page.findall(".//{*}word")
        assert words, path
        bounds = [
            min(float(w.get("xMin")) for w in words),
            min(float(w.get("yMin")) for w in words),
            max(float(w.get("xMax")) for w in words),
            max(float(w.get("yMax")) for w in words),
        ]
        assert min(bounds[0], bounds[1], width - bounds[2], height - bounds[3]) >= 30, (
            path,
            bounds,
        )
        pages.append({"words": len(words), "text_bounds_pt": [round(x, 1) for x in bounds]})
    raster_dir.mkdir()
    run("pdftoppm", "-r", "108", "-png", str(path), str(raster_dir / "p"))
    pngs = sorted(raster_dir.glob("p-*.png"))
    assert len(pngs) == len(pages) == len(pdf.pages)
    fonts = []
    for p in pdf.pages:
        for font in p["/Resources"]["/Font"].get_object().values():
            f = font.get_object()
            children = f.get("/DescendantFonts", [])
            desc = (children[0].get_object() if children else f).get("/FontDescriptor")
            if desc and any(
                k in desc.get_object() for k in ("/FontFile", "/FontFile2", "/FontFile3")
            ):
                fonts.append(str(f["/BaseFont"]).split("+")[-1])
    assert fonts, path
    return {"pages": pages, "embedded_fonts": sorted(set(fonts))}, pngs


def evaluate(directory, font):
    # The isolated headless viewer must have the face requested by the editable file.
    # Unmodified office templates, source files and system font locations stay private.
    os.environ["CHIRON_APPLICATION_FONT"] = str(font)
    profile = directory / "office-profile"
    fonts = profile / "user" / "fonts"
    fonts.mkdir(parents=True)
    shutil.copyfile(font, fonts / font.name)
    tasks = generate(directory)
    doc_files = directory / "office-input"
    converted = directory / "office-pdf"
    doc_files.mkdir()
    converted.mkdir()
    for key, (kind, root, _) in tasks.items():
        shutil.copyfile(root / (kind + ".docx"), doc_files / (key + ".docx"))
    run(
        "soffice",
        "-env:UserInstallation=" + profile.resolve().as_uri(),
        "--headless",
        "--convert-to",
        "pdf",
        "--outdir",
        str(converted),
        *map(str, sorted(doc_files.glob("*.docx"))),
    )
    receipt = {
        "font_sha256": hashlib.sha256(font.read_bytes()).hexdigest(),
        "fixture_sha256": hashlib.sha256(FIXTURE.read_bytes()).hexdigest(),
        "office": run("soffice", "--version").strip(),
        "poppler": run("pdftoppm", "-v").splitlines()[0],
        "renderer_sha256": hashlib.sha256(
            Path(application_render.__file__).read_bytes()
        ).hexdigest(),
        "cases": {},
    }
    previews = []
    for key, (kind, root, stems) in tasks.items():
        doc = Document(root / (kind + ".docx"))
        doc_text = tight(application_render.readback(root / (kind + ".docx")))
        assert all(tight(s) in doc_text for s in stems)
        assert not doc.inline_shapes and "템플릿원본전용문장" not in doc_text
        output = {
            "kind": kind,
            "docx_tables": len(doc.tables),
            "docx_semantic_headings": sum(
                p.style.name.startswith("Heading") for p in doc.paragraphs
            ),
            "docx_images": len(doc.inline_shapes),
            "target_and_evidence": True,
        }
        for name, path in [
            ("pdf", root / (kind + ".pdf")),
            ("office_docx", converted / (key + ".pdf")),
        ]:
            output[name], pages = inspect_pdf(path, stems, directory / (key + "-" + name))
            if key == "pagination":
                assert len(pages) >= 2
            else:
                assert len(pages) == 1
            previews.extend((f"{key} / {name} / {idx}", png) for idx, png in enumerate(pages, 1))
        receipt["cases"][key] = output
    # Local contact sheet for side-by-side inspection; full resolution pages remain beside it.
    sheet = Image.new("RGB", (840, 335 * ((len(previews) + 2) // 3)), "#dedede")
    draw = ImageDraw.Draw(sheet)
    for i, (label, png) in enumerate(previews):
        x, y = i % 3 * 280, i // 3 * 335
        with Image.open(png) as picture:
            picture.thumbnail((220, 286))
            sheet.paste(picture, (x + 16, y + 12))
        draw.text((x + 16, y + 302), label, fill="black")
    sheet.save(directory / "contact.png")
    return receipt


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--workdir",
        required=True,
        type=Path,
        help="A new directory for synthetic packets and preview pages",
    )
    p.add_argument("--output", required=True, type=Path, help="A new file for measured results")
    p.add_argument(
        "--font",
        type=Path,
        required=True,
        help="Local TrueType face used in the packet and the isolated office viewer",
    )
    args = p.parse_args()
    args.workdir.mkdir(mode=0o700)
    result = evaluate(args.workdir.resolve(), args.font.resolve())
    with args.output.open("x", encoding="utf8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
        f.write("\n")

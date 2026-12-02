"""Compare local OCR against the CHIRON attachment boundary on generated Korean scans."""

import argparse
import hashlib
import json
import platform
import subprocess
import sys
import tempfile
import unicodedata
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont
from PIL import __version__ as pillow_version

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[2] / "src"))
from chiron.collectors.attachments import parse_attachment  # noqa: E402
from chiron.core import ChironError  # noqa: E402

SAMPLES = {
    "plain": [
        "학부 장학금 신청 안내",
        "신청 대상  재학생",
        "마감 일자  2026년 12월 18일",
        "선발 인원  12명",
    ],
    "table": [
        "교육 지원 프로그램",
        "지원 대상  대학원생",
        "최저 평점  3.50 이상",
        "지원 금액  700,000원",
    ],
    "small_blur": [
        "교환학생 모집 공고",
        "신청 자격  2학년 이상",
        "제외 대상  휴학생",
        "신청 마감  2026년 11월 30일",
    ],
    "blank": [],
}


def normalized(text):
    return "".join(unicodedata.normalize("NFC", text).split())


def distance(left, right):
    row = list(range(len(right) + 1))
    for i, a in enumerate(left, 1):
        following = [i]
        for j, b in enumerate(right, 1):
            following.append(min(row[j] + 1, following[-1] + 1, row[j - 1] + (a != b)))
        row = following
    return row[-1]


def make_pages(folder, font_path):
    gold = {}
    for name, lines in SAMPLES.items():
        im = Image.new("RGB", (1100, 400), "white")
        draw = ImageDraw.Draw(im)
        font = ImageFont.truetype(str(font_path), 45)
        if name == "table":
            draw.rectangle((30, 82, 1000, 333), outline="gray", width=2)
            for y in (166, 249):
                draw.line((30, y, 1000, y), fill="gray", width=2)
        entries = []
        for i, line in enumerate(lines):
            y = 18 + 83 * i
            draw.text((50, y), line, font=font, fill="black", anchor="lt")
            rect = list(draw.textbbox((50, y), line, font=font, anchor="lt"))
            entries.append({"text": line, "bbox": rect})
        if name == "small_blur":
            im = im.resize((440, 160), Image.Resampling.LANCZOS).filter(
                ImageFilter.GaussianBlur(0.65)
            )
            for entry in entries:
                entry["bbox"] = [round(v * 0.4) for v in entry["bbox"]]
        im.save(folder / f"{name}.png")
        gold[name] = entries
    return gold


def within(reference, observed):
    # The detected line centre must lie inside the source text box on this page.
    x = (observed["x0"] + observed["x1"]) / 2
    y = (observed["y0"] + observed["y1"]) / 2
    return reference[0] <= x <= reference[2] and reference[1] <= y <= reference[3]


def run(node, lang_path, font_path, segmentation):
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        gold = make_pages(folder, font_path)
        files = [folder / f"{name}.png" for name in gold]
        baseline = {}
        for file in files:
            try:
                result = parse_attachment(file.read_bytes(), filename=file.name)
            except ChironError as exc:
                baseline[file.stem] = exc.code
            else:
                baseline[file.stem] = [line.text for line in result.lines]
        child = subprocess.run(
            [node, HERE / "tesseract_worker.cjs", lang_path, segmentation, *files],
            cwd=folder,
            capture_output=True,
            text=True,
            timeout=120,
            check=True,
        )
        run_data = json.loads(child.stdout)
        for page, file in zip(run_data["pages"], files, strict=True):
            ref = gold[file.stem]
            expected = normalized(" ".join(x["text"] for x in ref))
            predicted = normalized(page["text"])
            page["source_sha256"] = hashlib.sha256(file.read_bytes()).hexdigest()
            page["original"] = ref
            page["reference_characters"] = len(expected)
            page["edit_distance"] = distance(expected, predicted)
            page["critical_fields"] = []
            for entry in ref[1:]:
                value = entry["text"].split("  ")[1]
                matches = [
                    line for line in page["lines"] if normalized(value) in normalized(line["text"])
                ]
                page["critical_fields"].append(
                    {
                        "value": value,
                        "exact": bool(matches),
                        "exact_in_source_row": any(
                            within(entry["bbox"], line["bbox"]) for line in matches
                        ),
                    }
                )
            page["baseline"] = baseline[file.stem]
        pages = run_data["pages"]
        fields = [field for page in pages for field in page["critical_fields"]]
        run_data["summary"] = {
            "character_edits": sum(page["edit_distance"] for page in pages),
            "reference_characters": sum(page["reference_characters"] for page in pages),
            "fields": len(fields),
            "field_exact_in_source_row": sum(field["exact_in_source_row"] for field in fields),
            "empty_page_has_text": any(
                page["text"].strip() for page in pages if not page["original"]
            ),
        }
        run_data["rendering"] = {
            "pillow": pillow_version,
            "font": font_path.name,
            "font_sha256": hashlib.sha256(font_path.read_bytes()).hexdigest(),
            "platform": platform.platform(),
        }
        return run_data


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("node", type=Path)
    parser.add_argument("lang_path", type=Path)
    parser.add_argument("font", type=Path)
    parser.add_argument("result", type=Path)
    parser.add_argument("--segmentation", choices=("AUTO", "SINGLE_BLOCK"), default="AUTO")
    args = parser.parse_args()
    args.result.write_text(
        json.dumps(
            run(args.node, args.lang_path, args.font, args.segmentation),
            indent=2,
            ensure_ascii=False,
        )
        + "\n"
    )

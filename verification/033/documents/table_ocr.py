"""Evaluate ruled-table segmentation against the pinned local Korean OCR worker."""

import argparse
import hashlib
import json
import os
import platform
import resource
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent
OLD = HERE.parents[1] / "032-next" / "models"
sys.path.insert(0, str(OLD))
from ocr_study import distance, make_pages, normalized  # noqa: E402


def longest_run(line):
    edges = np.flatnonzero(np.diff(np.r_[False, line, False]))
    return max(edges[1::2] - edges[::2], default=0)


def rules(mask):
    """Find thin straight rules by contiguous ink. Counts alone include dense Korean text."""
    width = mask.shape[1]
    candidates = []
    for i, line in enumerate(mask):
        if longest_run(line) >= max(50, width // 8):
            candidates.append(i)
    bands = np.split(candidates, np.flatnonzero(np.diff(candidates) > 1) + 1)
    return [round(float(band.mean())) for band in bands if 0 < len(band) <= 6]


def cells_on_page(image, edge_method):
    if image.width * image.height > 8_000_000:
        raise ValueError("Local experiment accepts at most 8 MP")
    ink = np.asarray(image.convert("L")) < 192
    ys, xs = rules(ink), rules(ink.T)
    if not (2 <= len(ys) <= 50 and 2 <= len(xs) <= 30):
        return []

    def wall(horizontal, i, j):
        if horizontal:
            line = ink[max(0, ys[i] - 2) : ys[i] + 3, xs[j] + 4 : xs[j + 1] - 3]
        else:
            line = ink[ys[i] + 4 : ys[i + 1] - 3, max(0, xs[j] - 2) : xs[j] + 3].T
        if line.size == 0:
            return None
        ratio = max(line.mean(axis=1))
        if ratio > 0.9:
            return True
        if edge_method == "mean-coverage":
            return False if ratio < 0.1 else None
        # Text can intersect a missing divider. Disconnected glyphs are not a rule.
        return False if max(longest_run(r) for r in line) < 0.1 * line.shape[1] else None

    rows, cols = len(ys) - 1, len(xs) - 1
    horiz = [[wall(True, i, j) for j in range(cols)] for i in range(rows + 1)]
    vert = [[wall(False, i, j) for j in range(cols + 1)] for i in range(rows)]
    edges = [v for row in horiz + vert for v in row]
    perimeter = horiz[0] + horiz[-1] + [v for row in vert for v in (row[0], row[-1])]
    if None in edges or not all(perimeter):
        return []
    pending = {(i, j) for i in range(rows) for j in range(cols)}
    cells = []
    while pending:
        first = min(pending)
        queue = [first]
        members = {first}
        pending.remove(first)
        while queue:
            i, j = queue.pop()
            neighbors = [
                (horiz[i][j], (i - 1, j)),
                (horiz[i + 1][j], (i + 1, j)),
                (vert[i][j], (i, j - 1)),
                (vert[i][j + 1], (i, j + 1)),
            ]
            for closed, neighbor in neighbors:
                if not closed and neighbor in pending:
                    members.add(neighbor)
                    pending.remove(neighbor)
                    queue.append(neighbor)
        r0, c0 = first
        r1, c1 = max(i for i, j in members), max(j for i, j in members)
        if members != {(i, j) for i in range(r0, r1 + 1) for j in range(c0, c1 + 1)}:
            return []
        if any(horiz[i][j] for i in range(r0 + 1, r1 + 1) for j in range(c0, c1 + 1)) or any(
            vert[i][j] for i in range(r0, r1 + 1) for j in range(c0 + 1, c1 + 1)
        ):
            return []
        cells.append((r0, c0, r1 - r0 + 1, c1 - c0 + 1, (xs[c0], ys[r0], xs[c1 + 1], ys[r1 + 1])))
    return cells


def transfer(folder, font, name):
    panel = json.loads((HERE / f"{name}-panel.json").read_bytes())
    image = Image.new("RGB", tuple(panel["canvas"]), "white")
    draw = ImageDraw.Draw(image)
    gold = []
    for row in panel["rows"]:
        r, c, nr, nc = (row[key] for key in ("r", "c", "rows", "cols"))
        box = (panel["x"][c], panel["y"][r], panel["x"][c + nc], panel["y"][r + nr])
        gold.append(
            {
                "coord": [r, c, nr, nc],
                "box": box,
                "text": row["text"],
                "critical": row.get("critical", False),
            }
        )
        draw.text(
            (box[0] + 24, (box[1] + box[3]) // 2), row["text"], font=font, fill="black", anchor="lm"
        )
    if name == "transfer":
        image.save(folder / "unruled.png")
    for row in gold:
        draw.rectangle(row["box"], outline="gray", width=2)
    image.save(folder / f"{name}.png")
    if name != "transfer":
        return gold
    # Partial rule damage must not be interpreted as a missing boundary (a merge).
    x, y0, y1 = panel["x"][2], panel["y"][1], panel["y"][2]
    draw.line((x, y0 + 10, x, (y0 + y1) // 2), fill="white", width=8)
    image.save(folder / "damaged.png")
    return gold


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def evaluate(node, lang, font, edge_method):
    with tempfile.TemporaryDirectory(prefix="chiron-table-ocr-") as work:
        folder = Path(work)
        old_gold = make_pages(folder, font)
        legacy = [
            {
                "coord": [i, 0, 1, 1],
                "box": [30, [82, 166, 249][i], 1000, [166, 249, 333][i]],
                "text": line["text"],
                "critical": True,
                "value": line["text"].split("  ")[1],
            }
            for i, line in enumerate(old_gold["table"][1:])
        ]
        gold = {"table": legacy}
        for name in ("transfer", "repeat"):
            gold[name] = transfer(folder, ImageFont.truetype(str(font), 39), name)
        names = [*gold, "unruled", "damaged", "blank"]
        segments = {}
        crops = []
        starts = time.perf_counter()
        for name in names:
            with Image.open(folder / f"{name}.png") as im:
                segments[name] = cells_on_page(im, edge_method)
                for n, (*_coord, box) in enumerate(segments[name]):
                    x, y, r, b = box
                    crop = im.crop((x + 4, y + 4, r - 3, b - 3))
                    target = folder / f"{name}-{n}.png"
                    crop.save(target)
                    crops.append(target)
        segment_seconds = time.perf_counter() - starts

        def recognize(paths, mode):
            child = subprocess.run(
                [str(node), str(OLD / "tesseract_worker.cjs"), str(lang), mode, *map(str, paths)],
                cwd=folder,
                env={key: os.environ[key] for key in ("NODE_PATH", "PATH") if key in os.environ},
                capture_output=True,
                text=True,
                check=True,
                timeout=120,
            )
            response = json.loads(child.stdout)
            baseline = json.loads((OLD / "ocr-result.json").read_bytes())
            for k in ("traineddata_sha256", "components", "wrapper", "core"):
                if response[k] != baseline[k]:
                    raise ValueError("OCR runtime differs from the pinned experiment")
            return response

        whole = recognize([folder / f"{name}.png" for name in gold], "AUTO")
        pieces = recognize(crops, "SINGLE_BLOCK")
        crop_results = {r["file"]: r for r in pieces["pages"]}
        reports = {}
        for page in whole["pages"]:
            name = Path(page["file"]).stem
            expected = gold[name]
            found_cells = []
            lines = []
            for n, (r, c, nr, nc, box) in enumerate(segments[name]):
                result = crop_results[f"{name}-{n}.png"]
                for line in result["lines"]:
                    a = line["bbox"]
                    lines.append(
                        {
                            "text": line["text"],
                            "bbox": [
                                a["x0"] + box[0] + 4,
                                a["y0"] + box[1] + 4,
                                a["x1"] + box[0] + 4,
                                a["y1"] + box[1] + 4,
                            ],
                        }
                    )
                found_cells.append(
                    {"coord": [r, c, nr, nc], "bbox": box, "text": result["text"].strip()}
                )
            ref_by_cell = {tuple(row["coord"]): row["text"] for row in expected}
            predicted = {tuple(row["coord"]): row["text"] for row in found_cells}
            boxes = {tuple(row["coord"]): row["bbox"] for row in found_cells}
            box_keys = ("x0", "y0", "x1", "y1")

            def positioned(text, bbox, target, box):
                return (
                    normalized(target) in normalized(text)
                    and box[0] <= (bbox[0] + bbox[2]) / 2 <= box[2]
                    and box[1] <= (bbox[1] + bbox[3]) / 2 <= box[3]
                )

            field_scores = []
            for row in expected:
                if not row["critical"]:
                    continue
                value = row.get("value", row["text"])
                field_scores.append(
                    {
                        "value": value,
                        "source_cell": row["coord"],
                        "whole_page_value_and_position": any(
                            positioned(
                                line["text"],
                                [line["bbox"][k] for k in box_keys],
                                value,
                                row["box"],
                            )
                            for line in page["lines"]
                        ),
                        "crop_value_and_position": any(
                            positioned(line["text"], line["bbox"], value, row["box"])
                            for line in lines
                        )
                        and normalized(predicted.get(tuple(row["coord"]), ""))
                        in {normalized(value), normalized(row["text"])},
                    }
                )
            reports[name] = {
                "png_sha256": digest(folder / f"{name}.png"),
                "table_ms_whole": page["elapsed_ms"],
                "crop_recognition_ms": sum(
                    crop_results[f"{name}-{n}.png"]["elapsed_ms"] for n in range(len(found_cells))
                ),
                "whole_page_text": page["text"],
                "expected_cells": len(expected),
                "expected_merged": sum(max(key[2:]) > 1 for key in ref_by_cell),
                "correct_spans": len(ref_by_cell.keys() & predicted.keys()),
                "extra_spans": len(predicted.keys() - ref_by_cell.keys()),
                "correct_boxes_within_2_px": sum(
                    tuple(row["coord"]) in boxes
                    and all(
                        abs(a - b) <= 2
                        for a, b in zip(row["box"], boxes[tuple(row["coord"])], strict=True)
                    )
                    for row in expected
                ),
                "whole_page_cell_character_edits": sum(
                    distance(
                        normalized(row["text"]),
                        normalized(
                            " ".join(
                                line["text"]
                                for line in page["lines"]
                                if positioned(
                                    line["text"],
                                    [line["bbox"][k] for k in box_keys],
                                    "",
                                    row["box"],
                                )
                            )
                        ),
                    )
                    for row in expected
                ),
                "cell_character_edits": sum(
                    distance(normalized(text), normalized(predicted.get(coord, "")))
                    for coord, text in ref_by_cell.items()
                ),
                "cell_reference_chars": sum(len(normalized(text)) for text in ref_by_cell.values()),
                "found_cells": found_cells,
                "fields": field_scores,
            }
        return {
            "baseline_product": "7a23d3e95772a2e22136f342083484d20dd66a17",
            "input_kind": "authored_synthetic",
            "edge_method": edge_method,
            "algorithm_sha256": digest(Path(__file__)),
            "legacy_fixture_runner_sha256": digest(OLD / "ocr_study.py"),
            "transfer_panel_sha256": digest(HERE / "transfer-panel.json"),
            "repeat_panel_sha256": digest(HERE / "repeat-panel.json"),
            "font_sha256": digest(font),
            "worker_sha256": digest(OLD / "tesseract_worker.cjs"),
            "traineddata_sha256": pieces["traineddata_sha256"],
            "python": platform.python_version(),
            "platform": platform.platform(),
            "numpy": np.__version__,
            "pillow": Image.__version__,
            "node": pieces["node"],
            "segmentation_and_write_ms": round(segment_seconds * 1000, 2),
            "crop_worker_peak_rss_bytes": pieces["peak_process_rss_bytes"],
            "whole_worker_peak_rss_bytes": whole["peak_process_rss_bytes"],
            "components": pieces["components"],
            "core": pieces["core"],
            "wrapper": pieces["wrapper"],
            "parent_rss_bytes": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
            "pages": reports,
            "negative_controls": {
                name: len(segments[name]) for name in ("unruled", "damaged", "blank")
            },
        }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    for name in ("node", "lang", "font", "output"):
        parser.add_argument(name, type=Path)
    parser.add_argument(
        "--edge-method", choices=("mean-coverage", "continuous-run"), default="continuous-run"
    )
    opts = parser.parse_args()
    result = evaluate(opts.node, opts.lang, opts.font, opts.edge_method)
    with opts.output.open("x", encoding="utf-8") as out:
        json.dump(result, out, ensure_ascii=False, indent=2)
        out.write("\n")

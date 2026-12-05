"""Render the historical synthetic panel unchanged and an offline public notice with synthetic facts."""

import argparse
import hashlib
import importlib.util
import io
import json
import subprocess
from pathlib import Path
from unittest.mock import patch

from docx import Document
from PIL import Image, ImageDraw

from chiron import application_documents, application_render
from chiron.application_copilot import ApplicationCopilot
from chiron.application_workflow import prepare_application
from chiron.collectors.network import Page
from chiron.service import Chiron

HERE = Path(__file__).resolve().parent
PANEL = HERE.parent / "layout" / "evaluate.py"
CLIENT = HERE.parent / "final-client"


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def edit_copy(path):
    original_hash = sha(path)
    document = Document(path)
    first = next(p for p in document.paragraphs if p.text.strip())
    first.add_run(" [편집 확인]")
    copy = io.BytesIO()
    document.save(copy)
    copy.seek(0)
    assert any("[편집 확인]" in p.text for p in Document(copy).paragraphs)
    assert sha(path) == original_hash


def generate_line(directory, html):
    protocol = json.loads((CLIENT / "protocol.json").read_text())
    assert sha(html) == protocol["snapshot_sha256"], (
        "HTML differs from the registered public notice"
    )
    service = Chiron(directory / "line-data")
    owner = service.memory.create_account()["token"]
    app = ApplicationCopilot(service, owner)
    app.portfolio.import_file(owner, CLIENT / "portfolio.md", kind="portfolio")
    for fact in app.portfolio.inventory(owner)["facts"]:
        app.portfolio.review_fact(
            owner, fact["id"], status="user_confirmed", expected_version=fact["version"]
        )
    url = protocol["official_url"]
    with patch("chiron.job_intake.PublicHTTPS") as transport:
        transport.return_value.get.return_value = Page(url, html.read_text(encoding="utf-8"))
        workflow = prepare_application(app, source_url=url)
        transport.return_value.get.assert_called_once_with(url)
    return workflow, protocol


def inspect_line(panel, directory, html):
    workflow, protocol = generate_line(directory, html)
    office = directory / "line-office"
    office.mkdir()
    items = {(d["kind"], d["format"]): d for d in workflow["documents"]}
    kinds = sorted(application_documents.KINDS)
    assert len(items) == len(kinds) * 2
    for item in items.values():
        assert sha(Path(item["path"])) == item["sha256"]
    panel.run(
        "soffice",
        "-env:UserInstallation=" + (directory / "office-profile").as_uri(),
        "--headless",
        "--convert-to",
        "pdf",
        "--outdir",
        str(office),
        *(items[kind, "docx"]["path"] for kind in kinds),
    )
    sheet = Image.new("RGB", (580, len(kinds) * 390), "#dedede")
    draw = ImageDraw.Draw(sheet)
    cases = {}
    for row, kind in enumerate(kinds):
        source = Path(items[kind, "docx"]["path"])
        document = Document(source)
        edit_copy(source)
        needles = [
            protocol["expected_official_company"],
            protocol["expected_official_role"],
            "회귀 테스트" if kind == "cover_letter" else "Python",
        ]
        text = panel.tight(application_render.readback(source))
        assert all(panel.tight(n) in text for n in needles)
        assert "독서모임" not in text
        record = {
            "docx_tables": len(document.tables),
            "docx_images": len(document.inline_shapes),
            "docx_headings": sum(p.style.name.startswith("Heading") for p in document.paragraphs),
            "docx_edit_save_reopen_on_copy": True,
            "source_manifest_digests_match": True,
        }
        for col, (name, path) in enumerate(
            [
                ("pdf", Path(items[kind, "pdf"]["path"])),
                ("office_docx", office / (source.stem + ".pdf")),
            ]
        ):
            record[name], pages = panel.inspect_pdf(
                path, needles, directory / ("line-" + kind + "-" + name)
            )
            assert len(pages) == 1
            with Image.open(pages[0]) as image:
                image.thumbnail((245, 347))
                sheet.paste(image, (col * 290 + 15, row * 390 + 8))
            draw.text((col * 290 + 15, row * 390 + 361), f"LINE / {kind} / {name}", fill="black")
        cases[kind] = record
    sheet.save(directory / "line-pages.png")
    return {
        "source": protocol["official_url"],
        "transport": "offline_replay",
        "decoded_html_sha256": sha(html),
        "synthetic_portfolio_sha256": sha(CLIENT / "portfolio.md"),
        "company": protocol["expected_official_company"],
        "role": protocol["expected_official_role"],
        "workflow_state": workflow["state"],
        "eligibility": workflow["eligibility"],
        "cases": cases,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workdir", type=Path, required=True, help="New private work directory")
    parser.add_argument("--font", type=Path, required=True, help="Installed Korean TrueType font")
    parser.add_argument("--line-html", type=Path, required=True, help="Hash-matched public HTML")
    args = parser.parse_args()
    directory = args.workdir.resolve()
    directory.mkdir(mode=0o700)
    spec = importlib.util.spec_from_file_location("prior_layout_panel", PANEL)
    panel = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(panel)
    result = {
        "source_commit": subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=HERE, text=True
        ).strip(),
        "generator_sha256": sha(Path(application_documents.__file__)),
        "historical_evaluator_sha256": sha(PANEL),
        "synthetic": panel.evaluate(directory, args.font.resolve()),
        "line": inspect_line(panel, directory, args.line_html),
    }
    with (directory / "results.json").open("x", encoding="utf-8") as stream:
        json.dump(result, stream, indent=2, ensure_ascii=False)
        stream.write("\n")


if __name__ == "__main__":
    main()

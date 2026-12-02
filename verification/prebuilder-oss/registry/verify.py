"""Reproduce the two local M16 comparisons from reviewed packages in a disposable interpreter."""

import argparse
import base64
import hashlib
import io
import json
import os
import platform
import shutil
import subprocess
import sys
import sysconfig
import venv
import zipfile
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "src"))
from chiron.skill_evaluation import PACKAGE_TREES, PDF_CASES, XML_CASES, _package_tree  # noqa: E402
from chiron.skill_registry import discover_skills  # noqa: E402

CATALOG = ROOT / "configs/skill_registry.json"


def run_probe(code):
    # This process has an empty home, no DB, and only the two verified optional packages.
    import resource

    started = perf_counter()
    result = discover_skills(CATALOG, code, evaluate=True)["evaluation"]
    result["wall_seconds"] = round(perf_counter() - started, 6)
    factor = 1 if sys.platform == "darwin" else 1024
    result["parent_peak_rss_bytes"] = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * factor
    result["largest_child_peak_rss_bytes"] = (
        resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss * factor
    )
    return result


def frozen_product(work, py, env):
    product = "13a8d814a75d58b34c5c038f580eb86c543a6747"
    archived = subprocess.check_output(
        ["git", "archive", "--format=zip", product, "src/chiron"], cwd=ROOT
    )
    root = work / "product"
    with zipfile.ZipFile(io.BytesIO(archived)) as snapshot:
        snapshot.extractall(root)
    cases = []
    for kind, sample, expected, data in (
        *(
            ("pdf", name, expected, (ROOT / "src/chiron/skill_samples" / name).read_bytes())
            for name, _, expected in PDF_CASES
        ),
        *(("xml", name, expected, xml.encode()) for name, xml, expected in XML_CASES),
    ):
        cases.append(
            {
                "kind": kind,
                "name": sample,
                "expected": expected,
                "body": base64.b64encode(data).decode(),
                "sha256": hashlib.sha256(data).hexdigest(),
            }
        )
    report = json.loads(
        subprocess.check_output(
            [py, "-I", "-B", Path(__file__).with_name("product_probe.py"), root],
            cwd=work,
            env=env,
            input=json.dumps(cases).encode(),
            timeout=45,
        )
    )
    return {"commit": product, "pdf_preference": "stock auto (pypdf installed)", **report}


def run(args):
    wheel, site = args.pypdf_wheel, args.defusedxml_site
    with wheel.open("rb") as f:
        wheel_hash = hashlib.file_digest(f, "sha256").hexdigest()
    if wheel_hash != "5edb9b033dd55cecead9303370e6854c1a3b979669bde1c46024cde0228405b1":
        raise ValueError("The pypdf wheel does not match the release fingerprint")
    if _package_tree(site / "defusedxml") != PACKAGE_TREES["defusedxml"]:
        raise ValueError("Installed defusedxml differs from the upstream source tree")
    with TemporaryDirectory(prefix="chiron-m16-") as scratch:
        work = Path(scratch)
        venv.EnvBuilder(with_pip=False).create(work / "runtime")
        py = work / "runtime" / "bin" / "python"
        env = {"HOME": scratch, "TMPDIR": scratch}
        lib = Path(
            subprocess.check_output(
                [py, "-I", "-c", "import sysconfig;print(sysconfig.get_path('purelib'))"],
                env=env,
                cwd=work,
                text=True,
            ).strip()
        )
        with zipfile.ZipFile(wheel) as package:
            package.extractall(lib)
        shutil.copytree(
            site / "defusedxml", lib / "defusedxml", ignore=shutil.ignore_patterns("__pycache__")
        )
        info = "defusedxml-0.7.1.dist-info"
        (lib / info).mkdir()
        shutil.copyfile(site / info / "METADATA", lib / info / "METADATA")
        baseline = frozen_product(work, py, env)
        probes = {
            code: json.loads(
                subprocess.check_output(
                    [py, "-I", "-B", __file__, "--probe", code],
                    env=env,
                    cwd=work,
                    timeout=45,
                )
            )
            for code in ("ATTACHMENT_FAILED", "FEED_PARSE_FAILED")
        }
    return {
        "schema": "chiron.m16-comparison/1",
        "measured_at": datetime.now(UTC).isoformat(),
        "platform": {
            "os": platform.system(),
            "machine": platform.machine(),
            "python": platform.python_version(),
            "abi": sysconfig.get_config_var("SOABI"),
        },
        "pypdf_wheel_sha256": wheel_hash,
        "defusedxml_source_tree_sha256": PACKAGE_TREES["defusedxml"],
        "catalog_sha256": hashlib.sha256(CATALOG.read_bytes()).hexdigest(),
        "public_alpha": baseline,
        "probes": probes,
        "limitations": "One cold process per comparison; timings include child startup. Synthetic files, two backends per task. No production speed, independent or accuracy claim.",
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--probe", choices=("ATTACHMENT_FAILED", "FEED_PARSE_FAILED"))
    parser.add_argument("--pypdf-wheel", type=Path)
    parser.add_argument("--defusedxml-site", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.probe:
        print(json.dumps(run_probe(args.probe), ensure_ascii=False))
    else:
        if os.name != "posix" or not (args.pypdf_wheel and args.defusedxml_site and args.output):
            parser.error(
                "Use a POSIX benchmark host with --pypdf-wheel, --defusedxml-site and --output"
            )
        args.output.write_text(json.dumps(run(args), ensure_ascii=False, indent=2) + "\n")

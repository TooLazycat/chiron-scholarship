"""Install the delivered core wheel offline in a new virtual environment."""

import argparse
import hashlib
import json
import os
import subprocess
import sys
import venv
from pathlib import Path


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--venv", required=True, type=Path)
    args = parser.parse_args()
    if sys.version_info < (3, 12):  # noqa: UP036 -- this installer also runs before the package is installed.
        parser.error("Python 3.12 or newer is required")
    root = Path(__file__).resolve().parents[1]
    manifest = root / "RELEASE-MANIFEST.json"
    if not manifest.is_file():
        parser.error(
            "Use the release ZIP for an offline install, or run python run_chiron.py from a checkout"
        )
    entries = json.loads(manifest.read_text(encoding="utf-8"))["files"]
    wheels = list((root / "dist").glob("project_chiron-*.whl"))
    if len(wheels) != 1:
        parser.error("Expected exactly one bundled CHIRON wheel")
    wheel = wheels[0]
    if hashlib.sha256(wheel.read_bytes()).hexdigest() != entries.get("dist/" + wheel.name):
        parser.error("Bundled wheel does not match the release manifest")
    target = args.venv.absolute()
    if target.exists():
        parser.error("Select a new environment path so existing packages are preserved")
    venv.EnvBuilder(with_pip=True).create(target)
    executable = target / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    subprocess.run(
        [
            executable,
            "-m",
            "pip",
            "--disable-pip-version-check",
            "install",
            "--no-index",
            "--no-deps",
            wheel,
        ],
        check=True,
    )
    subprocess.run([executable, "-m", "chiron", "--version"], check=True, cwd=target)


if __name__ == "__main__":
    main()

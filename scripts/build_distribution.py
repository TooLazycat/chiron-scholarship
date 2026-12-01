"""Build a wheel and a release ZIP from one Git object with an offline build environment."""

import argparse
import hashlib
import importlib.metadata
import json
import os
import subprocess
import sys
import tempfile
import tomllib
from pathlib import Path

if __package__:
    from .package_release import ROOT, build, git_files
else:
    from package_release import ROOT, build, git_files


def distribution(revision, output, houses, *, public=False):
    commit = subprocess.check_output(
        ["git", "rev-parse", "--verify", revision + "^{commit}"], cwd=ROOT, text=True
    ).strip()
    files = git_files(commit, public=public, targets=houses)
    output = output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    with tempfile.TemporaryDirectory(prefix="chiron-build-") as tmp:
        source = Path(tmp)
        for name, content in files.items():
            target = source / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(content)
        config = tomllib.loads((source / "pyproject.toml").read_text(encoding="utf-8"))
        for requirement in config["build-system"]["requires"]:
            name, version = requirement.split("==", 1)
            if importlib.metadata.version(name) != version:
                raise ValueError("Prepare the pinned offline build environment from pyproject.toml")
        env = os.environ | {"SOURCE_DATE_EPOCH": "1795846221", "PYTHONHASHSEED": "0", "TZ": "UTC"}
        subprocess.run(
            [
                sys.executable,
                "-I",
                "-m",
                "pip",
                "--isolated",
                "--disable-pip-version-check",
                "wheel",
                "--no-cache-dir",
                "--no-index",
                "--no-build-isolation",
                "--no-deps",
                "--wheel-dir",
                str(output),
                ".",
            ],
            cwd=source,
            env=env,
            check=True,
            stdout=sys.stderr,
        )
    version = config["project"]["version"]
    wheel = output / f"project_chiron-{version}-py3-none-any.whl"
    bundle = output / f"project-chiron-v{version}.zip"
    zip_sha = build(bundle, wheel, commit, houses, public=public)
    return {
        "commit": commit,
        "version": version,
        "files": {
            wheel.name: {
                "sha256": hashlib.sha256(wheel.read_bytes()).hexdigest(),
                "bytes": wheel.stat().st_size,
            },
            bundle.name: {"sha256": zip_sha, "bytes": bundle.stat().st_size},
        },
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--revision", default="HEAD")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--wheelhouse", action="append", default=[], metavar="TARGET=PATH")
    parser.add_argument(
        "--public", action="store_true", help="Bundle one authored fixture and no observed datasets"
    )
    opts = parser.parse_args()
    selections = dict(item.split("=", 1) for item in opts.wheelhouse)
    if len(selections) != len(opts.wheelhouse):
        parser.error("Each target can occur only once")
    print(
        json.dumps(
            distribution(
                opts.revision,
                opts.output,
                {k: Path(v) for k, v in selections.items()},
                public=opts.public,
            ),
            indent=2,
        )
    )

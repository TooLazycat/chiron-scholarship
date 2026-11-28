"""Run the 248 unmodified 0.2.1 tests against candidate source in an isolated overlay."""

import argparse
import io
import json
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import tomllib
from pathlib import Path

BASELINE = "1540673b00f0582e6dbb913e3a0755a72d8d836e"


def measure(reference, candidate, interpreter):
    pinned = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=reference, text=True).strip()
    if pinned != BASELINE:
        raise ValueError("Reference must identify the pinned release")
    archived = subprocess.check_output(["git", "archive", "--format=tar", BASELINE], cwd=reference)
    with tempfile.TemporaryDirectory(prefix="chiron-prior-suite-") as folder:
        tree = Path(folder) / "source"
        tree.mkdir()
        with tarfile.open(fileobj=io.BytesIO(archived)) as tar:
            tar.extractall(tree, filter="data")
        # Production, CLI, install and configuration paths come from the supplied candidate. The old tests stay intact.
        roots = ("src/chiron", "scripts", "configs", "plugins", ".agents/plugins", ".claude-plugin")
        for name in roots:
            previous = tree / name
            incoming = candidate / name
            if previous.exists():
                shutil.rmtree(previous)
            if incoming.is_dir():
                shutil.copytree(
                    incoming,
                    previous,
                    ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "*.egg-info"),
                )
        for name in (
            "pyproject.toml",
            "run_chiron.py",
            "install.sh",
            "install.ps1",
            "requirements-mcp-macos.txt",
        ):
            if (candidate / name).is_file():
                shutil.copy2(candidate / name, tree / name)
        data_files = tomllib.loads((candidate / "pyproject.toml").read_text(encoding="utf-8"))[
            "tool"
        ]["setuptools"]["data-files"]
        for paths in data_files.values():
            for path in paths:
                relative = Path(path)
                if relative.is_absolute() or ".." in relative.parts or relative.parts[0] == "tests":
                    raise ValueError("Unexpected distribution data path in overlay")
                target = tree / relative
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(candidate / relative, target)
        env = {
            k: v for k, v in os.environ.items() if not k.startswith("CHIRON_") and k != "PYTHONPATH"
        }
        env.update(PYTHONDONTWRITEBYTECODE="1", PYTHONUTF8="1")
        cmd = [
            interpreter,
            "-I",
            "-B",
            reference / "benchmarks/compatibility/gate.py",
            "--worker",
            "suite",
            "--tree",
            tree,
            "--db",
            Path(folder) / "db",
        ]
        child = subprocess.run(cmd, cwd=tree, env=env, capture_output=True, check=True, timeout=300)
        result = json.loads(child.stdout)
    return {"baseline_test_source_commit": BASELINE, "overlay_sources": list(roots), "run": result}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--baseline-tree", required=True, type=Path)
    p.add_argument("--tree", required=True, type=Path)
    p.add_argument("--python", required=True, type=Path)
    p.add_argument("--output", required=True, type=Path)
    a = p.parse_args()
    report = measure(a.baseline_tree.resolve(), a.tree.resolve(), a.python.absolute())
    a.output.write_text(json.dumps(report, indent=2) + "\n")
    if not report["run"]["successful"] or report["run"]["ran"] != 248:
        sys.exit(1)


if __name__ == "__main__":
    main()

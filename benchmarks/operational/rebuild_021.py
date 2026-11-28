"""Rebuild the v0.2.1rc1 wheel and release ZIP twice offline from the pinned Git object."""

import argparse
import hashlib
import io
import json
import os
import subprocess
import sys
import tarfile
import tempfile
import zipfile
from pathlib import Path

BASELINE = "1540673b00f0582e6dbb913e3a0755a72d8d836e"
ZIP_SHA = "831b69a81f669166d8e072aed1ce3272152d8d7588bbe51782a7df0966eb4a07"
WHEEL_SHA = "60cf0276b304d37e1a0515eee29caf887ba65ba01b11418c481b898f8349966f"
WHEEL = "project_chiron-0.2.1rc1-py3-none-any.whl"
ABIS = ("312", "314", "315")


def file_hash(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def run(tree, release, build_python):
    actual = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=tree, text=True).strip()
    if actual != BASELINE:
        raise ValueError("Use the pinned v0.2.1rc1 checkout")
    verified = json.loads(
        subprocess.check_output(
            [sys.executable, tree / "scripts/verify_release.py", release, "--sha256", ZIP_SHA],
            cwd=tree,
        )
    )
    if verified["git_commit"] != BASELINE:
        raise ValueError("Unexpected Git commit in manifest")
    blob = subprocess.check_output(["git", "archive", "--format=tar", BASELINE], cwd=tree)
    build_env = {
        **os.environ,
        "TZ": "UTC",
        "SOURCE_DATE_EPOCH": "1795846221",
        "PYTHONHASHSEED": "0",
        "PIP_NO_INDEX": "1",
        "PIP_DISABLE_PIP_VERSION_CHECK": "1",
    }
    versions = json.loads(
        subprocess.check_output(
            [
                build_python,
                "-I",
                "-c",
                'import importlib.metadata as m, json, platform; print(json.dumps({"python":platform.python_version(), **{p:m.version(p) for p in ("pip","setuptools")}}))',
            ],
            env=build_env,
        )
    )
    builds = []
    with tempfile.TemporaryDirectory(prefix="chiron-double-build-") as folder:
        base = Path(folder)
        targets = {}
        with zipfile.ZipFile(release) as bundle:
            shipped_hash = hashlib.sha256(bundle.read("project-chiron/dist/" + WHEEL)).hexdigest()
            if shipped_hash != WHEEL_SHA:
                raise ValueError("Unexpected embedded wheel digest")
            for abi in ABIS:
                label = "macos-arm64-cp" + abi
                target = base / label
                target.mkdir()
                manifest = json.loads((tree / "configs/wheelhouses" / f"{label}.json").read_bytes())
                for item in manifest["wheels"]:
                    name = item["filename"]
                    if Path(name).name != name:
                        raise ValueError("Invalid wheel name")
                    body = bundle.read(f"project-chiron/wheelhouses/{label}/{name}")
                    if hashlib.sha256(body).hexdigest() != item["sha256"]:
                        raise ValueError("Vendored package differs from the source manifest")
                    (target / name).write_bytes(body)
                (target / "requirements.lock").write_bytes(
                    bundle.read(f"project-chiron/wheelhouses/{label}/requirements.lock")
                )
                targets[label] = target
        for sequence in (1, 2):
            dest = base / str(sequence)
            source = dest / "source"
            source.mkdir(parents=True)
            with tarfile.open(fileobj=io.BytesIO(blob), mode="r:") as archive:
                archive.extractall(source, filter="data")
            subprocess.run(
                [
                    build_python,
                    "-I",
                    "-m",
                    "pip",
                    "--disable-pip-version-check",
                    "--no-cache-dir",
                    "wheel",
                    "--no-index",
                    "--no-build-isolation",
                    "--no-deps",
                    "--wheel-dir",
                    dest,
                    ".",
                ],
                cwd=source,
                env=build_env,
                check=True,
                stdout=subprocess.DEVNULL,
                timeout=180,
            )
            wheel = dest / WHEEL
            archive_path = dest / "project-chiron-v0.2.1rc1.zip"
            command = [
                build_python,
                tree / "scripts/package_release.py",
                "--revision",
                BASELINE,
                "--wheel",
                wheel,
                "--output",
                archive_path,
            ]
            for label, target in targets.items():
                command.extend(["--wheelhouse", f"{label}={target}"])
            subprocess.run(
                command, cwd=tree, env=build_env, check=True, stdout=subprocess.DEVNULL, timeout=180
            )
            builds.append(
                {
                    "wheel_sha256": file_hash(wheel),
                    "zip_sha256": file_hash(archive_path),
                    "wheel_bytes": wheel.stat().st_size,
                    "zip_bytes": archive_path.stat().st_size,
                }
            )
    matched = all(
        row["wheel_sha256"] == WHEEL_SHA and row["zip_sha256"] == ZIP_SHA for row in builds
    )
    return {
        "commit": BASELINE,
        "source_date_epoch": 1795846221,
        "original_release": verified,
        "build_environment": versions,
        "network_use": "offline pip, reviewed vendored wheels from verified ZIP",
        "independent_builds": builds,
        "both_match_distributed_release": matched,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tree", type=Path, required=True)
    parser.add_argument("--release", type=Path, required=True)
    parser.add_argument("--build-python", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    out = run(args.tree.resolve(), args.release.resolve(), args.build_python.absolute())
    args.output.write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    if not out["both_match_distributed_release"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()

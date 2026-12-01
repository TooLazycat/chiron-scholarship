"""Build a USB-transferable, single-commit Git checkout from a verified release."""

import argparse
import hashlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib
import zipfile
from pathlib import Path

if __package__:
    from .verify_device import ALPHA_PIN, RC4_PRODUCT, RC6_PRODUCT, alpha_pin
    from .verify_release import MANIFEST, PREFIX, verify
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from verify_device import ALPHA_PIN, RC4_PRODUCT, RC6_PRODUCT, alpha_pin
    from verify_release import MANIFEST, PREFIX, verify

ROOT = Path(__file__).resolve().parents[1]
BRANCH = "verify/frozen-product"
KIT = "macos-arm64-cp314"


def git(*args, cwd=ROOT, data=None):
    return subprocess.run(
        ["git", *args], cwd=cwd, input=data, capture_output=True, check=True
    ).stdout


def snapshot(directory, commit, source=ROOT):
    # Pack exactly this commit and its current tree. Parent commit metadata, local
    # Git config, remotes, credentials, hooks and untracked files never enter the kit.
    entries = git("ls-tree", "-rt", "--format=%(objectname)", commit, cwd=source).splitlines()
    tree = git("rev-parse", commit + "^{tree}", cwd=source).strip()
    object_ids = sorted({commit.encode(), tree, *entries})
    ref = directory / "refs" / "heads" / BRANCH
    ref.parent.mkdir(parents=True)
    (directory / "objects/pack").mkdir(parents=True)
    (directory / "HEAD").write_bytes(f"ref: refs/heads/{BRANCH}\n".encode())
    ref.write_bytes(commit.encode() + b"\n")
    (directory / "shallow").write_bytes(ref.read_bytes())
    (directory / "config").write_bytes(b"[core]\n\trepositoryformatversion = 0\n\tbare = true\n")
    git(
        "-c",
        "pack.threads=1",
        "pack-objects",
        str(directory / "objects/pack/pack"),
        cwd=source,
        data=b"\n".join(object_ids) + b"\n",
    )
    git("fsck", "--full", "--strict", cwd=directory)


def package(release, expected, target):
    verified = verify(release, expected_sha256=expected)
    commit = verified["git_commit"]
    rc6_receipt = Path("verification/v030rc6/distribution.json")
    if commit == RC6_PRODUCT:
        # Both packages have the same commit and filenames. Only the QA archive
        # contains the historical 218-record cohort for the device protocol.
        qa = json.loads((ROOT / rc6_receipt).read_bytes())["kits"]["qa"]
        qa_zip = qa["files"]["project-chiron-v0.3.0rc6.zip"]["sha256"]
        if qa["git_commit"] != commit or verified["zip_sha256"] != qa_zip:
            raise ValueError("The rc6 device kit requires the recorded QA archive")
    version = tomllib.loads(git("show", f"{commit}:pyproject.toml").decode())["project"]["version"]
    if version == "0.3.1":
        pin = alpha_pin()
        if (commit, verified["zip_sha256"]) != (pin["product_commit"], pin["qa_zip_sha256"]):
            raise ValueError("The Public Alpha device kit requires the recorded QA archive")
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
        stage = Path(tmp)
        folder = stage / "source.git"
        snapshot(folder, commit)
        with zipfile.ZipFile(release) as src:
            inventory = json.loads(src.read(PREFIX + MANIFEST))["files"]
            wheels = [
                name for name in inventory if re.fullmatch(r"dist/project_chiron-[^/]+\.whl", name)
            ]
            if len(wheels) != 1:
                raise ValueError("Expected one CHIRON release wheel")
            wheel = wheels[0]
            panel = "benchmarks/hardening_022/panel.json"
            for path in (panel, "benchmarks/hardening_022/regression.json"):
                if hashlib.sha256(git("show", f"{commit}:{path}")).hexdigest() != inventory[path]:
                    raise ValueError(f"Git and release input differ: {path}")
            files = {"wheels/" + Path(wheel).name: src.read(PREFIX + wheel)}
            for name in inventory:
                if name.startswith(f"wheelhouses/{KIT}/"):
                    files[name.removeprefix("wheelhouses/")] = src.read(PREFIX + name)
            lock = f"{KIT}/requirements.lock"
            receipt = {
                "schema": 1,
                "commit": commit,
                "branch": BRANCH,
                "release_sha256": expected,
                "wheel": "wheels/" + Path(wheel).name,
                "wheel_sha256": inventory[wheel],
                "panel_sha256": inventory[panel],
                "regression_sha256": inventory["benchmarks/hardening_022/regression.json"],
                "macos_lock_sha256": hashlib.sha256(files[lock]).hexdigest()
                if lock in files
                else None,
            }
            if commit == RC6_PRODUCT:
                receipt["distribution"] = qa["distribution"]
                if inventory[wheel] != qa["files"][Path(wheel).name]["sha256"]:
                    raise ValueError("The rc6 QA wheel differs from the distribution receipt")
                files["quality/" + rc6_receipt.as_posix()] = (ROOT / rc6_receipt).read_bytes()
            if version == "0.3.1":
                if inventory[wheel] != pin["qa_wheel_sha256"]:
                    raise ValueError("The Public Alpha QA wheel differs from its pin")
                receipt["distribution"] = "development-qa"
                files["quality/" + ALPHA_PIN.as_posix()] = (ROOT / ALPHA_PIN).read_bytes()
            if commit in {RC4_PRODUCT, RC6_PRODUCT} or version == "0.3.1":
                tools = ("scripts/verify_device.py", "scripts/rc4_collection_probe.py")
                for tool in tools:
                    files["quality/" + tool] = (ROOT / tool).read_bytes()
                receipt["quality_tools"] = {
                    Path(tool).name: hashlib.sha256(files["quality/" + tool]).hexdigest()
                    for tool in tools
                }
                files["START-HERE.md"] = (ROOT / "docs/DEVICE-VERIFICATION.md").read_bytes()
            else:
                files["START-HERE.md"] = src.read(PREFIX + "docs/DEVICE-VERIFICATION.md")
            files["DEVICE-KIT.json"] = (json.dumps(receipt, indent=2) + "\n").encode()
        for entry in folder.rglob("*"):
            if entry.is_file():
                files[entry.relative_to(stage).as_posix()] = entry.read_bytes()
        archive = stage / "kit.zip"
        with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_STORED) as kit:
            for name, content in sorted(files.items()):
                kit.writestr(zipfile.ZipInfo(name, (2020, 1, 1, 0, 0, 0)), content)
        with target.open("xb") as dest, archive.open("rb") as source:
            shutil.copyfileobj(source, dest)
        with target.open("rb") as stream:
            return receipt | {"kit_sha256": hashlib.file_digest(stream, "sha256").hexdigest()}


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--release", required=True, type=Path)
    cli.add_argument("--sha256", required=True)
    cli.add_argument("--output", required=True, type=Path)
    args = cli.parse_args()
    print(json.dumps(package(args.release, args.sha256, args.output), indent=2))

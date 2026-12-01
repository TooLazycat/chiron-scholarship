"""Verify both frozen rc6 kits and prepare a local, public-only prerelease directory."""

import argparse
import hashlib
import json
import shutil
import sys
import tempfile
from pathlib import Path

if __package__:
    from .verify_release import verify
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from verify_release import verify

ROOT = Path(__file__).resolve().parents[1]
PRODUCT = "5f521673f6cac8a7c589b3e29e54101fb37fbc8b"
RECORD = ROOT / "verification/v030rc6/distribution.json"
NOTES = ROOT / "verification/rc6-validation/prerelease-notes.md"
BUNDLE = "project-chiron-v0.3.0rc6.zip"


def fingerprint(path):
    if path.is_symlink() or not path.is_file():
        raise ValueError(f"Expected an ordinary file: {path.name}")
    with path.open("rb") as handle:
        return {
            "sha256": hashlib.file_digest(handle, "sha256").hexdigest(),
            "bytes": path.stat().st_size,
        }


def check_kit(directory, reference):
    manifest_path = directory / "checksums.json"
    manifest_hash = fingerprint(manifest_path)
    expected = {key: reference[key] for key in ("git_commit", "version", "distribution", "files")}
    if expected["git_commit"] != PRODUCT or json.loads(manifest_path.read_bytes()) != expected:
        raise ValueError("The kit manifest differs from the frozen distribution record")
    files = expected["files"]
    if set(p.name for p in directory.iterdir()) != {*files, "checksums.json"}:
        raise ValueError("Unexpected or missing entries in kit")
    for name, identity in files.items():
        if fingerprint(directory / name) != identity:
            raise ValueError(f"File differs from the frozen distribution record: {name}")
    archive = verify(directory / BUNDLE, expected_sha256=files[BUNDLE]["sha256"])
    # Frozen QA ZIP predates the distribution key; its checksum and complete
    # member manifest bind the archive to this QA record. Public ZIP must name its audience.
    allowed = (
        (None, "development-qa")
        if expected["distribution"] == "development-qa"
        else ("public-synthetic",)
    )
    if archive.get("distribution") not in allowed or archive["git_commit"] != PRODUCT:
        raise ValueError("ZIP contents identify a different kit or product")
    return {"assets": files | {"checksums.json": manifest_hash}, "archive": archive}


def stage(kits, output):
    reference = json.loads(RECORD.read_bytes())["kits"]
    if output.exists() or output.is_symlink():
        raise ValueError("Choose a new output directory")
    if output.resolve().is_relative_to(kits.resolve()):
        raise ValueError("Choose a staging directory outside the distribution inputs")
    checked = {name: check_kit(kits / name, reference[name]) for name in ("public", "qa")}
    # Populate privately before exposing a complete selection under assets/.
    with tempfile.TemporaryDirectory(dir=output.parent) as temporary:
        scratch = Path(temporary)
        assets = scratch / "assets"
        assets.mkdir()
        for name, identity in checked["public"]["assets"].items():
            staged = assets / name
            shutil.copyfile(kits / "public" / name, staged)
            if fingerprint(staged) != identity:
                raise ValueError(f"Staged asset changed: {name}")
        note = scratch / "release-notes.md"
        shutil.copyfile(NOTES, note)
        note_hash = fingerprint(note)
        output.mkdir()
        note.rename(output / note.name)
        assets.rename(output / "assets")
    return {
        "schema": "chiron.rc6-prerelease-staging/1",
        "product_commit": PRODUCT,
        "release_notes": note_hash,
        "upload_assets": checked["public"]["assets"],
        "verified_archives": {name: item["archive"] for name, item in checked.items()},
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--kits", required=True, type=Path, help="Parent containing public/ and qa/"
    )
    parser.add_argument("--output", required=True, type=Path, help="New local directory")
    args = parser.parse_args()
    try:
        report = stage(args.kits, args.output)
    except (OSError, ValueError) as exc:
        parser.exit(1, f"Staging failed: {exc}\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()

"""Check a CHIRON release ZIP and its manifest without extracting or executing it."""

import argparse
import hashlib
import json
import re
import zipfile
from pathlib import Path

if __package__:
    from .install_source import MAX_ARCHIVE, inspect_zip
else:
    from install_source import MAX_ARCHIVE, inspect_zip

PREFIX = "project-chiron/"
MANIFEST = "RELEASE-MANIFEST.json"


def verify(path: Path, *, expected_sha256: str | None = None) -> dict:
    if path.stat().st_size > MAX_ARCHIVE:
        raise ValueError("Release archive exceeds the size limit")
    with path.open("rb") as stream:
        archive_sha = hashlib.file_digest(stream, "sha256").hexdigest()
        if expected_sha256 is not None and archive_sha != expected_sha256.lower():
            raise ValueError("Archive SHA-256 differs from the supplied value")
        stream.seek(0)
        with zipfile.ZipFile(stream) as bundle:
            members = inspect_zip(bundle, MAX_ARCHIVE)
            names = list(members)
            if names.count(PREFIX + MANIFEST) != 1 or len(names) != len(set(names)):
                raise ValueError("Missing manifest or duplicate member")
            if members[PREFIX + MANIFEST].file_size > 2_000_000:
                raise ValueError("Manifest exceeds the size limit")
            manifest = json.loads(bundle.read(PREFIX + MANIFEST))
            commit = manifest.get("git_commit") if isinstance(manifest, dict) else None
            if not isinstance(commit, str) or not re.fullmatch(
                r"[0-9a-f]{40}([0-9a-f]{24})?", commit
            ):
                raise ValueError("Invalid Git commit in manifest")
            files = manifest.get("files")
            if not isinstance(files, dict) or not files or MANIFEST in files:
                raise ValueError("Invalid file inventory in manifest")
            if set(names) != {PREFIX + name for name in (*files, MANIFEST)}:
                raise ValueError("Archive members differ from the manifest")
            for name, expected in files.items():
                with bundle.open(PREFIX + name) as member:
                    if hashlib.file_digest(member, "sha256").hexdigest() != expected:
                        raise ValueError(f"File SHA-256 mismatch: {name}")
    return {
        "git_commit": commit,
        "verified_files": len(files),
        "zip_sha256": archive_sha,
        **({"distribution": manifest["distribution"]} if "distribution" in manifest else {}),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--sha256", help="Expected SHA-256 of the complete release ZIP")
    args = parser.parse_args()
    try:
        result = verify(args.archive, expected_sha256=args.sha256)
    except (OSError, ValueError, zipfile.BadZipFile) as exc:
        parser.exit(1, f"Verification failed: {exc}\n")
    print(json.dumps(result, indent=2))

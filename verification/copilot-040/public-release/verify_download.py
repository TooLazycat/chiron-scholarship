"""Check a flat GitHub release download against its frozen kit and the publication record."""

import argparse
import hashlib
import json
import subprocess
import sys
from pathlib import Path
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
REFERENCE = HERE.parent / "final-release"
PRODUCT = "2d0d301e5824c28f29a71bdca9a28aa5c5d37fca"


def verify_download(folder):
    publication = json.loads((HERE / "github-publication.json").read_bytes())
    identity = json.loads((REFERENCE / "identity.json").read_bytes())
    if identity["git_commit"] != publication["git_commit"] or identity["git_commit"] != PRODUCT:
        raise ValueError("The release and frozen kit identify different products")
    files = {Path(r["file"]).name: r for r in identity["files"]}
    extras = {"SHA256SUMS", "SHA256SUMS.github", "checksums.json"}
    assets = {r["name"]: r for r in publication["assets"]}
    if set(assets) != files.keys() | extras or {p.name for p in folder.iterdir()} != set(assets):
        raise ValueError("Missing or unexpected release files")
    sums = (REFERENCE / "SHA256SUMS").read_bytes()
    if sums != (folder / "SHA256SUMS").read_bytes():
        raise ValueError("Frozen kit checksum list differs")
    flat = "".join(r["sha256"] + "  " + name + "\n" for name, r in files.items())
    if (folder / "SHA256SUMS.github").read_bytes() != flat.encode():
        raise ValueError("The flat checksum list differs from the frozen file list")
    expected_json = {
        "version": identity["version"],
        "git_commit": PRODUCT,
        "distribution": "public-synthetic",
        "files": {name: {k: r[k] for k in ("sha256", "bytes")} for name, r in files.items()},
    }
    if json.loads((folder / "checksums.json").read_bytes()) != expected_json:
        raise ValueError("The published JSON checksum list differs")
    records = []
    for name, remote in sorted(assets.items()):
        path = folder / name
        if path.is_symlink() or not path.is_file():
            raise ValueError(f"Expected a regular file for {name}")
        with path.open("rb") as handle:
            digest = hashlib.file_digest(handle, "sha256").hexdigest()
        size = path.stat().st_size
        if remote["digest"] != f"sha256:{digest}" or remote["size"] != size:
            raise ValueError(f"GitHub digest or size differs for {name}")
        if name in files and (files[name]["sha256"], files[name]["bytes"]) != (digest, size):
            raise ValueError(f"Different product bytes for {name}")
        records.append({"name": name, "bytes": size, "sha256": digest})
    installer = "project-chiron-v0.4.0.zip"
    manifest = json.loads(
        subprocess.check_output(
            [
                sys.executable,
                str(HERE.parents[2] / "scripts" / "verify_release.py"),
                str(folder / installer),
                "--sha256",
                files[installer]["sha256"],
            ]
        )
    )
    if (manifest["git_commit"], manifest["distribution"]) != (PRODUCT, "public-synthetic"):
        raise ValueError("The installer identifies a different product or audience")
    with ZipFile(folder / "project-chiron-0.4.0-source.zip") as archive:
        if archive.comment.decode("ascii") != PRODUCT:
            raise ValueError("Source archive does not identify the product commit")
    return {
        "tag": publication["tag"],
        "release_id": publication["release_id"],
        "source": "github-release-download",
        "product_commit": PRODUCT,
        "release_assets_checked": len(records),
        "frozen_product_files_matched": len(files),
        "source_git_archive_commit_verified": True,
        "installer": manifest,
        "files": records,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("download", type=Path)
    args = parser.parse_args()
    print(json.dumps(verify_download(args.download), indent=2))

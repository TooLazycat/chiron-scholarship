"""Generate a deterministic CycloneDX inventory from verified release wheelhouses."""

import argparse
import email
import hashlib
import json
import re
import tomllib
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]


def bill(root: Path, houses: dict[str, Path]) -> dict:
    project = tomllib.loads((root / "pyproject.toml").read_text())["project"]
    components = {}
    distributions = {}
    for target, directory in sorted(houses.items()):
        if not re.fullmatch(r"[a-z0-9-]+", target):
            raise ValueError("Unexpected wheelhouse target")
        index = json.loads((root / "configs" / "wheelhouses" / (target + ".json")).read_bytes())
        if index["target"] != target:
            raise ValueError("Wheelhouse target mismatch")
        for row in index["wheels"]:
            filename = row["filename"]
            if Path(filename).name != filename or not filename.endswith(".whl"):
                raise ValueError("Expected a wheel basename")
            binary = directory / filename
            with binary.open("rb") as stream:
                digest = hashlib.file_digest(stream, "sha256").hexdigest()
            if digest != row["sha256"]:
                raise ValueError("Wheel differs from the versioned release inventory")
            with ZipFile(binary) as archive:
                (path,) = (
                    name for name in archive.namelist() if name.endswith(".dist-info/METADATA")
                )
                if archive.getinfo(path).file_size > 2_000_000:
                    raise ValueError("Metadata exceeds the release verification limit")
                metadata = email.message_from_bytes(archive.read(path))
            name = re.sub(r"[-_.]+", "-", metadata["Name"]).lower()
            if (
                name != re.sub(r"[-_.]+", "-", row["name"]).lower()
                or metadata["Version"] != row["version"]
            ):
                raise ValueError("Unexpected wheel name or version")
            license_id = metadata["License-Expression"] or metadata["License"]
            purl = f"pkg:pypi/{name}@{row['version']}"
            component = {
                "type": "library",
                "bom-ref": purl,
                "purl": purl,
                "name": name,
                "version": row["version"],
                "licenses": [{"expression": license_id}] if license_id else [],
            }
            if components.setdefault(purl, component) != component:
                raise ValueError("Inconsistent metadata between native wheels")
            ref = distributions.setdefault(purl, {}).setdefault(
                filename,
                {
                    "type": "distribution",
                    "url": row["url"],
                    "hashes": [{"alg": "SHA-256", "content": digest}],
                    "targets": [],
                },
            )
            if ref["url"] != row["url"] or ref["hashes"][0]["content"] != digest:
                raise ValueError("Ambiguous native distribution")
            ref["targets"].append(target)
    for name, artifacts in distributions.items():
        references = []
        for filename, entry in sorted(artifacts.items()):
            targets = entry.pop("targets")
            references.append({**entry, "comment": filename + " (" + ", ".join(targets) + ")"})
        components[name]["externalReferences"] = references
    return {
        "bomFormat": "CycloneDX",
        "specVersion": "1.6",
        "version": 1,
        "metadata": {
            "component": {
                "type": "application",
                "name": project["name"],
                "version": project["version"],
            }
        },
        "components": [components[key] for key in sorted(components)],
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--wheelhouse", action="append", required=True, metavar="TARGET=PATH")
    parser.add_argument("--output", required=True, type=Path)
    options = parser.parse_args()
    supplied = dict(item.split("=", 1) for item in options.wheelhouse)
    if len(supplied) != len(options.wheelhouse):
        parser.error("Duplicate target")
    result = bill(ROOT, {key: Path(value) for key, value in supplied.items()})
    options.output.write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )

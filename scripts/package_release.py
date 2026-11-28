"""Package an exact Git tree and a matching pure-Python wheel with deterministic metadata."""

import argparse
import hashlib
import io
import json
import subprocess
import tarfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def build(output: Path, wheel: Path, revision: str) -> str:
    commit = subprocess.check_output(
        ["git", "rev-parse", "--verify", revision + "^{commit}"], cwd=ROOT, text=True
    ).strip()
    blob = subprocess.check_output(["git", "archive", "--format=tar", commit], cwd=ROOT)
    with tarfile.open(fileobj=io.BytesIO(blob)) as archive:
        files = {part.name: archive.extractfile(part).read() for part in archive if part.isfile()}
    for name in files:
        parts = Path(name).parts
        if (
            parts[0] in {"data", "dist", ".git", ".venv"}
            or name.endswith((".pyc", ".sqlite3", ".env", ".pem"))
            or "__pycache__" in parts
        ):
            raise ValueError(f"Unexpected release file: {name}")
    with zipfile.ZipFile(wheel) as binary:
        expected = {
            name.removeprefix("src/"): contents
            for name, contents in files.items()
            if name.startswith("src/chiron/")
        }
        installed = {
            name
            for name in binary.namelist()
            if name.startswith("chiron/") and not name.endswith("/")
        }
        if set(expected) != installed or any(
            binary.read(name) != body for name, body in expected.items()
        ):
            raise ValueError("The wheel does not match the release source tree")
        for filename in (
            "skill_registry.json",
            "universities.csv",
            "site.example.json",
            "legacy_sources.json",
        ):
            [member] = [
                name
                for name in binary.namelist()
                if name.endswith("/share/project-chiron/configs/" + filename)
            ]
            if binary.read(member) != files["configs/" + filename]:
                raise ValueError("Packaged configuration differs from the source tree")
    files["dist/" + wheel.name] = wheel.read_bytes()
    checksums = {
        name: hashlib.sha256(contents).hexdigest() for name, contents in sorted(files.items())
    }
    files["RELEASE-MANIFEST.json"] = (
        json.dumps({"git_commit": commit, "files": checksums}, indent=2, ensure_ascii=False) + "\n"
    ).encode()
    output.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(output, "x", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as bundle:
        for name in sorted(files):
            member = zipfile.ZipInfo("project-chiron/" + name, date_time=(1980, 1, 1, 0, 0, 0))
            member.create_system = 3
            member.external_attr = 0o100644 << 16
            bundle.writestr(
                member, files[name], compress_type=zipfile.ZIP_DEFLATED, compresslevel=9
            )
    return hashlib.sha256(output.read_bytes()).hexdigest()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--wheel", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--revision", default="HEAD")
    options = parser.parse_args()
    print(build(options.output, options.wheel, options.revision))

"""Prepare a hash-locked offline dependency kit on the target OS and Python ABI."""

import argparse
import email
import hashlib
import json
import platform
import re
import subprocess
import sys
import tempfile
import tomllib
import urllib.request
import zipfile
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]


def sha256(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def project_key(name):
    return re.sub(r"[-_.]+", "-", name).lower()


def wheel_info(wheel, *, top_level_only=False):
    # Read metadata only. pip separately checks native tags and the resolved graph.
    if wheel.is_symlink() or not wheel.is_file():
        raise ValueError("Expected a regular wheel file")
    with zipfile.ZipFile(wheel) as archive:
        metadata = [name for name in archive.namelist() if name.endswith(".dist-info/METADATA")]
        if top_level_only:
            # setuptools가 내부에 포함한 라이브러리의 METADATA는 빌드 도구 자신의 메타데이터와 구별한다.
            metadata = [name for name in metadata if name.count("/") == 1]
        if len(metadata) != 1 or archive.getinfo(metadata[0]).file_size > 2_000_000:
            raise ValueError("Missing or oversized wheel metadata")
        msg = email.message_from_bytes(archive.read(metadata[0]))
    name, version = msg["Name"], msg["Version"]
    if not name or not re.fullmatch(r"[a-zA-Z0-9_.-]+", name):
        raise ValueError("Invalid package name")
    if not version or not re.fullmatch(r"[a-zA-Z0-9.+!-]+", version):
        raise ValueError("Invalid package version")
    return project_key(name), version


def published_digest(name, version, filename):
    url = f"https://pypi.org/pypi/{name}/{version}/json"
    with urllib.request.urlopen(url, timeout=15) as response:
        raw = response.read(8_000_001)
    if len(raw) > 8_000_000:
        raise ValueError("PyPI response exceeded the size limit")
    files = json.loads(raw)["urls"]
    for file in files:
        parts = urlsplit(file["url"])
        if (
            file["filename"] == filename
            and not file["yanked"]
            and file["packagetype"] == "bdist_wheel"
            and parts.scheme == "https"
            and parts.hostname == "files.pythonhosted.org"
        ):
            return file["digests"]["sha256"]
    raise ValueError(f"PyPI does not list an available wheel named {filename}")


def build(output, profile="mcp"):
    if output.exists():
        raise ValueError("Use a new output path. Existing wheelhouses are preserved.")
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        stage = Path(tmp) / "wheelhouse"
        stage.mkdir()
        profiles = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"][
            "optional-dependencies"
        ]
        if profile not in {"mcp", "dev"}:
            raise ValueError("Expected an MCP or developer wheelhouse")
        requirements = profiles[profile]
        pip = [sys.executable, "-m", "pip", "--isolated", "--disable-pip-version-check"]
        subprocess.run(
            [
                *pip,
                "download",
                "--dest",
                str(stage),
                "--only-binary=:all:",
                "--index-url",
                "https://pypi.org/simple",
                "--constraint",
                str(ROOT / "configs/distribution-constraints.txt"),
                *requirements,
            ],
            check=True,
        )
        rows, seen = [], set()
        for wheel in sorted(stage.glob("*.whl")):
            name, version = wheel_info(wheel)
            digest = sha256(wheel)
            if name in seen or digest != published_digest(name, version, wheel.name):
                raise ValueError(f"Unexpected package contents for {name}")
            seen.add(name)
            rows.append(f"{name}=={version} --hash=sha256:{digest}")
        lock = stage / "requirements.lock"
        lock.write_bytes(("\n".join(sorted(rows)) + "\n").encode())
        subprocess.run(
            [
                *pip,
                "install",
                "--dry-run",
                "--ignore-installed",
                "--no-index",
                "--require-hashes",
                "--only-binary=:all:",
                "--find-links",
                str(stage),
                "-r",
                str(lock),
            ],
            check=True,
        )
        metadata = {
            "profile": profile,
            "python": platform.python_version(),
            "os": platform.system(),
            "architecture": platform.machine(),
            "wheels": len(rows),
            "lock_sha256": sha256(lock),
        }
        (stage / "target.json").write_text(json.dumps(metadata, indent=2) + "\n", encoding="utf-8")
        stage.rename(output)
        return metadata


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--profile", choices=("mcp", "dev"), default="mcp")
    args = parser.parse_args()
    print(json.dumps(build(args.output, args.profile), indent=2))

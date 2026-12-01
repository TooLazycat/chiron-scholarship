"""Package an exact Git tree and a matching pure-Python wheel with deterministic metadata."""

import argparse
import hashlib
import io
import json
import subprocess
import sys
import tarfile
import tempfile
import tomllib
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def git_files(commit: str, *, public=False, targets=()) -> dict[str, bytes]:
    blob = subprocess.check_output(["git", "archive", "--format=tar", commit], cwd=ROOT)
    with tarfile.open(fileobj=io.BytesIO(blob)) as archive:
        files = {part.name: archive.extractfile(part).read() for part in archive if part.isfile()}
    if public:
        if __package__:
            from .public_distribution import public_files
        else:
            from public_distribution import public_files
        return public_files(files, commit, targets)
    return files


def build(
    output: Path,
    wheel: Path,
    revision: str,
    wheelhouses: dict[str, Path] | None = None,
    *,
    public=False,
) -> str:
    commit = subprocess.check_output(
        ["git", "rev-parse", "--verify", revision + "^{commit}"], cwd=ROOT, text=True
    ).strip()
    files = git_files(commit, public=public, targets=wheelhouses or ())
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
        config = tomllib.loads(files["pyproject.toml"].decode())
        version = config["project"]["version"]
        if wheel.name != f"project_chiron-{version}-py3-none-any.whl":
            raise ValueError("The wheel does not have the release version and tags")
        data_files = config["tool"]["setuptools"]["data-files"]
        payload = {
            f"{target}/{Path(source).name}": files[source]
            for target, sources in data_files.items()
            for source in sources
        }
        shipped = {
            name.split(".data/data/", 1)[1]: binary.read(name)
            for name in binary.namelist()
            if ".data/data/" in name
        }
        if payload != shipped:
            raise ValueError("Packaged configuration or public sample differs from the source tree")
    files["dist/" + wheel.name] = wheel.read_bytes()
    if "scripts/build_plugins.py" in files:
        with tempfile.TemporaryDirectory() as folder:
            stage = Path(folder)
            for name, data in files.items():
                if (
                    name == "pyproject.toml"
                    or name == "scripts/build_plugins.py"
                    or name.startswith(("plugins/", ".agents/plugins/", ".claude-plugin/"))
                ):
                    path = stage / name
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_bytes(data)
            packages = stage / "outputs"
            subprocess.run(
                [
                    sys.executable,
                    "-I",
                    str(stage / "scripts/build_plugins.py"),
                    "--root",
                    str(stage),
                    "--output",
                    str(packages),
                ],
                check=True,
                stdout=subprocess.DEVNULL,
            )
            for item in packages.iterdir():
                files["dist/plugins/" + item.name] = item.read_bytes()
    for label, wheelhouse in (wheelhouses or {}).items():
        # Only ship the exact, reviewed public wheel inventory at this Git revision.
        if label not in {"macos-arm64-cp312", "macos-arm64-cp314", "macos-arm64-cp315"}:
            raise ValueError(f"Unreviewed offline target: {label}")
        reviewed = json.loads(files[f"configs/wheelhouses/{label}.json"])
        for row in reviewed["wheels"]:
            name = row["filename"]
            if Path(name).name != name or not name.endswith(".whl"):
                raise ValueError("Invalid offline wheel filename")
            item = wheelhouse / name
            if item.is_symlink() or not item.is_file():
                raise ValueError(f"Missing regular offline wheel: {name}")
            data = item.read_bytes()
            if hashlib.sha256(data).hexdigest() != row["sha256"]:
                raise ValueError(f"Offline wheel differs from review: {name}")
            files[f"wheelhouses/{label}/{name}"] = data
        lock = files[f"configs/wheelhouses/{label}.lock"]
        if (
            hashlib.sha256(lock).hexdigest() != reviewed["lock_sha256"]
            or (wheelhouse / "requirements.lock").read_bytes() != lock
        ):
            raise ValueError("Offline lock differs from review")
        files[f"wheelhouses/{label}/requirements.lock"] = lock
    checksums = {
        name: hashlib.sha256(contents).hexdigest() for name, contents in sorted(files.items())
    }
    files["RELEASE-MANIFEST.json"] = (
        json.dumps(
            {"git_commit": commit, "files": checksums}
            | ({"distribution": "public-synthetic"} if public else {}),
            indent=2,
            ensure_ascii=False,
        )
        + "\n"
    ).encode()
    output.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(output, "x", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as bundle:
        for name in sorted(files):
            member = zipfile.ZipInfo("project-chiron/" + name, date_time=(1980, 1, 1, 0, 0, 0))
            member.create_system = 3
            member.external_attr = (0o100755 if name == "install.sh" else 0o100644) << 16
            bundle.writestr(
                member, files[name], compress_type=zipfile.ZIP_DEFLATED, compresslevel=9
            )
    return hashlib.sha256(output.read_bytes()).hexdigest()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--wheel", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--revision", default="HEAD")
    parser.add_argument(
        "--wheelhouse",
        action="append",
        default=[],
        metavar="TARGET=DIR",
        help="Include the reviewed wheelhouse for this target; may be repeated",
    )
    options = parser.parse_args()
    targets = {}
    for selection in options.wheelhouse:
        label, separator, path = selection.partition("=")
        if not separator or not path or label in targets:
            parser.error("Supply each --wheelhouse as a unique TARGET=DIR")
        targets[label] = Path(path)
    print(build(options.output, options.wheel, options.revision, targets))

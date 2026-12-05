"""Validate a local CHIRON checkout, release or wheel, then prepare its installable wheel."""

import base64
import configparser
import csv
import hashlib
import importlib
import io
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import sysconfig
import tomllib
import unicodedata
import zipfile
from email.parser import BytesParser
from pathlib import Path, PurePosixPath

MAX_WHEEL = 64 * 1024 * 1024
MAX_ARCHIVE = 256 * 1024 * 1024
HEX = re.compile(r"[a-fA-F0-9]{64}\Z")
PIN = re.compile(r"([A-Za-z0-9_.-]+)==([a-zA-Z0-9_.+!-]+)((?:\s+--hash=sha256:[a-fA-F0-9]{64})+)\Z")


def file_hash(path):
    with Path(path).open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


WINDOWS_DEVICE = re.compile(
    r"(?i)(?:con|prn|aux|nul|conin\$|conout\$|(?:com|lpt)[1-9¹²³])(?:\..*)?\Z"
)


def path_key(name):
    return unicodedata.normalize("NFC", name).casefold()


def safe_name(name):
    if not isinstance(name, str) or not name:
        raise ValueError("Invalid release member path")
    rel = PurePosixPath(name)
    if (
        not rel.parts
        or "\\" in name
        or ":" in name
        or rel.is_absolute()
        or ".." in rel.parts
        or rel.as_posix() != name
        or any(ch in '<>"|?*' or ord(ch) < 32 for ch in name)
        or any(part.endswith((" ", ".")) or WINDOWS_DEVICE.fullmatch(part) for part in rel.parts)
    ):
        raise ValueError("Unsafe release member path")
    return name


def verify_hash(path, expected):
    actual = file_hash(path)
    if expected and (not HEX.fullmatch(expected) or actual != expected.lower()):
        raise ValueError(f"SHA-256 mismatch for {path.name}")
    return actual


def inspect_zip(archive, cap):
    infos = archive.infolist()
    # Windows zipfile normalizes separators before exposing filename.
    names = [m.orig_filename for m in infos]
    files = {}
    if len(infos) > 12000 or len(names) != len({path_key(n.rstrip("/")) for n in names}):
        raise ValueError("Duplicate or excessive archive entries")
    if sum(item.file_size for item in infos) > cap:
        raise ValueError("Archive expanded size exceeds allowance")
    # The same directory spelling must apply to every member on case-insensitive hosts.
    spellings = {}
    for original in names:
        if original.endswith("//"):
            raise ValueError("Invalid archive directory spelling")
        cleaned = safe_name(original.rstrip("/"))
        member = PurePosixPath(cleaned)
        for node in (member, *member.parents):
            if node == PurePosixPath("."):
                continue
            name = node.as_posix()
            if spellings.setdefault(path_key(name), name) != name:
                raise ValueError("Filesystem aliases in archive paths")
    regular = {m.filename for m in infos if not m.is_dir()}
    if any(
        any(p.as_posix() in regular for p in PurePosixPath(n.rstrip("/")).parents) for n in names
    ):
        raise ValueError("An archive member cannot also be a parent directory")
    for item in infos:
        kind = stat.S_IFMT(item.external_attr >> 16)
        if item.is_dir():
            if kind not in (0, stat.S_IFDIR) or item.flag_bits & 1:
                raise ValueError("Expected ordinary, unencrypted directory members")
            safe_name(item.filename.rstrip("/"))
            continue
        if kind not in (0, stat.S_IFREG) or item.flag_bits & 1:
            raise ValueError("Expected ordinary, unencrypted archive members")
        files[safe_name(item.filename)] = item
    return files


def wheel_info(path, expected_sha=None):
    path = Path(path)
    if path.stat().st_size > MAX_WHEEL or not re.fullmatch(
        r"project_chiron-[A-Za-z0-9_.+!]+-py3-none-any\.whl", path.name
    ):
        raise ValueError("A project_chiron pure Python wheel is required")
    checksum = verify_hash(path, expected_sha)
    with zipfile.ZipFile(path) as wheel:
        members = inspect_zip(wheel, MAX_WHEEL)
        records = [name for name in members if name.endswith(".dist-info/RECORD")]
        if len(records) != 1:
            raise ValueError("Expected one wheel RECORD")
        record = records[0]
        prefix = record.removesuffix("/RECORD")
        metadata = BytesParser().parsebytes(wheel.read(prefix + "/METADATA"))
        version = metadata.get("Version", "")
        if (
            metadata.get("Name", "").lower().replace("_", "-") != "project-chiron"
            or path.name != f"project_chiron-{version}-py3-none-any.whl"
            or prefix != f"project_chiron-{version}.dist-info"
        ):
            raise ValueError("Wheel filename, version and distribution metadata disagree")
        seen = set()
        for row in csv.reader(io.StringIO(wheel.read(record).decode("utf-8"))):
            if len(row) != 3 or row[0] not in members or row[0] in seen:
                raise ValueError("Invalid wheel RECORD inventory")
            name, sha, size = row
            seen.add(name)
            if name == record and not sha and not size:
                continue
            data = wheel.read(name)
            expected = "sha256=" + base64.urlsafe_b64encode(
                hashlib.sha256(data).digest()
            ).decode().rstrip("=")
            if sha != expected or size != str(len(data)):
                raise ValueError("A packaged file did not match the wheel RECORD")
        if seen != set(members) or "chiron/__main__.py" not in seen:
            raise ValueError("Missing CHIRON entry point or unrecorded wheel members")
    return {"version": version, "sha256": checksum, "wheel": path.name}


def manifest_files(data):
    entries = data.get("files") if isinstance(data, dict) else None
    if (
        not isinstance(entries, dict)
        or not 1 <= len(entries) <= 12000
        or "RELEASE-MANIFEST.json" in entries
    ):
        raise ValueError("Invalid release manifest")
    if not re.fullmatch(r"[0-9a-f]{40}(?:[0-9a-f]{24})?", str(data.get("git_commit", ""))):
        raise ValueError("Invalid release revision")
    if len({path_key(name) for name in entries}) != len(entries):
        raise ValueError("Aliased manifest member")
    for name, hash_value in entries.items():
        safe_name(name)
        if not isinstance(hash_value, str) or not HEX.fullmatch(hash_value):
            raise ValueError("Invalid release digest")
    wheels = [name for name in entries if re.fullmatch(r"dist/project_chiron-[^/]+\.whl", name)]
    if len(wheels) != 1:
        raise ValueError("The manifest must contain one CHIRON wheel")
    return entries, wheels[0]


def checked_lock(wheelhouse, lock_sha):
    if wheelhouse is None or not lock_sha:
        raise ValueError("An offline dependency install requires --wheelhouse and --lock-sha256")
    root = Path(wheelhouse).resolve(strict=True)
    lock = root / "requirements.lock"
    if not root.is_dir() or lock.is_symlink() or lock.stat().st_size > 2_000_000:
        raise ValueError("Invalid offline requirements.lock")
    verify_hash(lock, lock_sha)
    content = lock.read_text(encoding="utf-8").replace("\\\r\n", " ").replace("\\\n", " ")
    manifest = {}
    for raw in content.splitlines():
        line = raw.partition("#")[0].strip()
        if not line:
            continue
        match = PIN.fullmatch(line)
        if not match:
            raise ValueError("Offline lock accepts only exact package pins and SHA-256 hashes")
        name = re.sub(r"[-_.]+", "-", match[1]).lower()
        if name in manifest:
            raise ValueError("Duplicate package in offline lock")
        manifest[name] = (match[2], {h.split(":", 1)[1].lower() for h in match[3].split()})
    if not manifest:
        raise ValueError("Empty dependency lock")
    return lock, manifest


def paths_under(root, name):
    path = root.joinpath(*PurePosixPath(name).parts)
    if path.is_symlink() or not path.resolve(strict=True).is_relative_to(root):
        raise ValueError("Manifest member leaves the release directory")
    return path


def checkout_data(root, project):
    expected = {}
    for dest, specs in project.get("tool", {}).get("setuptools", {}).get("data-files", {}).items():
        safe_name(dest)
        for pattern in specs:
            safe_name(pattern.replace("*", "x").replace("?", "x"))
            matches = [p for p in root.glob(pattern) if p.is_file()]
            if not matches:
                raise ValueError("Missing checkout package data: " + pattern)
            for path in matches:
                if path.is_symlink() or not path.resolve().is_relative_to(root):
                    raise ValueError("Checkout package data leaves the source tree")
                name = dest + "/" + path.name
                if name in expected and expected[name] != path:
                    raise ValueError("Multiple checkout data files map to the same wheel member")
                expected[name] = path
    return expected


def packaging_class(module, classname):
    """Use the interpreter's packaging parser without installing into its environment."""
    for prefix in ("packaging.", "pip._vendor.packaging."):
        try:
            return getattr(importlib.import_module(prefix + module), classname)
        except ModuleNotFoundError:
            continue
    # A clean --without-pip venv still has stdlib ensurepip's trusted local wheel.
    import ensurepip

    roots = [Path(ensurepip.__file__).parent / "_bundled"]
    system_wheels = sysconfig.get_config_var("WHEEL_PKG_DIR")
    if system_wheels:
        roots.append(Path(system_wheels))
    for root in roots:
        for wheel in sorted(root.glob("pip-*.whl"), reverse=True):
            sys.path.insert(0, str(wheel))
            try:
                return getattr(
                    importlib.import_module("pip._vendor.packaging." + module), classname
                )
            finally:
                sys.path.remove(str(wheel))
    raise ValueError("This Python is missing pip and its bundled packaging parser")


def checkout_matches(root, wheel):
    Requirement = packaging_class("requirements", "Requirement")
    project = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))
    table = project["project"]
    with zipfile.ZipFile(wheel) as z:
        names = {n for n in z.namelist() if n.startswith("chiron/") and not n.endswith("/")}
        src = root / "src"
        expected = {
            p.relative_to(src).as_posix(): p
            for p in (src / "chiron").rglob("*")
            if p.is_file()
            and "__pycache__" not in p.parts
            and not p.name.endswith((".pyc", ".pyo"))
        }
        if names != set(expected) or any(z.read(n) != p.read_bytes() for n, p in expected.items()):
            return False
        pkg = "project_chiron-" + table["version"]
        data_prefix = pkg + ".data/data/"
        data = checkout_data(root, project)
        if {
            n.removeprefix(data_prefix)
            for n in z.namelist()
            if n.startswith(data_prefix) and not n.endswith("/")
        } != set(data):
            return False
        if any(z.read(data_prefix + n) != p.read_bytes() for n, p in data.items()):
            return False
        meta = BytesParser().parsebytes(z.read(pkg + ".dist-info/METADATA"))
        if (
            meta["Name"] != table["name"]
            or meta["Version"] != table["version"]
            or meta["Summary"] != table.get("description")
            or meta["Requires-Python"] != table.get("requires-python")
        ):
            return False
        if (
            isinstance(table.get("readme"), str)
            and meta.get_payload(decode=True).decode("utf-8").rstrip()
            != (root / table["readme"]).read_text(encoding="utf-8").rstrip()
        ):
            return False
        extras = table.get("optional-dependencies", {})
        if set(meta.get_all("Provides-Extra", [])) != set(extras):
            return False
        desired = {Requirement(value) for value in table.get("dependencies", [])}
        for group, requirements in extras.items():
            for value in requirements:
                req = Requirement(value)
                clause = (str(req.marker) + " and ") if req.marker else ""
                req.marker = None
                desired.add(Requirement(str(req) + "; " + clause + 'extra == "' + group + '"'))
        if desired != {Requirement(value) for value in meta.get_all("Requires-Dist", [])}:
            return False
        config = configparser.ConfigParser(interpolation=None)
        config.optionxform = str
        entry = pkg + ".dist-info/entry_points.txt"
        if entry in z.namelist():
            config.read_string(z.read(entry).decode("utf-8"))
        scripts = dict(config["console_scripts"]) if "console_scripts" in config else {}
        if scripts != table.get("scripts", {}):
            return False
    return True


def build_inputs(root, output, project):
    stage = output / "checkout"
    stage.mkdir()
    shutil.copy2(root / "pyproject.toml", stage / "pyproject.toml")
    shutil.copytree(
        root / "src" / "chiron",
        stage / "src" / "chiron",
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
    )
    extra = list(checkout_data(root, project).values())
    readme = project["project"].get("readme")
    if isinstance(readme, str):
        extra.append(paths_under(root, safe_name(readme)))
    for filename in ("LICENSE", "LICENSE.md", "LICENSE.txt", "NOTICE"):
        if (root / filename).is_file():
            extra.append(root / filename)
    for path in extra:
        dest = stage / path.relative_to(root)
        dest.parent.mkdir(exist_ok=True, parents=True)
        shutil.copy2(path, dest)
    return stage


def local_environment(*, client=False):
    allowed = {
        "PATH",
        "HOME",
        "USERPROFILE",
        "TMPDIR",
        "TEMP",
        "TMP",
        "SystemRoot",
        "ComSpec",
        "SYSTEMDRIVE",
        "PATHEXT",
        "WINDIR",
        "APPDATA",
        "LOCALAPPDATA",
        "LANG",
        "TZ",
        "PROGRAMFILES",
        "PROGRAMFILES(X86)",
        "COMMONPROGRAMFILES",
        "NUMBER_OF_PROCESSORS",
        "SSL_CERT_FILE",
        "SSL_CERT_DIR",
        "REQUESTS_CA_BUNDLE",
        "CURL_CA_BUNDLE",
        "HTTP_PROXY",
        "HTTPS_PROXY",
        "ALL_PROXY",
        "NO_PROXY",
    }
    if client:
        allowed.update(
            {
                "CODEX_HOME",
                "CLAUDE_CONFIG_DIR",
                "GEMINI_CLI_HOME",
                "XDG_CONFIG_HOME",
                "XDG_DATA_HOME",
            }
        )
    names = {k.upper() for k in allowed}
    return {
        k: v for k, v in os.environ.items() if k.upper() in names or k.upper().startswith("LC_")
    }


def pip_command(python, *arguments, cwd=None, timeout=480):
    env = local_environment()
    env.update(
        PIP_CONFIG_FILE=os.devnull,
        PYTHONNOUSERSITE="1",
        PYTHONDONTWRITEBYTECODE="1",
        SOURCE_DATE_EPOCH="315532800",
        PYTHONHASHSEED="0",
        TZ="UTC",
    )
    cmd = [
        str(python),
        "-I",
        "-m",
        "pip",
        "--disable-pip-version-check",
        "--no-input",
        *map(str, arguments),
    ]
    result = subprocess.run(
        cmd,
        cwd=cwd,
        text=True,
        encoding="utf-8",
        errors="replace",
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        env=env,
        timeout=timeout,
    )
    if result.returncode:
        # pip output may include credentials or authenticated package index URLs.
        lines = result.stdout.casefold()
        if "no matching distribution" in lines or "could not find a version" in lines:
            reason = "A required wheel is unavailable for this interpreter or lock"
        elif "do not match the hashes" in lines:
            reason = "A wheel did not match its trusted hash"
        elif "conflicting dependencies" in lines or "resolutionimpossible" in lines:
            reason = "Pinned dependencies are incompatible"
        else:
            reason = (
                "Check interpreter compatibility, package availability and the selected profile"
            )
        raise ValueError(f"pip {arguments[0]} failed ({result.returncode}): {reason}")


def select_wheel(
    source, output, *, expected_sha=None, offline=False, wheelhouse=None, lock_sha=None
):
    source = Path(source).resolve(strict=True)
    output.mkdir(parents=True, exist_ok=True)
    kind, commit, manifest_hash, selected_hash = "wheel", None, None, None
    if source.is_file() and source.suffix == ".whl":
        selected_hash = wheel_info(source, expected_sha)["sha256"]
        dest = output / source.name
        dest.write_bytes(source.read_bytes())
    elif source.is_file() and source.suffix == ".zip":
        kind = "release_zip"
        verify_hash(source, expected_sha)
        if source.stat().st_size > MAX_ARCHIVE:
            raise ValueError("Release archive too large")
        base = "project-chiron/"
        with zipfile.ZipFile(source) as z:
            members = inspect_zip(z, MAX_ARCHIVE)
            raw = z.read(base + "RELEASE-MANIFEST.json")
            manifest_hash = hashlib.sha256(raw).hexdigest()
            data = json.loads(raw)
            entries, name = manifest_files(data)
            commit = data["git_commit"]
            selected_hash = entries[name]
            if set(members) != {base + x for x in (*entries, "RELEASE-MANIFEST.json")}:
                raise ValueError("ZIP file set differs from release manifest")
            for member, sha in entries.items():
                with z.open(base + member) as f:
                    if hashlib.file_digest(f, "sha256").hexdigest() != sha:
                        raise ValueError("Release member digest mismatch")
            dest = output / Path(name).name
            dest.write_bytes(z.read(base + name))
    elif source.is_dir() and (source / "RELEASE-MANIFEST.json").is_file():
        kind = "release_directory"
        m = paths_under(source, "RELEASE-MANIFEST.json")
        manifest_hash = verify_hash(m, expected_sha)
        data = json.loads(m.read_text(encoding="utf-8"))
        entries, name = manifest_files(data)
        commit = data["git_commit"]
        selected_hash = entries[name]
        for member, sha in entries.items():
            verify_hash(paths_under(source, member), sha)
        dest = output / Path(name).name
        dest.write_bytes(paths_under(source, name).read_bytes())
    elif source.is_dir() and (source / "pyproject.toml").is_file():
        kind = "checkout"
        project = tomllib.loads((source / "pyproject.toml").read_text(encoding="utf-8"))
        info = project["project"]
        if (
            info["name"] != "project-chiron"
            or not (source / "src/chiron").is_dir()
            or project.get("build-system", {}).get("build-backend") != "setuptools.build_meta"
            or project["build-system"].get("backend-path")
        ):
            raise ValueError("The directory is not a CHIRON checkout")
        name = f"project_chiron-{info['version']}-py3-none-any.whl"
        dest = output / name
        prebuilt = source / "dist" / name
        if prebuilt.is_file() and checkout_matches(source, prebuilt):
            dest.write_bytes(prebuilt.read_bytes())
        else:
            flags = ["--only-binary=:all:", "--no-deps", "--wheel-dir", str(output)]
            if offline:
                _, pins = checked_lock(wheelhouse, lock_sha)
                for required in project["build-system"]["requires"]:
                    pkg, _, version = required.partition("==")
                    if pkg.lower() not in pins or pins[pkg.lower()][0] != version:
                        raise ValueError(
                            "Offline checkout build requires a lock pin for " + required
                        )
                    matching = [
                        p
                        for p in Path(wheelhouse).glob("*.whl")
                        if p.name.startswith(pkg.replace("-", "_") + "-" + version + "-")
                    ]
                    if not matching or any(
                        file_hash(p) not in pins[pkg.lower()][1] for p in matching
                    ):
                        raise ValueError("Offline build backend wheel is missing or untrusted")
                # Limit the build's available wheels to preverified lock contents.
                trusted = output / "build-deps"
                trusted.mkdir()
                for p in Path(wheelhouse).glob("*.whl"):
                    namekey = re.sub(r"[-_.]+", "-", p.name.split("-")[0]).lower()
                    if namekey in pins and file_hash(p) in pins[namekey][1]:
                        (trusted / p.name).write_bytes(p.read_bytes())
                flags += ["--no-index", "--find-links", str(trusted)]
            staged_source = build_inputs(source, output, project)
            pip_command(sys.executable, "wheel", *flags, str(staged_source), cwd=output)
        if not checkout_matches(source, dest):
            raise ValueError("Built wheel differs from the checkout source/data files")
        if expected_sha:
            verify_hash(dest, expected_sha)
    else:
        raise ValueError("Select a CHIRON repository, release ZIP, extracted release, or wheel")
    info = wheel_info(dest, selected_hash)
    info.update(source_kind=kind, source_commit=commit, source_manifest_sha256=manifest_hash)
    return dest, info


def embedded_kit(source, info, destination, *, target):
    """Copy only the named native kit recorded in the already verified release."""
    manifest_hash = info.get("source_manifest_sha256")
    if not manifest_hash or not target:
        return None
    prefix = "wheelhouses/" + safe_name(target) + "/"
    root = Path(source).resolve(strict=True)
    if info["source_kind"] == "release_zip":
        with zipfile.ZipFile(root) as archive:

            def read(name):
                return archive.read("project-chiron/" + name)

            return _kit_members(read, prefix, manifest_hash, destination)
    if info["source_kind"] == "release_directory":

        def read(name):
            return paths_under(root, name).read_bytes()

        return _kit_members(read, prefix, manifest_hash, destination)
    return None


def _kit_members(read, prefix, manifest_hash, destination):
    raw = read("RELEASE-MANIFEST.json")
    if hashlib.sha256(raw).hexdigest() != manifest_hash:
        raise ValueError("Verified release changed while selecting the dependency kit")
    entries, _ = manifest_files(json.loads(raw))
    lock_sha = entries.get(prefix + "requirements.lock")
    if not lock_sha:
        return None
    destination.mkdir(mode=0o700)
    for name, sha in entries.items():
        if name.startswith(prefix):
            filename = safe_name(name.removeprefix(prefix))
            if "/" in filename or not (
                filename.endswith(".whl") or filename in {"requirements.lock", "target.json"}
            ):
                raise ValueError("Unexpected embedded dependency kit member")
            contents = read(name)
            if hashlib.sha256(contents).hexdigest() != sha:
                raise ValueError("Embedded dependency kit digest mismatch")
            (destination / filename).write_bytes(contents)
    _, pins = checked_lock(destination, lock_sha)
    for name, (version, hashes) in pins.items():
        wheels = [
            f
            for f in destination.glob("*.whl")
            if re.sub(r"[-_.]+", "-", f.name.split("-")[0]).lower() == name
            and f.name.split("-")[1] == version
        ]
        if not wheels or any(file_hash(f) not in hashes for f in wheels):
            raise ValueError("An embedded wheel for " + name + " does not match its offline lock")
    return lock_sha, pins

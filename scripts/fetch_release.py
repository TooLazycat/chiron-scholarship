"""Download the release named by a trusted checkout and verify its Git and archive identity."""

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

if __package__:
    from .install_source import HEX, MAX_ARCHIVE
    from .verify_release import verify
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from install_source import HEX, MAX_ARCHIVE
    from verify_release import verify

REPOSITORY = "jhchoi0309/Project-CHIRON"
ROOT = Path(__file__).resolve().parents[1]


class PublicRedirect(urllib.request.HTTPRedirectHandler):
    """Release assets may redirect from github.com to GitHub's asset storage."""

    def redirect_request(self, request, fp, code, message, headers, url):
        target = urllib.parse.urlsplit(url)
        if (
            target.scheme != "https"
            or target.hostname
            not in {
                "github.com",
                "api.github.com",
                "release-assets.githubusercontent.com",
                "objects.githubusercontent.com",
            }
            or target.port not in (None, 443)
            or target.username
            or target.password
        ):
            raise ValueError("Unexpected release redirect")
        return super().redirect_request(request, fp, code, message, headers, url)


def public_response(url):
    request = urllib.request.Request(
        url, headers={"User-Agent": "project-chiron-release-installer"}
    )
    return urllib.request.build_opener(PublicRedirect()).open(request, timeout=45)


def github(endpoint):
    if shutil.which("gh"):
        command = ["gh", "api", "--hostname", "github.com", "--method", "GET", endpoint]
        result = subprocess.run(
            command,
            capture_output=True,
            timeout=45,
            env=os.environ | {"GH_PROMPT_DISABLED": "1"},
        )
        if result.returncode == 0:
            return json.loads(result.stdout)
    try:
        with public_response(f"https://api.github.com/{endpoint}") as response:
            data = response.read(2_000_001)
        if len(data) > 2_000_000:
            raise ValueError("Release metadata exceeds the size limit")
        return json.loads(data)
    except urllib.error.URLError:
        raise ValueError(
            "Release metadata unavailable. Check the published tag, network and repository access."
        ) from None


def download(tag, filename, destination, size):
    if shutil.which("gh"):
        run = subprocess.run(
            [
                "gh",
                "release",
                "download",
                tag,
                "--repo",
                f"github.com/{REPOSITORY}",
                "--pattern",
                filename,
                "--dir",
                str(destination),
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=180,
            env=os.environ | {"GH_PROMPT_DISABLED": "1"},
        )
        if run.returncode == 0:
            return
        (destination / filename).unlink(missing_ok=True)
    url = f"https://github.com/{REPOSITORY}/releases/download/{tag}/{filename}"
    try:
        with public_response(url) as response, (destination / filename).open("xb") as stream:
            remaining = size
            while remaining:
                block = response.read(min(remaining, 1024 * 1024))
                if not block:
                    raise ValueError("Incomplete release download")
                stream.write(block)
                remaining -= len(block)
            if response.read(1):
                raise ValueError("Release download exceeds the declared size")
    except urllib.error.URLError:
        raise ValueError("GitHub release download failed. Check network and access.") from None


def select(release, tag, filename, expected_sha):
    if release.get("draft") is not False or release.get("tag_name") != tag:
        raise ValueError("The requested version has no published release")
    assets = [x for x in release.get("assets", []) if x.get("name") == filename]
    if len(assets) != 1:
        raise ValueError("Expected exactly one matching release ZIP")
    asset = assets[0]
    if asset.get("state") != "uploaded" or not 0 < asset["size"] <= MAX_ARCHIVE:
        raise ValueError("Release ZIP is incomplete or exceeds the archive limit")
    digest = asset.get("digest")
    if digest is not None and not re.fullmatch(r"sha256:[0-9a-fA-F]{64}", digest):
        raise ValueError("Unexpected GitHub asset digest")
    supplied = expected_sha.lower() if expected_sha and HEX.fullmatch(expected_sha) else None
    if expected_sha and supplied is None:
        raise ValueError("Invalid expected SHA-256")
    published = digest[7:].lower() if digest else None
    if supplied and published and supplied != published:
        raise ValueError("GitHub and the supplied digest disagree")
    if not (supplied or published):
        raise ValueError(
            "No GitHub SHA-256 is available. Supply an independently trusted --sha256."
        )
    return supplied or published, asset["size"]


def fetch(directory, expected_sha=None, *, tag=None):
    if tag is None:
        project = tomllib.loads((ROOT / "pyproject.toml").read_text("utf-8"))
        version = project["project"]["version"]
        tag = project.get("tool", {}).get("chiron", {}).get("published-tag", f"v{version}")
    if not re.fullmatch(r"v[0-9]+\.[0-9]+\.[0-9]+(?:rc[0-9]+)?", tag):
        raise ValueError("Expected an exact CHIRON release tag such as v0.3.1")
    filename = f"project-chiron-{tag}.zip"
    endpoint = f"repos/{REPOSITORY}"
    release = github(f"{endpoint}/releases/tags/{tag}")
    digest, size = select(release, tag, filename, expected_sha)
    if type(release.get("prerelease")) is not bool:
        raise ValueError("GitHub release maturity is unavailable")
    commit = github(f"{endpoint}/commits/{tag}").get("sha")
    if not isinstance(commit, str) or not re.fullmatch(r"[a-f0-9]{40}", commit):
        raise ValueError("Could not resolve the release tag to a commit")
    directory.mkdir(parents=True, exist_ok=True)
    target = directory / filename

    def check(path):
        if path.is_symlink() or not path.is_file() or path.stat().st_size != size:
            raise ValueError("ZIP size or file type does not match the published asset")
        result = verify(path, expected_sha256=digest)
        if result.get("distribution") != "public-synthetic":
            raise ValueError("Expected the public installation ZIP")
        if result["git_commit"] != commit:
            raise ValueError("The archive manifest differs from the tagged source commit")
        return result

    if target.exists() or target.is_symlink():
        result = check(target)
    else:
        with tempfile.TemporaryDirectory(dir=directory, prefix=".chiron-download-") as tmp:
            download(tag, filename, Path(tmp), size)
            path = Path(tmp) / filename
            result = check(path)
            try:
                os.link(path, target)
            except FileExistsError:
                result = check(target)
    return dict(
        result, tag=tag, prerelease=release["prerelease"], archive=str(target), status="verified"
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument(
        "--tag",
        help="Exact published version. Defaults to this checkout's published install target.",
    )
    parser.add_argument("--sha256", help="Independently trusted digest for the complete ZIP")
    args = parser.parse_args()
    try:
        result = fetch(args.output_dir, args.sha256, tag=args.tag)
    except FileNotFoundError:
        parser.exit(
            1, "Release unavailable. Check that GitHub CLI is installed and the file exists.\n"
        )
    except (OSError, ValueError, KeyError, TypeError, subprocess.TimeoutExpired) as exc:
        parser.exit(1, f"Release unavailable: {exc}\n")
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

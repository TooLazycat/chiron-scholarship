"""Project the reviewed install surface and one authored fixture from a Git file inventory."""

import json
import re
import tomllib

if __package__:
    from .build_plugins import source_members
else:
    from build_plugins import source_members

INSTALL_FILES = {
    "src/chiron/skill_samples/portable-korean-notice.pdf",
    "src/chiron/skill_samples/portable-image-only.pdf",
    "pyproject.toml",
    "run_chiron.py",
    "install.sh",
    "install.ps1",
    "scripts/install.py",
    "scripts/install_data.py",
    "scripts/install_source.py",
    "scripts/install_skill.py",
    "scripts/fetch_release.py",
    "scripts/verify_release.py",
    "scripts/build_plugins.py",
    "configs/site.example.json",
    "configs/distribution-constraints.txt",
    "configs/skill_registry.json",
    "configs/release-sbom.cdx.json",
    "requirements-mcp-macos.txt",
}
PUBLIC_CONFIG = (
    "configs/site.example.json",
    "configs/public-sample.json",
    "configs/skill_registry.json",
)


def public_files(files: dict[str, bytes], commit: str, targets=()) -> dict[str, bytes]:
    """Use the same module sources and project metadata. Select distributable data explicitly."""
    allowed = set(INSTALL_FILES)
    for members in source_members().values():
        allowed.update(members.values())
    for label in targets:
        if label not in {"macos-arm64-cp312", "macos-arm64-cp314", "macos-arm64-cp315"}:
            raise ValueError("Unknown public offline wheelhouse")
        allowed.update(f"configs/wheelhouses/{label}.{suffix}" for suffix in ("lock", "json"))
    allowed.update(
        name
        for name in files
        if name.startswith("src/chiron/")
        and (name.endswith(".py") or re.fullmatch(r"src/chiron/migrations/[\w.-]+\.sql", name))
    )
    result = {name: files[name] for name in sorted(allowed)}
    result["configs/public-sample.json"] = files["distribution/public-sample.json"]
    before = result["pyproject.toml"].decode("utf-8")
    readme = files["distribution/PUBLIC-README.md"].replace(
        b"CHIRON_SOURCE_REVISION", commit.encode("ascii")
    )
    # Earlier distributions have a self-contained, versioned README without bundled release notes.
    if b"CHIRON_RELEASE_VERSION" in readme:
        metadata = tomllib.loads(before)
        version = metadata["project"]["version"]
        published = metadata.get("tool", {}).get("chiron", {}).get("published-tag", f"v{version}")
        release_notes = f"docs/RELEASE-{version}.md"
        result[release_notes] = files[release_notes]
        readme = readme.replace(b"CHIRON_RELEASE_VERSION", version.encode("ascii"))
        if published != f"v{version}" or ".dev" in version:
            channel = "개발판" if ".dev" in version else "출시 후보"
            publication = (
                "이 파일은 개발 검증용입니다. 공개 설치본은 "
                "[GitHub Releases](https://github.com/jhchoi0309/Project-CHIRON/releases)에서 "
                "확인하세요."
            )
        else:
            channel = "Public Alpha"
            publication = f"[GitHub Release](https://github.com/jhchoi0309/Project-CHIRON/releases/tag/v{version})"
        readme = readme.replace(b"CHIRON_PACKAGE_CHANNEL", channel.encode("utf-8"))
        readme = readme.replace(b"CHIRON_PACKAGE_PUBLICATION", publication.encode("utf-8"))
    result["README.md"] = readme
    heading = "[tool.setuptools.data-files]"
    assignment = '"share/project-chiron/configs" = ' + json.dumps(PUBLIC_CONFIG)
    after, count = re.subn(
        r"(?ms)^\[tool\.setuptools\.data-files\]\s*\n.*?(?=^\[|\Z)",
        heading + "\n" + assignment + "\n\n",
        before,
    )
    if count != 1:
        raise ValueError("Expected exactly one project data-files table")
    parsed = tomllib.loads(after)
    if parsed["tool"]["setuptools"]["data-files"] != {
        "share/project-chiron/configs": list(PUBLIC_CONFIG)
    }:
        raise ValueError("Unexpected public wheel data inventory")
    result["pyproject.toml"] = after.encode("utf-8")
    return result

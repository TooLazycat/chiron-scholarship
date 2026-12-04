"""Build reproducible local client packages from the same reviewed launcher and source tree."""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import re
import sys
import tempfile
import tomllib
from pathlib import Path
from zipfile import ZIP_STORED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
PLUGIN = "plugins/chiron/"
LAUNCHER = "server/launch.cjs"
OPPORTUNITIES = "skills/chiron-opportunities/SKILL.md"
INSTALL_SKILL = "skills/chiron-install/SKILL.md"
SKILLS = (OPPORTUNITIES, INSTALL_SKILL, "skills/chiron-application/SKILL.md")
OPENAI = (
    "plugin.json",
    "mcp.json",
    ".codex-plugin/plugin.json",
    "codex-mcp.json",
    *SKILLS,
    LAUNCHER,
)
CLAUDE = (".claude-plugin/plugin.json", ".mcp.json", *SKILLS, LAUNCHER)


def plugin_version(version: str) -> str:
    match = re.fullmatch(r"(\d+\.\d+\.\d+)(?:(a|b|rc|\.dev)(\d+))?", version)
    if not match:
        raise ValueError("Expected a release, development, alpha, beta, or RC version")
    base, kind, number = match.groups()
    labels = {"a": "alpha", "b": "beta", "rc": "rc", ".dev": "dev"}
    return base if kind is None else f"{base}-{labels[kind]}.{number}"


def source_members():
    """Map archive names to source paths; only named static files enter a package."""
    portable = {name: PLUGIN + name for name in OPENAI}
    codex = {".agents/plugins/marketplace.json": ".agents/plugins/marketplace.json"}
    codex.update({PLUGIN + name: PLUGIN + name for name in OPENAI})
    claude = {".claude-plugin/marketplace.json": ".claude-plugin/marketplace.json"}
    claude.update({PLUGIN + name: PLUGIN + name for name in CLAUDE})
    return {
        "openai": portable,
        "codex-marketplace": codex,
        "claude-code": claude,
        "claude-desktop": {name: PLUGIN + name for name in ("manifest.json", LAUNCHER)},
        "gemini": {
            name: PLUGIN + name
            for name in ("gemini-extension.json", "GEMINI.md", *SKILLS, LAUNCHER)
        },
        "antigravity": {
            "plugin.json": PLUGIN + ".antigravity-plugin/plugin.json",
            **{name: PLUGIN + name for name in ("mcp_config.json", *SKILLS, LAUNCHER)},
        },
        "installer-skill": {"chiron-install/SKILL.md": PLUGIN + INSTALL_SKILL},
    }


def validate_source(root: Path, version: str) -> None:
    plugin = root / PLUGIN

    def data(relative):
        return json.loads((plugin / relative).read_text(encoding="utf-8"))

    for filename in (
        "plugin.json",
        ".codex-plugin/plugin.json",
        ".claude-plugin/plugin.json",
        "manifest.json",
        ".antigravity-plugin/plugin.json",
        "gemini-extension.json",
    ):
        manifest = data(filename)
        if manifest.get("name") != "chiron" or manifest.get("version") != plugin_version(version):
            raise ValueError(f"Name or version disagrees with pyproject.toml in {filename}")
    for filename, variable in (
        ("mcp.json", "${PLUGIN_ROOT}"),
        ("codex-mcp.json", "${PLUGIN_ROOT}"),
        ("mcp_config.json", "${PLUGIN_ROOT}"),
        (".mcp.json", "${CLAUDE_PLUGIN_ROOT}"),
        ("gemini-extension.json", "${extensionPath}"),
    ):
        servers = data(filename)["mcpServers"]
        if set(servers) != {"chiron"}:
            raise ValueError(f"Unexpected MCP server in {filename}")
        target = servers["chiron"]
        if target["command"] != "node" or target["args"] != [f"{variable}/{LAUNCHER}"]:
            raise ValueError(f"Unexpected MCP launcher in {filename}")
    if data("mcp.json")["mcpServers"]["chiron"]["type"] != "stdio":
        raise ValueError("Portable plugin requires stdio")
    if data(".codex-plugin/plugin.json")["mcpServers"] != "./codex-mcp.json":
        raise ValueError("Invalid Codex manifest reference")
    for manifest in (
        data("plugin.json")["extensions"]["com.openai"],
        data(".codex-plugin/plugin.json"),
    ):
        if manifest.get("onboardingSkill") != "./" + INSTALL_SKILL:
            raise ValueError(
                "The OpenAI onboarding skill must reference the packaged install skill"
            )
    desktop = data("manifest.json")["server"]
    if desktop != {
        "type": "node",
        "entry_point": LAUNCHER,
        "mcp_config": {"command": "node", "args": [f"${{__dirname}}/{LAUNCHER}"]},
    }:
        raise ValueError("Invalid MCPB server entry point")
    for marketplace in (".agents/plugins/marketplace.json", ".claude-plugin/marketplace.json"):
        records = json.loads((root / marketplace).read_text(encoding="utf-8"))["plugins"]
        entry = records[0]["source"]
        rel = entry["path"] if isinstance(entry, dict) else entry
        if len(records) != 1 or records[0]["name"] != "chiron" or rel != "./plugins/chiron":
            raise ValueError(f"Invalid local marketplace source in {marketplace}")


def build_plugins(root: Path, output: Path) -> list[dict]:
    root = root.resolve()
    version = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))["project"][
        "version"
    ]
    validate_source(root, version)
    output.mkdir(parents=True, exist_ok=True)
    built = []
    for target, entries in source_members().items():
        ext = "mcpb" if target == "claude-desktop" else "zip"
        name = f"chiron-{target}-{version}.{ext}"
        payload = io.BytesIO()
        with ZipFile(payload, "w", compression=ZIP_STORED) as archive:
            for relative, source in sorted(entries.items()):
                file = root / source
                if file.is_symlink() or not file.resolve(strict=True).is_relative_to(root):
                    raise ValueError(f"Invalid package input {source}")
                item = ZipInfo(relative, date_time=(1980, 1, 1, 0, 0, 0))
                item.create_system, item.external_attr = 3, 0o100644 << 16
                archive.writestr(item, file.read_bytes())
        body = payload.getvalue()
        with tempfile.NamedTemporaryFile(
            dir=output, prefix=".chiron-plugin-", delete=False
        ) as temp:
            temp.write(body)
        staged = Path(temp.name)
        try:
            staged.replace(output / name)
        finally:
            staged.unlink(missing_ok=True)
        built.append(
            {
                "target": target,
                "file": name,
                "bytes": len(body),
                "sha256": hashlib.sha256(body).hexdigest(),
            }
        )
    return built


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        print(json.dumps(build_plugins(args.root, args.output), indent=2))
    except (OSError, ValueError, KeyError) as error:
        print(f"Plugin build failed: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

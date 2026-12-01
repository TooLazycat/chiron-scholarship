"""Install, inspect, or remove the CHIRON setup and opportunity skills for one local client."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from contextlib import nullcontext
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from chiron.client_config import _atomic, _lock, _read  # noqa: E402

SKILLS = ("chiron-install", "chiron-opportunities")
SOURCE = ROOT / "plugins/chiron/skills"
MARKER = b"\n<!-- org.project-chiron.installer/skill-v1 "
SKILL_PATHS = {
    # User and project paths respectively; some hosts also discover another host's skill directory.
    "codex": (".agents/skills", ".agents/skills"),
    "claude": (".claude/skills", ".claude/skills"),
    "gemini": (".gemini/skills", ".gemini/skills"),
    "antigravity": (".gemini/config/skills", ".agents/skills"),
}


def _tracked(content: bytes, owners: list[str]) -> bytes:
    names = ",".join(sorted(set(owners))).encode("ascii")
    digest = hashlib.sha256(content + b"\0" + names).hexdigest().encode("ascii")
    return content + MARKER + names + b" " + digest + b" -->\n"


def _ownership(installed: bytes):
    content, sep, record = installed.rpartition(MARKER)
    if sep:
        names = record.split(b" ", 1)[0].decode("ascii", errors="replace").split(",")
        if set(names) <= SKILL_PATHS.keys() and installed == _tracked(content, names):
            return content, names
    raise ValueError("The existing skill is unmanaged or edited. Preserve it and review the file.")


def _safe_directory(base: Path, relative: str) -> Path:
    base = base.expanduser().resolve(strict=True)
    if not base.is_dir():
        raise ValueError("The client home or project directory must exist")
    location = base / relative
    for directory in (location, *location.parents):
        if directory == base:
            break
        if directory.is_symlink() or directory.is_junction():
            raise ValueError("A skill path is redirected; use a regular client directory")
    return location


@dataclass
class SkillChange:
    file: Path
    before: bytes | None
    after: bytes | None
    status: str
    current_source: bool


def _plan(action, name, client, base, relative):
    directory = _safe_directory(base, f"{relative}/{name}")
    file = directory / "SKILL.md"
    current = _read(file)
    body, owners = _ownership(current) if current is not None else (None, [])
    wanted = (SOURCE / name / "SKILL.md").read_bytes()
    change = SkillChange(file, current, current, "absent", wanted == body)
    if action == "status":
        if current is not None:
            change.status = "installed" if client in owners else "shared"
    elif action == "install":
        if current is None and directory.exists() and any(directory.iterdir()):
            raise ValueError(f"The {name} directory already contains unmanaged files")
        change.after = _tracked(wanted, owners + [client])
        change.status = "already_installed" if change.after == current else "installed"
    elif client in owners:
        others = [name for name in owners if name != client]
        change.after = _tracked(body, others) if others else None
        change.status = "unregistered" if others else "removed"
    return change


def manage_skill(action, client, *, scope="user", client_home=None, project_dir=None, yes=False):
    """Plan both files before modifying either. A retry converges after interruption."""
    if action not in {"install", "status", "uninstall"} or client not in SKILL_PATHS:
        raise ValueError("Unsupported skill action or client")
    if scope not in {"project", "user"}:
        raise ValueError("Skill scope must be project or user")
    if (
        client == "claude"
        and scope == "user"
        and not client_home
        and os.getenv("CLAUDE_CONFIG_DIR")
    ):
        raise ValueError("Custom Claude config: use the Claude plugin's bundled skills")
    profile = client_home
    if profile is None and client == "gemini" and os.getenv("GEMINI_CLI_HOME"):
        profile = Path(os.environ["GEMINI_CLI_HOME"]).expanduser()
        if not profile.is_absolute():
            raise ValueError("GEMINI_CLI_HOME must be an absolute path")
    base = Path(profile or Path.home()) if scope == "user" else Path(project_dir or Path.cwd())
    relative = SKILL_PATHS[client][scope == "project"]
    directory = _safe_directory(base, relative)
    write = action != "status" and yes
    if write and os.getenv("CHIRON_FREEZE") == "1":
        raise ValueError("CHIRON_FREEZE disables skill changes")
    needs_lock = write and (action == "install" or directory.exists())
    with _lock(directory, ".chiron-install") if needs_lock else nullcontext():
        plans = [_plan(action, skill, client, base, relative) for skill in SKILLS]
        edits = [change for change in plans if change.before != change.after]
        if write:
            applied = []
            try:
                for change in edits:
                    _atomic(change.file, change.after, change.before)
                    applied.append(change)
            except BaseException:
                for change in reversed(applied):
                    _atomic(change.file, change.before, change.after)
                raise
            # Leave any added files and the parent skill directories intact.
            for change in edits:
                folder = change.file.parent
                if change.after is None and not any(folder.iterdir()):
                    folder.rmdir()
        states = [change.status for change in plans]
        if not write and action != "status":
            status = "planned"
        elif len(set(states)) == 1:
            status = states[0]
        elif action == "install":
            status = "installed"
        elif action == "uninstall":
            status = "unregistered"
        else:
            status = "partial"
        return {
            "client": client,
            "scope": scope,
            "status": status,
            "changed": write and bool(edits),
            "skills": [
                {
                    "name": name,
                    "path": str(change.file),
                    "status": change.status if write or action == "status" else "planned",
                    "current_source": change.current_source if action == "status" else None,
                }
                for name, change in zip(SKILLS, plans, strict=True)
            ],
        }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("install", "status", "uninstall"))
    parser.add_argument("--client", required=True, choices=SKILL_PATHS)
    parser.add_argument("--scope", choices=("project", "user"), default="user")
    parser.add_argument("--client-home", type=Path)
    parser.add_argument("--project-dir", type=Path)
    parser.add_argument(
        "--yes", action="store_true", help="Apply the change; by default only plan."
    )
    try:
        print(json.dumps(manage_skill(**vars(parser.parse_args())), ensure_ascii=False))
    except (OSError, ValueError) as error:
        print(json.dumps({"status": "blocked", "message": str(error)}), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

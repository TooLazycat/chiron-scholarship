"""Check repository documentation without executing example commands or user input."""

import argparse
import ast
import collections
import json
import re
import shutil
import subprocess
import sys
from functools import cache
from pathlib import Path
from urllib.parse import unquote, urlsplit

if __package__:
    from .documentation_contract import inspect_contract
else:
    if sys.flags.safe_path:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
    from documentation_contract import inspect_contract

ROOT = Path(__file__).resolve().parents[1]
LINK = re.compile(r"\[[^\]\n]*\]\(\s*(?:<([^>\n]+)>|([^\s)]+))(?:\s+\"[^\"]*\")?\s*\)")
FENCE = re.compile(r"^\s{0,3}(`{3,}|~{3,})([^\n]*)$")
SCRIPT = re.compile(r"(?<![\w/.-])(?:scripts|benchmarks)/[\w/.-]+\.py\b")
PS_PARSE = """
$errors = $null
$source = [Console]::In.ReadToEnd()
[void][System.Management.Automation.Language.Parser]::ParseInput($source,[ref]$null,[ref]$errors)
if ($errors.Count -gt 0) { $errors | ForEach-Object { [Console]::Error.WriteLine($_.Message) }; exit 1 }
"""


def fenced_check(language, block, shells):
    if language == "json":
        json.loads(block)
    elif language == "python":
        ast.parse(block)
    elif language in shells:
        command = shells[language]
        if not command:
            return "interpreter_unavailable"
        checked = subprocess.run(command, input=block, capture_output=True, text=True)
        if checked.returncode:
            raise ValueError(checked.stderr.strip())
    else:
        return "display_only"
    return "syntax_checked"


@cache
def command_contract(script):
    help_text = subprocess.check_output(
        [sys.executable, str(ROOT / script), "--help"], text=True, cwd=ROOT
    )
    choices = re.search(r"^  \{([^{}\s]+)\}\s*$", help_text, re.MULTILINE)
    actions = set(choices[1].split(",")) if choices else set()
    return set(re.findall(r"--[a-z][a-z0-9-]*", help_text)), actions


def install_examples(snippet):
    match = re.search(
        r"(?:^|\s)(?:scripts/(install(?:_skill)?|fetch_release)\.py|"
        r"(?:\./)?install\.sh|(?:\.\\)?install\.ps1)\s+(.+)$",
        snippet.strip(),
    )
    if match:
        script = "scripts/" + (match[1] or "install") + ".py"
        action = re.match(r"([a-z][a-z0-9-]*)(?:\s|$)", match[2])
        return (
            script,
            set(re.findall(r"--[a-z][a-z0-9-]*", match[2])),
            action[1] if action else None,
        )
    return None


def guide_versions(name, contents, package, published, release_target=None):
    """Check installation version declarations without rewriting dated references."""
    version = r"(\d+\.\d+\.\d+[a-z0-9.]*)"
    labels = {
        "README.md": [(rf"^\*\*v{version} 개발 후보", package)],
        "docs/INSTALLATION.md": [
            (rf"v{version}는 로컬 검증용 후보", package),
            (rf"GitHub에 게시된 제품은 v{version}", published),
        ],
        "docs/installation/EN.md": [
            (rf"The v{version} candidate", package),
            (rf"^# Install PROJECT CHIRON v{version}", release_target or published),
            (rf"The published GitHub prerelease is v{version}", published),
        ],
    }
    if name not in labels:
        return []
    # Version-like words in historical comparisons have a different meaning.
    checks = list(labels[name])
    rc = re.search(r"rc\d+$", package)
    if rc and name == "docs/INSTALLATION.md":
        checks.append((r"팀이 제공한 (rc\d+) ZIP", rc[0]))
    errors = []
    if package not in contents:
        errors.append(f"{name}: missing current package version {package}")
    for expression, expected in checks:
        for actual in re.findall(expression, contents, flags=re.MULTILINE):
            if actual.rstrip(".") != expected:
                errors.append(f"{name}: installation version {actual} should be {expected}")
    return errors


def historical(path):
    name = path.as_posix()
    return (
        name.startswith(("verification/", "docs/decisions/", "docs/RELEASE-"))
        or name == "docs/idea-money-urgent-students.md"
    )


def run(*, inventory=False, write_status=False):
    paths = (
        subprocess.check_output(["git", "ls-files", "-co", "--exclude-standard", "-z"], cwd=ROOT)
        .decode()
        .split("\0")
    )
    files = sorted({ROOT / path for path in paths if path and (ROOT / path).is_file()})
    documents = [p for p in files if p.suffix.lower() == ".md"]
    current, errors = inspect_contract(ROOT, files, write_status=write_status)
    fragments, headings = [], {}
    blocks, counts = collections.Counter(), collections.Counter()
    sh, ps = shutil.which("sh"), shutil.which("pwsh")
    shells = {key: [sh, "-n"] if sh else None for key in ("sh", "shell")}
    bash = shutil.which("bash")
    shells["bash"] = [bash, "-n"] if bash else None
    shells["powershell"] = (
        [ps, "-NoProfile", "-NonInteractive", "-Command", PS_PARSE] if ps else None
    )

    def check_commands(snippets, name, line_no):
        for snippet in snippets:
            example = install_examples(snippet)
            if example:
                target, options, action = example
                counts["installer_command_examples"] += 1
                if not (ROOT / target).is_file():
                    errors.append(f"{name}:{line_no} missing script: {target}")
                    continue
                allowed_options, actions = command_contract(target)
                if not historical(Path(name)) and action and actions and action not in actions:
                    errors.append(f"{name}:{line_no} unknown {target} command: {action}")
                for option in sorted(options - allowed_options):
                    errors.append(f"{name}:{line_no} unknown {target} option: {option}")

    for path in documents:
        name = path.relative_to(ROOT).as_posix()
        headings[path] = set()
        fence, content, language, start = "", [], "", 0
        for line_no, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            marker = FENCE.match(line)
            if fence:
                if not (marker and marker[1].startswith(fence) and not marker[2].strip()):
                    content.append(line)
                    continue
                block = "\n".join(content) + "\n"
                try:
                    outcome = fenced_check(language, block, shells)
                except (SyntaxError, ValueError) as exc:
                    errors.append(f"{name}:{start} {language}: {exc}")
                    outcome = "invalid"
                blocks[language, outcome] += 1
                if language in ("sh", "shell", "powershell"):
                    check_commands(block.replace("\\\n", " ").splitlines(), name, start)
                for ref in set(SCRIPT.findall(block)):
                    counts["example_script_paths"] += 1
                    if not (ROOT / ref).is_file():
                        errors.append(f"{name}:{start} missing script: {ref}")
                fence = ""
                continue
            if marker:
                fence, language, start = marker[1], marker[2].strip().lower() or "text", line_no
                content = []
                continue
            if line.startswith("#"):
                heading = re.sub(r"^#{1,6}\s+|\s+#+$", "", line).strip().lower()
                slug = re.sub(r"[^\w\- ]", "", heading).replace(" ", "-")
                base, num = slug, 0
                while slug in headings[path]:
                    num += 1
                    slug = f"{base}-{num}"
                headings[path].add(slug)
            check_commands(re.findall(r"`([^`]+)`", line), name, line_no)
            visible = re.sub(r"`[^`]*`", "", line)
            for match in LINK.finditer(visible):
                url = urlsplit(match[1] or match[2])
                if url.scheme or url.netloc:
                    counts["external_links_inventory_only"] += 1
                    continue
                counts["local_links"] += 1
                target = (path.parent / unquote(url.path)).resolve() if url.path else path
                if not target.is_relative_to(ROOT) or not target.exists():
                    errors.append(f"{name}:{line_no} missing target: {url.geturl()}")
                elif url.fragment and target.suffix.lower() == ".md":
                    fragments.append((name, line_no, target, unquote(url.fragment)))
        if fence:
            errors.append(f"{name}:{start} unclosed fence")
    for name, line, target, slug in fragments:
        if slug not in headings.get(target, ()):
            errors.append(f"{name}:{line} unknown heading: {target.name}#{slug}")
    for path in files:
        rel = path.relative_to(ROOT)
        if path.suffix == ".json" and (
            rel.parts[0] in {"configs", "plugins"} or "example" in path.name
        ):
            counts["json_configuration_or_example_files"] += 1
            try:
                json.loads(path.read_bytes())
            except ValueError as exc:
                errors.append(f"{rel}: {exc}")
    if current.get("package") and current.get("published_tag"):
        for guide in ("README.md", "docs/INSTALLATION.md", "docs/installation/EN.md"):
            errors.extend(
                guide_versions(
                    guide,
                    (ROOT / guide).read_text(encoding="utf-8"),
                    current["package"],
                    current["published_tag"].removeprefix("v"),
                    current["release_target"].removeprefix("v"),
                )
            )
    renderer = subprocess.run(
        [sys.executable, str(ROOT / "scripts/render_architecture.py"), "--check"],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    current["architecture_artifacts"] = {"verified": renderer.returncode == 0}
    if renderer.returncode:
        errors.append("architecture export check: " + renderer.stderr.strip())
    return {
        "ok": not errors,
        "documents": len(documents),
        "current_contract": current,
        **(
            {
                "inventory": [
                    {
                        "path": p.relative_to(ROOT).as_posix(),
                        "historical": historical(p.relative_to(ROOT)),
                    }
                    for p in documents
                ]
            }
            if inventory
            else {}
        ),
        **counts,
        "code_blocks": [
            {"language": k[0], "check": k[1], "count": v} for k, v in sorted(blocks.items())
        ],
        "errors": errors,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--inventory", action="store_true", help="Include every Markdown path in the report"
    )
    parser.add_argument(
        "--write-status", action="store_true", help="Update only the marked evidence table"
    )
    options = parser.parse_args()
    report = run(inventory=options.inventory, write_status=options.write_status)
    print(json.dumps(report, indent=2, ensure_ascii=False))
    sys.exit(not report["ok"])

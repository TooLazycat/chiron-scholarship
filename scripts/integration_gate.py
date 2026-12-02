"""Run the local integration checks and optionally publish the verified tree through a PR."""

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[1]
REPO = "jhchoi0309/Project-CHIRON"
SECRET = re.compile(
    rb"-----BEGIN (?:ENCRYPTED |RSA |EC |OPENSSH )?PRIVATE KEY-----|"
    rb"gh[pours]_[A-Za-z0-9]{32,}|github_pat_[A-Za-z0-9_]{50,}|"
    rb"sk-(?:proj-)?[A-Za-z0-9_-]{40,}|https?://[^/@\s:]+:[^/@\s]+@"
)
DATABASE = re.compile(r"\.(?:sqlite3?|db)(?:-wal|-shm|-journal)?$", re.I)


def run(*args, env=None):
    return subprocess.check_output(args, cwd=ROOT, env=env).decode().strip()


def git(*args):
    return run("git", *args)


def api(*args):
    return json.loads(run("gh", "api", *args))


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def clean():
    require(
        not git("status", "--porcelain"), "Commit reviewed work on the development branch first"
    )


def review_path(name):
    path = PurePosixPath(name)
    environment_file = path.name == ".env" or (
        path.name.startswith(".env.") and path.name not in {".env.example", ".env.sample"}
    )
    if DATABASE.search(path.name) or environment_file or ".ssh" in path.parts:
        raise ValueError(f"Private runtime path in proposed history: {name}")


def guard_gold(name, content):
    # Checked without logging case bodies, fields, or decisions.
    if not re.search(rb'"partition"\s*:\s*"independent"', content):
        return
    try:
        document = json.loads(content)
    except (UnicodeDecodeError, ValueError):
        return
    if isinstance(document, dict) and str(document.get("schema", "")).startswith(
        "chiron.scholarship-gold/"
    ):
        raise ValueError(f"Custodian-only independent gold in {name}; contents withheld")


def scan_history(base, head):
    # Objects reachable in an intermediate commit are also sent by a normal push.
    objects = git("rev-list", "--objects", f"{base}..{head}").splitlines()
    count = 0
    for row in objects:
        oid, _, name = row.partition(" ")
        if not name or git("cat-file", "-t", oid) != "blob":
            continue
        review_path(name)
        content = subprocess.check_output(["git", "cat-file", "blob", oid], cwd=ROOT)
        if content.startswith(b"SQLite format 3\x00") or SECRET.search(content):
            raise ValueError(f"Review sensitive data in {name}; contents withheld")
        guard_gold(name, content)
        count += 1
    # A renamed old object may already be reachable from the base.
    paths = subprocess.check_output(
        ["git", "diff", "--name-only", "--diff-filter=ACMRT", "-z", base, head], cwd=ROOT
    )
    for path in paths.split(b"\0"):
        if path:
            review_path(os.fsdecode(path))
    return count


def current_target():
    allowed = {
        f"https://github.com/{REPO}",
        f"git@github.com:{REPO}",
        f"ssh://git@github.com/{REPO}",
    }
    for options in ((), ("--push",)):
        urls = git("remote", "get-url", "--all", *options, "origin").splitlines()
        require(
            len(urls) == 1 and urls[0].removesuffix(".git") in allowed,
            "Expected the CHIRON GitHub fetch and push destination",
        )
    run("git", "fetch", "--no-tags", "origin", "main")
    return git("rev-parse", "FETCH_HEAD^{commit}")


def local_gate(base, head, ruff):
    require(git("merge-base", base, head) == base, "Integrate the current main and retest")
    run("git", "diff", "--check", base, head)
    scanned = scan_history(base, head)
    subprocess.run([ruff, "check", "."], cwd=ROOT, check=True)
    subprocess.run([ruff, "format", "--check", "."], cwd=ROOT, check=True)
    docs = json.loads(run(sys.executable, "scripts/verify_docs.py", "--inventory"))
    require(docs["ok"], "Documentation validation failed")
    with tempfile.TemporaryDirectory(prefix="chiron-integration-") as tmp:
        report = Path(tmp) / "suite.json"
        env = {k: v for k, v in os.environ.items() if not k.startswith("CHIRON_")}
        home = Path(tmp) / "home"
        home.mkdir()
        env.update(
            HOME=str(home),
            USERPROFILE=str(home),
            APPDATA=str(home / "Roaming"),
            LOCALAPPDATA=str(home / "Local"),
            XDG_CONFIG_HOME=str(home / "config"),
            XDG_DATA_HOME=str(home / "data"),
            CODEX_HOME=str(home / ".codex"),
            PYTHONPATH=str(ROOT / "src"),
            CHIRON_DATA_DIR=str(Path(tmp) / "data"),
        )
        run(
            sys.executable,
            "scripts/ci_compatibility.py",
            "--suite",
            "dev",
            "--output",
            str(report),
            env=env,
        )
        suite = json.loads(report.read_bytes())
    require(suite["ok"], "Regression suite failed or a required test was skipped")
    clean()
    require(git("rev-parse", "HEAD") == head, "HEAD changed during verification")
    return {
        "base": base,
        "head": head,
        "tree": git("rev-parse", f"{head}^{{tree}}"),
        "suite": suite,
        "documents": docs["documents"],
        "local_links": docs["local_links"],
        "scanned_new_blobs": scanned,
        "ruff": run(ruff, "--version"),
    }


def verify_pr(pr, head, base, branch):
    require(
        not pr["isCrossRepository"] and pr["headRefName"] == branch and pr["baseRefName"] == "main",
        "Unexpected PR repository or branches",
    )
    require(pr["headRefOid"] == head and pr["baseRefOid"] == base, "PR changed; repeat the gate")
    require(not pr["isDraft"], "Finish draft review before merging")
    require(pr["reviewDecision"] not in {"CHANGES_REQUESTED", "REVIEW_REQUIRED"}, "Review pending")
    require(pr["mergeStateStatus"] == "CLEAN", f"Merge is not ready: {pr['mergeStateStatus']}")


def publish(base, head, branch, args):
    require(current_target() == base, "Remote main advanced during validation")
    config = api(f"repos/{REPO}")
    require(
        not config["delete_branch_on_merge"], "Repository automatically deletes merged branches"
    )
    require(config["allow_merge_commit"], "This integration needs a history-preserving merge")
    # No force flag. Concurrent updates to someone else's branch fail normally.
    run("git", "push", "origin", f"{head}:refs/heads/{branch}")
    prs = api(
        "-X",
        "GET",
        f"repos/{REPO}/pulls",
        "-f",
        "base=main",
        "-f",
        f"head={REPO.split('/')[0]}:{branch}",
        "-f",
        "state=open",
    )
    if prs:
        number = prs[0]["number"]
    else:
        url = run(
            "gh",
            "pr",
            "create",
            "--repo",
            REPO,
            "--base",
            "main",
            "--head",
            branch,
            "--title",
            args.title,
            "--body-file",
            str(args.body_file.resolve()),
        )
        number = int(url.rsplit("/", 1)[1])
    print(f"https://github.com/{REPO}/pull/{number}", flush=True)
    if args.action == "open":
        return
    fields = "isCrossRepository,headRefName,baseRefName,headRefOid,baseRefOid,isDraft,reviewDecision,mergeStateStatus"
    for attempt in range(6):
        pr = json.loads(run("gh", "pr", "view", str(number), "--repo", REPO, "--json", fields))
        if pr["mergeStateStatus"] != "UNKNOWN" or attempt == 5:
            break
        time.sleep(2)
    verify_pr(pr, head, base, branch)
    require(current_target() == base, "Main advanced before merge; repeat validation")
    run("gh", "pr", "merge", str(number), "--repo", REPO, "--merge", "--match-head-commit", head)
    merged = api(f"repos/{REPO}/pulls/{number}")
    require(merged["merged"], "GitHub did not confirm the merge")
    commit = api(f"repos/{REPO}/git/commits/{merged['merge_commit_sha']}")
    require([p["sha"] for p in commit["parents"]] == [base, head], "Review concurrent base update")
    require(commit["tree"]["sha"] == git("rev-parse", f"{head}^{{tree}}"), "Inspect merge tree")
    tip = current_target()
    require(git("merge-base", tip, commit["sha"]) == commit["sha"], "Verify remote main")
    print(json.dumps({"pr": number, "merge_commit": commit["sha"], "main": tip}))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("action", choices=("check", "open", "merge"))
    p.add_argument("--base", help="Local base for check; defaults to origin/main")
    p.add_argument("--ruff", default="ruff")
    p.add_argument("--receipt", type=Path, help="Optional new JSON outside the checkout")
    p.add_argument("--title")
    p.add_argument("--body-file", type=Path)
    args = p.parse_args()
    clean()
    branch = git("branch", "--show-current")
    if args.action != "check":
        require(branch and branch != "main", "Publish a named development branch")
        require(not args.base, "Publishing always uses the current remote main")
        require(
            args.title and args.body_file and args.body_file.is_file(),
            "Supply PR title and reviewed body file",
        )
    if args.receipt:
        require(
            not args.receipt.resolve().is_relative_to(ROOT),
            "Write the run receipt outside the checkout",
        )
        require(not args.receipt.exists(), "Use a new receipt path")
    base = (
        git("rev-parse", "--verify", (args.base or "origin/main") + "^{commit}")
        if args.action == "check"
        else current_target()
    )
    head = git("rev-parse", "HEAD")
    result = local_gate(base, head, args.ruff)
    encoded = json.dumps(result, ensure_ascii=False, indent=2)
    if args.receipt:
        with args.receipt.open("x", encoding="utf-8") as file:
            file.write(encoded + "\n")
    print(encoded, flush=True)
    if args.action != "check":
        publish(base, head, branch, args)


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, subprocess.CalledProcessError) as exc:
        sys.exit(str(exc))

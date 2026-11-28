import json
from pathlib import Path

FIELDS = {
    "name",
    "origin",
    "maintainer",
    "version",
    "commit",
    "license",
    "purpose",
    "modules",
    "dependencies",
    "tests",
    "security_review",
    "state",
    "replacement",
    "verified_on",
}


def read_registry(path: Path, module: str | None = None) -> list[dict]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, list):
        raise ValueError("Registry must be an array")
    seen = set()
    for row in data:
        if not isinstance(row, dict) or row.keys() != FIELDS:
            raise ValueError("Invalid skill registry record")
        if row["name"] in seen or row["state"] not in {"candidate", "active", "disabled"}:
            raise ValueError("Invalid skill registry state")
        if row["state"] == "active" and not (row["version"] or row["commit"]):
            raise ValueError("An active external component requires a pinned version or commit")
        seen.add(row["name"])
    return [row for row in data if module is None or module in row["modules"]]

"""Verify dependencies and maintain user-selected local schemas with the installed runtime."""

import json
import os
import sqlite3
import sys
from contextlib import closing
from pathlib import Path


def inspect(directory):
    from chiron.infrastructure import KINDS, installed_schema_version

    result = {}
    for kind, application_id in KINDS.items():
        dbfile = directory / (kind + ".sqlite3")
        if dbfile.is_symlink() or (dbfile.exists() and not dbfile.is_file()):
            raise ValueError("Expected a regular " + kind + " database")
        if not dbfile.exists():
            continue
        with closing(
            sqlite3.connect(dbfile.resolve().as_uri() + "?mode=ro", uri=True, timeout=5)
        ) as db:
            db.execute("BEGIN")
            application = db.execute("PRAGMA application_id").fetchone()[0]
            version = db.execute("PRAGMA user_version").fetchone()[0]
            expected = installed_schema_version(kind)
            if application != application_id or not 1 <= version <= expected:
                raise ValueError("Unrecognized or unsupported " + kind + " database schema")
            if db.execute("PRAGMA quick_check(1)").fetchone()[0] != "ok":
                raise ValueError("The " + kind + " database failed its integrity check")
            result[kind] = {"current": version, "expected": expected}
    return result


def maintain(action, directory):
    from chiron.infrastructure import Database

    plan = inspect(directory)
    if action == "plan":
        return plan
    if action not in {"migrate", "rehearse"}:
        raise ValueError("Unknown schema operation")
    selected = (
        {"public", "private", "remote_grants"}
        if action == "rehearse"
        else {"public", "remote_grants"}
    )
    if os.environ.get("CHIRON_FREEZE") == "1" and any(
        row["current"] != row["expected"] for kind, row in plan.items() if kind in selected
    ):
        raise ValueError("CHIRON_FREEZE disables schema migrations")
    for kind, values in plan.items():
        if kind in selected and values["current"] != values["expected"]:
            Database(directory, kind)
    final = inspect(directory)
    if any(row["current"] != row["expected"] for kind, row in final.items() if kind in selected):
        raise ValueError("Incomplete schema migration")
    return final


def check_dependencies(extras):
    from importlib.metadata import distribution

    from pip._vendor.packaging.requirements import Requirement

    # pip check covers base requirements. Follow the entire graph of requested
    # extras too, including requirements of a selected dependency's own extras.
    queue = [("project-chiron", tuple(extras))]
    seen = set()
    while queue:
        name, extra_names = queue.pop()
        identity = (name.lower(), extra_names)
        if identity in seen:
            continue
        seen.add(identity)
        for text in distribution(name).requires or []:
            req = Requirement(text)
            if req.marker and not any(
                req.marker.evaluate({"extra": extra}) for extra in ("", *extra_names)
            ):
                continue
            if req.url or not req.specifier.contains(
                distribution(req.name).version, prereleases=True
            ):
                raise ValueError("A required local distribution is missing or incompatible")
            queue.append((req.name, tuple(sorted(req.extras))))
    import mcp  # noqa: F401 -- verify that the SDK imports in this interpreter

    return {"ok": True}


if __name__ == "__main__":
    try:
        result = (
            check_dependencies(sys.argv[2:])
            if sys.argv[1] == "dependencies"
            else maintain(sys.argv[1], Path(sys.argv[2]))
        )
        print(json.dumps(result))
    except Exception as error:
        print(
            json.dumps(
                {
                    "error": "DEPENDENCY_CHECK"
                    if sys.argv[1] == "dependencies"
                    else "SCHEMA_CHECK",
                    "message": str(error),
                }
            ),
            file=sys.stderr,
        )
        raise SystemExit(1) from None

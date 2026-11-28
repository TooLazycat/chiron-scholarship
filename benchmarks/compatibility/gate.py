"""Compare a virgin public replay and protocol gates with the immutable v0.2.0rc1."""

import argparse
import asyncio
import hashlib
import io
import json
import os
import platform
import shutil
import sqlite3
import subprocess
import sys
import tarfile
import tempfile
import time
import tomllib
import unittest
from datetime import UTC, datetime
from importlib import metadata
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
TAG = "v0.2.0rc1"
COMMIT = "81c70a1cfc8ae2b2a8ad9fa2d9a92e8ac6934d38"
FROZEN_IDENTITIES = HERE / "public_identity_218.json"
FROZEN_REPORT = HERE / "baseline_v020rc1.json"
PUBLIC_TOOLS = {
    "search_opportunities",
    "get_opportunity",
    "get_coverage",
    "list_sources",
    "get_source_status",
    "get_opportunity_evidence",
    "get_opportunity_history",
}


def encode(value):
    return (
        json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=True) + "\n"
    ).encode()


def digest(data):
    return hashlib.sha256(data).hexdigest()


def read_json(path):
    return json.loads(path.read_bytes())


def dump(path, obj):
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def check(command, *, root, frozen=False, allowed=(0,), timeout=180):
    env = {k: v for k, v in os.environ.items() if not k.startswith("CHIRON_") and k != "PYTHONPATH"}
    env.update(PYTHONDONTWRITEBYTECODE="1", PYTHONUTF8="1")
    if frozen:
        env["CHIRON_FREEZE"] = "1"
    result = subprocess.run(command, cwd=root, env=env, capture_output=True, timeout=timeout)
    if result.returncode not in allowed:
        raise RuntimeError(
            f"{Path(str(command[0])).name} exited with {result.returncode}: "
            + result.stderr[-1800:].decode(errors="replace")
        )
    return result.stdout


def worker_call(worker, tree, db, python=None, frozen=False):
    return json.loads(
        check(
            [
                python or sys.executable,
                "-I",
                "-B",
                str(Path(__file__).resolve()),
                "--worker",
                worker,
                "--tree",
                str(tree),
                "--db",
                str(db),
            ],
            root=tree,
            frozen=frozen,
        )
    )


def pinned_tree(base):
    actual = check(["git", "rev-parse", f"{TAG}^{{commit}}"], root=ROOT).decode().strip()
    if actual != COMMIT:
        raise ValueError("Release tag does not identify the pinned commit")
    raw = check(["git", "archive", "--format=tar", COMMIT], root=ROOT)
    dest = base / "reference"
    dest.mkdir()
    with tarfile.open(fileobj=io.BytesIO(raw), mode="r:") as tar:
        tar.extractall(path=dest, filter="data")
    return dest


def collect_worker(name, tree, db):
    sys.path[:0] = [str(tree / "src"), str(tree)]
    if name == "platform":
        versions = {}
        for project in (
            "mcp",
            "pydantic",
            "pydantic-core",
            "pypdf",
            "cffi",
            "rpds-py",
            "httpx",
            "anyio",
        ):
            try:
                versions[project] = metadata.version(project)
            except metadata.PackageNotFoundError:
                versions[project] = None
        return {
            "os": platform.system(),
            "os_release": platform.release(),
            "os_version": platform.mac_ver()[0] or platform.version(),
            "machine": platform.machine(),
            "implementation": platform.python_implementation(),
            "python": platform.python_version(),
            "sqlite": sqlite3.sqlite_version,
            "distributions": versions,
        }
    if name == "suite":
        suite = unittest.defaultTestLoader.discover(str(tree / "tests"), top_level_dir=str(tree))
        start = time.perf_counter()
        log = io.StringIO()
        result = unittest.TextTestRunner(stream=log, verbosity=1).run(suite)
        failed = [(test.id(), "failure") for test, _ in result.failures] + [
            (test.id(), "error") for test, _ in result.errors
        ]
        return {
            "ran": result.testsRun,
            "passed": result.testsRun
            - len(result.skipped)
            - len(failed)
            - len(result.expectedFailures)
            - len(result.unexpectedSuccesses),
            "skips": [test.id() for test, _ in result.skipped],
            "failed": failed,
            "expected_failures": len(result.expectedFailures),
            "unexpected_successes": len(result.unexpectedSuccesses),
            "elapsed_seconds": round(time.perf_counter() - start, 3),
            "successful": result.wasSuccessful(),
        }
    if name == "tools":
        return asyncio.run(mcp_measure(tree, db))
    from chiron.core import ChironError
    from chiron.opportunities import OpportunityStore

    if name == "freeze-write":
        from benchmarks.fieldwork.replay import replay

        try:
            replay(db, include_legacy=True)
        except ChironError as exc:
            return {"write_denied_with": exc.code}
        return {"write_denied_with": None}
    store = OpportunityStore(db)
    rows = []
    offsets = []
    offset = 0
    while offset is not None:
        if offset in offsets or len(offsets) > 100:
            raise ValueError("Search pagination did not finish")
        offsets.append(offset)
        page = store.search(offset=offset, limit=100, include_coverage=False)
        rows.extend(
            [[row["id"], row["canonical_url"], row["official_url"]] for row in page["items"]]
        )
        offset = page["next_offset"]
    rows.sort(key=lambda row: row[0])
    with sqlite3.connect((db / "public.sqlite3").resolve().as_uri() + "?mode=ro", uri=True) as conn:
        db_pairs = conn.execute(
            "SELECT id, canonical_url FROM opportunities ORDER BY id"
        ).fetchall()
        integrity = conn.execute("PRAGMA integrity_check").fetchone()[0]
    return {
        "rows": rows,
        "offsets": offsets,
        "sqlite_pairs_match": [tuple(it[:2]) for it in rows] == db_pairs,
        "integrity": integrity,
    }


async def mcp_measure(tree, db):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    process = StdioServerParameters(
        command=sys.executable,
        args=["-B", str(tree / "run_chiron.py"), "--data-dir", str(db), "mcp", "--collection"],
        cwd=tree,
        env={"CHIRON_FREEZE": "1", "PYTHONDONTWRITEBYTECODE": "1"},
    )
    async with (
        asyncio.timeout(25),
        stdio_client(process) as (rcv, snd),
        ClientSession(rcv, snd) as client,
    ):
        info = await client.initialize()
        listing = await client.list_tools()
        tools = sorted(tool.name for tool in listing.tools)
        search = await client.call_tool("search_opportunities", {"limit": 1})
        value = search.structuredContent or {}
        items = value.get("items") or []
        row_id = items[0]["id"] if items else None
        confirmation = (
            await client.call_tool("get_opportunity", {"opportunity_id": row_id})
            if row_id
            else None
        )
        detail = confirmation.structuredContent if confirmation and not confirmation.isError else {}
        checked = {
            "search_opportunities": bool(row_id),
            "get_opportunity": bool(row_id and (detail or {}).get("id") == row_id),
        }
        if row_id:
            source_id = items[0]["source_ids"][0]
            for name, arguments, field in (
                ("get_opportunity_evidence", {"opportunity_id": row_id}, "evidence"),
                ("get_opportunity_history", {"opportunity_id": row_id}, "versions"),
                ("list_sources", {"limit": 1}, "sources"),
                ("get_source_status", {"source_id": source_id}, "recent_scans"),
                ("get_coverage", {}, "stored_unique_opportunities"),
            ):
                result = await client.call_tool(name, arguments)
                content = result.structuredContent or {}
                checked[name] = not result.isError and field in content
                if "opportunity_id" in arguments:
                    checked[name] = checked[name] and content.get("id") == row_id
        return {
            "status": "PASSED"
            if set(tools) >= PUBLIC_TOOLS and set(checked) == PUBLIC_TOOLS and all(checked.values())
            else "FAILED",
            "client": "MCP Python SDK through stdio",
            "server_name": info.serverInfo.name,
            "protocol_version": info.protocolVersion,
            "advertised_tools": tools,
            "legacy_read_tools_retained": sorted(PUBLIC_TOOLS & set(tools)),
            "sample_id": row_id,
            "sample_lookup_matches": bool(row_id and (detail or {}).get("id") == row_id),
            "successful_calls": checked,
        }


def identity_summary(rows):
    return {
        "rows": len(rows),
        "distinct_ids": len({r[0] for r in rows}),
        "distinct_canonical_urls": len({r[1] for r in rows}),
        "nonnull_official_urls": sum(row[2] is not None for row in rows),
        "id_sha256": digest(encode([r[0] for r in rows])),
        "canonical_urls_in_id_order_sha256": digest(encode([r[1] for r in rows])),
        "official_urls_in_id_order_sha256": digest(encode([r[2] for r in rows])),
        "id_canonical_pairs_sha256": digest(encode([r[:2] for r in rows])),
        "id_tab_canonical_lf_sha256": digest(
            "".join(f"{row[0]}\t{row[1]}\n" for row in rows).encode()
        ),
        "id_canonical_official_sha256": digest(encode(rows)),
    }


def difference(expected, observed):
    want = {row[0]: row[1:] for row in expected}
    got = {row[0]: row[1:] for row in observed}
    return {
        "missing_ids": sorted(want.keys() - got.keys()),
        "unexpected_ids": sorted(got.keys() - want.keys()),
        "changed_urls": [
            {"id": key, "baseline": want[key], "candidate": got[key]}
            for key in sorted(want.keys() & got.keys())
            if want[key] != got[key]
        ],
    }


def file_digests(directory):
    return {
        p.name: digest(p.read_bytes())
        for p in sorted(directory.glob("public.sqlite3*"))
        if p.is_file()
    }


def local_lab():
    commands = (
        "limactl",
        "lima",
        "multipass",
        "vmrun",
        "prlctl",
        "VBoxManage",
        "qemu-system-aarch64",
        "qemu-system-x86_64",
        "docker",
        "podman",
        "orb",
        "virsh",
        "utmctl",
    )
    result = {
        "running_guest_checks": False,
        "cli_on_path": [cmd for cmd in commands if shutil.which(cmd)],
        "checked_cli_names": list(commands),
    }
    if platform.system() == "Darwin":
        apps = (
            "Lima",
            "UTM",
            "VMware Fusion",
            "Parallels Desktop",
            "VirtualBox",
            "Docker",
            "OrbStack",
            "Multipass",
        )
        places = (Path("/Applications"), Path.home() / "Applications")
        result["installed_mac_apps"] = [
            name for name in apps if any((place / f"{name}.app").is_dir() for place in places)
        ]
        result["checked_mac_app_names"] = list(apps)
        layouts = {
            "lima": (".lima", "*/lima.yaml"),
            "UTM": ("Library/Containers/com.utmapp.UTM/Data/Documents", "*.utm"),
            "Parallels": ("Parallels", "*.pvm"),
            "VMware": ("Virtual Machines.localized", "*.vmwarevm"),
            "VirtualBox": ("VirtualBox VMs", "*/*.vbox"),
        }
        result["standard_guest_metadata_present"] = {
            name: any((Path.home() / folder).glob(pattern))
            for name, (folder, pattern) in layouts.items()
        }
    return result


def source_fingerprints(tree):
    def fingerprint(files):
        return digest(
            encode({p.relative_to(tree).as_posix(): digest(p.read_bytes()) for p in sorted(files)})
        )

    code = [
        tree / "pyproject.toml",
        tree / "run_chiron.py",
        *tree.glob("install.sh"),
        *tree.glob("install.ps1"),
        *tree.glob("requirements*.txt"),
        *(tree / "src").rglob("*.py"),
        *(tree / "src").rglob("*.sql"),
        *(tree / "scripts").glob("*.py"),
    ]
    tests = [
        p
        for p in (tree / "tests").rglob("*")
        if p.is_file() and "__pycache__" not in p.parts and p.suffix != ".pyc"
    ]
    return {
        "runtime_and_scripts_sha256": fingerprint(code),
        "suite_and_fixture_sha256": fingerprint(tests),
        "configs_sha256": fingerprint(p for p in (tree / "configs").rglob("*") if p.is_file()),
        "client_plugins_sha256": fingerprint(
            p for p in (tree / "plugins").rglob("*") if p.is_file()
        ),
    }


def board_and_deadline(tree, tmp):
    folder = tree / "benchmarks/evaluation"
    panels = {}
    for name, gold, stage, extra in (
        ("original_four", "board_rules_after_diagnosis.json", "after_diagnosis", []),
        (
            "confirmation",
            "board_confirmation_results.json",
            "independent_confirmation",
            ["--input", str(tree / "benchmarks/fieldwork/board_confirmation.json")],
        ),
    ):
        filename = tmp / (name + ".json")
        check(
            [
                sys.executable,
                str(folder / "board_rules.py"),
                "--stage",
                stage,
                "--baseline-report",
                str(folder / gold),
                "--output",
                str(filename),
                *extra,
            ],
            root=tree,
        )
        result = read_json(filename)
        panels[name] = {
            "scope": "frozen historical board observations replayed for compatibility",
            "acquisition": {k: v for k, v in result["acquisition"].items() if k != "unobserved"},
            "corpus_sha256": result["corpus_sha256"],
            "scores": result["engines"]["v020"]["summary"],
        }
    deadlines = {}
    for panel in ("initial", "confirmation", "fieldwork"):
        filename = tmp / f"deadlines-{panel}.json"
        check(
            [sys.executable, str(folder / "run.py"), "--panel", panel, "--output", str(filename)],
            root=tree,
        )
        result = read_json(filename)
        for stratum, metrics in result["strata"].items():
            measured = metrics["v0.2_detail"]
            deadlines[stratum] = {
                k: measured[k]
                for k in (
                    "specimens",
                    "correct_among_supplied_for_applicable",
                    "provided_among_applicable",
                    "correct_among_all_applicable",
                    "incorrect_single_on_nonfixed",
                )
            }
    return panels, deadlines


def compare(tree, tmp, args):
    field = tree / "benchmarks/fieldwork"
    metadata = tomllib.loads((tree / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    database = tmp / "public-replay"
    replay_args = [
        sys.executable,
        str(field / "replay.py"),
        "--data-dir",
        str(database),
        "--include-legacy",
    ]
    audit = json.loads(check([sys.executable, str(field / "verify.py")], root=tree))
    replay_first = json.loads(check(replay_args, root=tree))
    first = worker_call("records", tree, database)
    replay_second = json.loads(check(replay_args, root=tree))
    second = worker_call("records", tree, database)
    before = file_digests(database)
    frozen = worker_call("records", tree, database, frozen=True)
    frozen_write = worker_call("freeze-write", tree, database, frozen=True)
    after = file_digests(database)
    boards, deadlines = board_and_deadline(tree, tmp)
    report = {
        "observed_at_utc": datetime.now(UTC).isoformat(timespec="seconds"),
        "baseline_tag": TAG,
        "baseline_commit": COMMIT,
        "source_version": metadata["version"],
        "source_mode": "pinned_git_archive" if args.tag else "supplied_source_tree",
        "identity_encoding": "UTF-8 compact JSON array sorted by id, followed by LF; columns id, canonical_url, official_url (nullable)",
        "public_replay": {
            "first": replay_first,
            "second": replay_second,
            "identity": identity_summary(first["rows"]),
            "pages_at_offsets": first["offsets"],
            "sqlite_tables_match_public_interface": all(
                x["sqlite_pairs_match"] for x in (first, second, frozen)
            ),
            "integrity_checks": [x["integrity"] for x in (first, second, frozen)],
            "replay_same": first["rows"] == second["rows"],
        },
        "freeze": {
            "read_equals_all_records": frozen["rows"] == first["rows"],
            "files_before": before,
            "files_after": after,
            "public_files_unchanged": before == after,
            **frozen_write,
        },
        "web_observation_inventory": audit,
        "boards": boards,
        "deadlines": deadlines,
        "platforms": {"core": worker_call("platform", tree, database)},
        "local_guest_inventory": local_lab(),
    }
    if args.sdk_python:
        sdk = str(args.sdk_python.absolute())
        report["platforms"]["sdk"] = worker_call("platform", tree, database, python=sdk)
        report["mcp_sdk_stdio"] = worker_call("tools", tree, database, python=sdk)
    else:
        report["mcp_sdk_stdio"] = {"status": "NOT_ATTEMPTED"}
    if args.tests:
        report["unit_tests"] = {"core": worker_call("suite", tree, database)}
        if args.sdk_python:
            report["unit_tests"]["sdk"] = worker_call("suite", tree, database, python=sdk)
    if args.probe_network:
        probe_script = tree / "scripts/verify_environment.py"
        command = [
            sys.executable,
            str(probe_script),
            "--source",
            str(field / "snu/source.json"),
            "--strict",
        ]
        if args.sdk_python and b"--sdk-python" in check(
            [sys.executable, str(probe_script), "--help"], root=tree
        ):
            command.extend(["--sdk-python", str(args.sdk_python.absolute())])
        report["network"] = json.loads(check(command, root=tree, allowed=(0, 1, 2), timeout=50))
    else:
        report["network"] = {"status": "NOT_ATTEMPTED"}
    return report, first["rows"]


def local_gates(report):
    replay, freeze = report["public_replay"], report["freeze"]
    inventory = report["web_observation_inventory"]
    differences = report.get("identity_difference")
    confirmed = report["boards"]["confirmation"]
    fixed = report["deadlines"]["independent_school_fieldwork"]
    sdk = report.get("unit_tests", {}).get("sdk")
    core = report.get("unit_tests", {}).get("core")
    observed_sources = report.get("measured_sources", {})

    def verdict(check):
        return "PASSED" if check else "FAILED"

    return {
        "sources_unchanged_during_measurement": verdict(
            observed_sources.get("before")
            and observed_sources["before"] == observed_sources.get("after")
        ),
        "identity_all_218": verdict(
            differences is not None
            and not any(differences.values())
            and replay["identity"]["rows"] == 218
            and replay["identity"]["id_tab_canonical_lf_sha256"]
            == "95d591a202f47514676c342a0904b262b93d08509ffd2d9f228a8010e58a22a8"
            and replay["identity"]["id_canonical_official_sha256"]
            == "509062fa7faf1417cf1d7c84f65cc3ac97891812a210ac0f5c999dc43fa1f2af"
        ),
        "replay_and_freeze": verdict(
            replay["replay_same"]
            and replay["sqlite_tables_match_public_interface"]
            and all(v == "ok" for v in replay["integrity_checks"])
            and freeze["read_equals_all_records"]
            and freeze["public_files_unchanged"]
            and freeze["write_denied_with"] == "FROZEN"
        ),
        "verified_web_inventory": verdict(
            inventory["directory_candidates"] == 161
            and inventory["unique_notice_urls_with_title_and_publication_date"] == 112
            and replay["first"]["boards_with_details"] == 22
        ),
        "historical_school_rule_regression": verdict(
            confirmed["acquisition"]["preregistered_universities"] == 4
            and confirmed["scores"]["universities_passing_holdout"] >= 1
            and confirmed["scores"]["validated_rules_micro_including_unsupported"]["hits"] >= 17
            and confirmed["scores"]["validated_rules_micro_including_unsupported"]["precision"] == 1
        ),
        "school_deadlines": verdict(
            fixed["correct_among_supplied_for_applicable"]["percent"] == 100
            and fixed["correct_among_all_applicable"]["denominator"] == 25
            and fixed["correct_among_all_applicable"]["numerator"] >= 20
            and fixed["incorrect_single_on_nonfixed"]["numerator"] == 0
        ),
        "public_stdio_seven_legacy_tools": report["mcp_sdk_stdio"]["status"],
        "core_tests": verdict(core["successful"] and core["passed"] >= 172)
        if core
        else "NOT_ATTEMPTED",
        "sdk_tests": verdict(sdk["successful"] and sdk["passed"] >= 175)
        if sdk
        else "NOT_ATTEMPTED",
    }


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--tag", action="store_true", help="Materialize and measure Git v0.2.0rc1")
    ap.add_argument(
        "--tree", type=Path, default=ROOT, help="Candidate tree (also works without Git)"
    )
    ap.add_argument("--sdk-python", type=Path, help="Interpreter with project MCP SDK installed")
    ap.add_argument(
        "--probe-network",
        action="store_true",
        help="Actually attempt allowlisted SNU HTTPS and loopback REST",
    )
    ap.add_argument(
        "--tests",
        action="store_true",
        help="Run the whole discovered suite with each selected interpreter",
    )
    ap.add_argument(
        "--write-reference",
        action="store_true",
        help="Write new reference rows from the pinned tag",
    )
    ap.add_argument("--output", type=Path)
    ap.add_argument(
        "--strict-local",
        action="store_true",
        help="Require all baseline compatibility gates, including full SDK tests",
    )
    ap.add_argument(
        "--worker",
        choices=("records", "freeze-write", "suite", "platform", "tools"),
        help=argparse.SUPPRESS,
    )
    ap.add_argument("--db", type=Path, help=argparse.SUPPRESS)
    args = ap.parse_args()
    if args.worker:
        print(json.dumps(collect_worker(args.worker, args.tree, args.db), ensure_ascii=False))
        return
    with tempfile.TemporaryDirectory(prefix="chiron-compatibility-") as working:
        tmp = Path(working)
        tree = pinned_tree(tmp) if args.tag else args.tree.resolve()
        before = source_fingerprints(tree)
        report, rows = compare(tree, tmp, args)
        report["measured_sources"] = {"before": before, "after": source_fingerprints(tree)}
    if args.write_reference:
        if not args.tag or len(rows) != 218:
            raise ValueError("Reference rows may only come from the expected pinned snapshot")
        if FROZEN_IDENTITIES.exists() and read_json(FROZEN_IDENTITIES) != rows:
            raise ValueError("Refusing to replace a different historical identity manifest")
        if not FROZEN_IDENTITIES.exists():
            dump(FROZEN_IDENTITIES, rows)
    if FROZEN_IDENTITIES.exists():
        report["identity_difference"] = difference(read_json(FROZEN_IDENTITIES), rows)
    report["local_gates"] = local_gates(report)
    if args.output:
        dump(args.output, report)
    else:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    if args.strict_local and any(value != "PASSED" for value in report["local_gates"].values()):
        raise SystemExit(1)


if __name__ == "__main__":
    main()

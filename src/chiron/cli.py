import argparse
import asyncio
import json
import logging
import os
import sqlite3
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from . import __version__, collection_admin
from .collectors.factory import board_hosts, discover
from .collectors.network import Page, PublicHTTPS
from .collectors.runtime import develop_rule, repair_rule, run_collection
from .collectors.university import candidates
from .core import ChironError, Source
from .platform_runtime import data_directory
from .service import Chiron
from .skill_registry import read_registry


def _read_json(path: Path, limit: int = 4_000_000):
    return collection_admin.read_json(path, limit)


def _page(url: str, path: Path | None, fetcher: PublicHTTPS | None = None) -> Page:
    if path is None:
        return fetcher.get(url)
    if path.stat().st_size > 1_000_000:
        raise ChironError("INPUT_TOO_LARGE", "HTML snapshot exceeds the local size allowance")
    return Page(url, path.read_text(encoding="utf-8"))


def _source(path: Path) -> Source:
    return Source(**_read_json(path, 32_768))


def _token() -> str:
    token_file = os.environ.get("CHIRON_TOKEN_FILE")
    return (
        Path(token_file).expanduser().read_text(encoding="utf-8-sig").strip()
        if token_file
        else (os.environ.get("CHIRON_TOKEN", ""))
    )


def _frozen() -> bool:
    return os.environ.get("CHIRON_FREEZE") == "1"


def _ensure_mutable() -> None:
    if _frozen():
        raise ChironError("FROZEN", "Public collection changes are disabled in freeze mode")


class SnapshotFetcher:
    def __init__(self, target: Page):
        self.target = target

    def get(self, url: str) -> Page:
        if url != self.target.url:
            raise ChironError("MISSING_SNAPSHOT", "No captured page is available for this URL")
        return self.target


def parser() -> argparse.ArgumentParser:
    root = argparse.ArgumentParser(prog="chiron-core", description="PROJECT CHIRON")
    root.add_argument("--version", action="version", version=__version__)
    root.add_argument(
        "--data-dir", type=Path, help="Shared data directory; overrides CHIRON_DATA_DIR"
    )
    commands = root.add_subparsers(dest="command", required=True)

    from .copilot_cli import register as register_copilot

    register_copilot(commands)
    diagnose = commands.add_parser("doctor")
    diagnose.add_argument(
        "--json", action="store_true", help="Write a machine-readable UTF-8 report"
    )
    diagnose.add_argument(
        "--probe", action="store_true", help="Open and reconnect to the local public MCP server"
    )
    diagnose.add_argument("--data-dir", type=Path, default=argparse.SUPPRESS)
    diagnose.add_argument(
        "--probe-legacy",
        action="store_true",
        help="Read registries from configured legacy stdio commands",
    )
    commands.add_parser(
        "builder-contract", help="Describe the versioned public operations for adapters"
    )
    commands.add_parser(
        "builder-preflight", help="Rehearse the public builder contract over local MCP"
    )
    call = commands.add_parser(
        "builder-call", help="Call a public operation from a local JSON request"
    )
    call.add_argument("request", type=Path)
    sample = commands.add_parser("init-sample")
    sample.add_argument("--data-dir", type=Path, default=argparse.SUPPRESS)
    commands.add_parser(
        "refresh-public", help="Fetch one official university board into the public DB"
    )
    commands.add_parser("ops-status", help="Read aggregate collection and DB readiness")
    snapshot = commands.add_parser("ops-backup", help="Verify a consistent copy in a new directory")
    snapshot.add_argument("destination", type=Path)
    snapshot.add_argument(
        "--include-personal", action="store_true", help="Also copy existing Career Memory"
    )
    for command in (
        "demo",
        "demo-collection",
        "coverage",
        "account-new",
        "profile",
        "export",
        "rest",
        "mcp",
        "recommend",
        "delete-account",
    ):
        item = commands.add_parser(command)
        if command == "account-new":
            item.add_argument(
                "--token-file", type=Path, help="Write the credential to a new owner-only file"
            )
        elif command == "rest":
            item.add_argument(
                "--port", type=int, choices=range(1024, 65536), metavar="PORT", default=8787
            )
        elif command == "mcp":
            item.add_argument("--personal", action="store_true")
            item.add_argument("--collection", action="store_true")
        elif command == "recommend":
            item.add_argument("--limit", type=int, default=15)
            item.add_argument(
                "--mode", choices=("ranked", "semantic", "eligibility"), default="ranked"
            )
            item.add_argument("--category", default="")
            item.add_argument("--keyword", default="")
            item.add_argument("--after-id", default="")
            item.add_argument(
                "--use-owner-context",
                action="store_true",
                help="Use confirmed private eligibility details for this local ranking",
            )
        elif command == "delete-account":
            item.add_argument("--confirm", required=True, action="store_true")

    search = commands.add_parser("search")
    search.add_argument("--keyword", default="")
    search.add_argument("--category", default="")
    search.add_argument("--source-id", default="")
    search.add_argument("--limit", type=int, default=25)
    search.add_argument("--offset", type=int, default=0)
    search.add_argument("--mode", choices=("all", "scholarship"), default="all")
    search.add_argument("--title-match", choices=("literal", "hangul_spacing"), default="literal")
    search.add_argument("--closing-by", help="Last included KST date in YYYY-MM-DD")
    detail = commands.add_parser("opportunity")
    detail.add_argument("opportunity_id")
    detail.add_argument("--history", action="store_true")

    review = commands.add_parser(
        "apply-eligibility-proposal", help="Store a corroborated public rule"
    )
    review.add_argument("opportunity_id")
    review.add_argument("proposal", type=Path)
    review.add_argument("--confirm", required=True, action="store_true")

    commands.add_parser("local-init", help="Prepare a local owner without an online account")
    grant = commands.add_parser("local-client-grant")
    grant.add_argument("client_id")
    grant.add_argument("permission", choices=("read_only", "read_write"))
    grant.add_argument("--token-file", type=Path, required=True)
    copilot_access = commands.add_parser(
        "local-copilot-access", help="Set an existing local client’s application preparation scope"
    )
    copilot_access.add_argument("client_id")
    copilot_access.add_argument("scope", choices=("off", "prepare", "writing"))
    qualification_access = commands.add_parser(
        "local-qualification-access", help="등록한 로컬 클라이언트의 자격 기록 권한을 설정합니다."
    )
    qualification_access.add_argument("client_id")
    qualification_access.add_argument("scope", choices=("off", "read", "write"))
    revoke = commands.add_parser("local-client-revoke")
    revoke.add_argument("client_id")
    commands.add_parser(
        "local-export", help="Write named portable views to a new private directory"
    )
    verify = commands.add_parser("local-verify")
    verify.add_argument("bundle", type=Path)
    local_profile = commands.add_parser("local-apply-profile")
    local_profile.add_argument("input", type=Path)
    local_profile.add_argument("--confirm", action="store_true", required=True)
    local_state = commands.add_parser("local-apply-state")
    local_state.add_argument("bundle", type=Path)
    local_state.add_argument("--confirm", action="store_true", required=True)
    local_client = commands.add_parser("local-client-config")
    local_client.add_argument(
        "client_id", choices=("codex", "claude", "claude-desktop", "gemini", "antigravity")
    )
    local_client.add_argument("--token-file", type=Path, required=True)
    commands.add_parser(
        "local-migrate", help="Back up and migrate a previous Career Memory schema"
    ).add_argument("destination", type=Path)
    commands.add_parser("local-verify-backup").add_argument("bundle", type=Path)
    restore = commands.add_parser("local-restore-backup")
    restore.add_argument("bundle", type=Path)
    restore.add_argument("destination", type=Path)

    for command in ("put-profile", "put-experience", "put-event", "prepare"):
        item = commands.add_parser(command)
        item.add_argument("input", type=Path)
        if command in {"put-profile", "put-experience", "put-event"}:
            item.add_argument("--expected-version", type=int)
        if command == "put-experience":
            item.add_argument("--experience-id")
        if command in {"put-event", "prepare"}:
            item.add_argument("opportunity_id")

    deletion = commands.add_parser("delete-experience")
    deletion.add_argument("experience_id")
    deletion.add_argument("--confirm", required=True, action="store_true")
    commands.add_parser("application").add_argument("opportunity_id")
    mark = commands.add_parser("mark")
    mark.add_argument("opportunity_id")
    mark.add_argument("status")
    mark.add_argument("--confirm", action="store_true")
    mark.add_argument("--expected-version", type=int)
    approval = commands.add_parser("approve-draft")
    approval.add_argument("opportunity_id")
    approval.add_argument("draft_id")
    approval.add_argument("--confirm", required=True, action="store_true")

    intake = commands.add_parser("import-legacy")
    intake.add_argument("provider", choices=("inha", "radar"))
    intake.add_argument("snapshot", type=Path)
    intake.add_argument("--live-snapshot", action="store_true")
    bridge = commands.add_parser("sync-legacy")
    bridge.add_argument("provider", choices=("inha", "radar"))
    bridge.add_argument("--checkout", type=Path)
    bridge.add_argument("--python", type=Path)
    bridge.add_argument(
        "--command",
        dest="legacy_command",
        type=Path,
        help="Absolute path of a trusted local stdio executable",
    )
    bridge.add_argument("--source", action="append", default=[])
    bridge.add_argument("--limit", type=int, default=50)
    bridge.add_argument("--details", type=int, default=0)
    bridge.add_argument("--registry-only", action="store_true")

    discovery = commands.add_parser("board-discover")
    discovery.add_argument("source", type=Path)
    discovery.add_argument("homepage")
    paths = discovery.add_mutually_exclusive_group(required=True)
    paths.add_argument("--html", type=Path)
    paths.add_argument("--live", action="store_true")
    for command in ("board-develop", "board-repair"):
        board = commands.add_parser(command)
        board.add_argument("source", type=Path)
        board.add_argument("--holdout-url", required=True)
        board.add_argument("--labels", type=Path, required=True)
        variants = board.add_mutually_exclusive_group(required=True)
        variants.add_argument("--training-html", type=Path)
        variants.add_argument("--live", action="store_true")
        board.add_argument("--holdout-html", type=Path)
        board.add_argument("--from-live-capture", action="store_true")
    auto = commands.add_parser("board-auto")
    auto.add_argument("source", type=Path)
    auto.add_argument("--holdout-url")
    auto.add_argument("--labels", type=Path)
    auto.add_argument("--repair", action="store_true")
    auto_inputs = auto.add_mutually_exclusive_group(required=True)
    auto_inputs.add_argument("--bundle", type=Path)
    auto_inputs.add_argument("--live", action="store_true")
    auto.add_argument("--from-live-capture", action="store_true")
    activation = commands.add_parser("board-activate")
    activation.add_argument("source_id")
    activation.add_argument("rule_version")
    activation.add_argument("--approve", required=True, action="store_true")
    board_collect = commands.add_parser("board-collect")
    board_collect.add_argument("source_id")
    variant = board_collect.add_mutually_exclusive_group(required=True)
    variant.add_argument("--html", type=Path)
    variant.add_argument("--bundle", type=Path)
    variant.add_argument("--live", action="store_true")
    board_collect.add_argument("--from-live-capture", action="store_true")
    board_collect.add_argument("--pages", type=int, default=1)
    board_collect.add_argument("--details", type=int)
    board_collect.add_argument("--attachments", type=int)

    registry = commands.add_parser("skills")
    registry.add_argument("registry", type=Path)
    registry.add_argument("--module")
    university = commands.add_parser("universities")
    university.add_argument("csv", type=Path)
    university.add_argument("--encoding", choices=("utf-8-sig", "cp949"), default="utf-8-sig")
    collection_admin.add_commands(commands)
    return root


def _public(chiron: Chiron, options) -> dict | None:
    command = options.command
    if command == "coverage":
        return chiron.public.coverage()
    if command == "search":
        return chiron.search_opportunities(
            keyword=options.keyword,
            source_id=options.source_id,
            category=options.category,
            limit=options.limit,
            offset=options.offset,
            mode=options.mode,
            closing_by=options.closing_by,
            title_match=options.title_match,
        )
    if command == "apply-eligibility-proposal":
        _ensure_mutable()
        return chiron.public.apply_eligibility_proposal(
            options.opportunity_id, _read_json(options.proposal, 128_000)
        )
    if command == "opportunity":
        return chiron.public.get(options.opportunity_id, history=options.history)
    if command in {"board-develop", "board-repair"}:
        source = _source(options.source)
        expected = _read_json(options.labels, 65536)
        if options.live == bool(options.holdout_html) or (
            options.live and options.from_live_capture
        ):
            raise ValueError("Use either live HTML or two captured input files")
        fetcher = PublicHTTPS(board_hosts(source)) if options.live else None
        training = _page(source.listing_url, options.training_html, fetcher)
        holdout = _page(options.holdout_url, options.holdout_html, fetcher)
        mode = (
            "live"
            if options.live
            else ("live_snapshot" if options.from_live_capture else "fixture")
        )
        operation = repair_rule if command == "board-repair" else develop_rule
        return operation(
            chiron.public, source, training, holdout, expected, mode=mode, frozen=_frozen()
        )
    if command == "board-auto":
        from .collectors.discovery import auto_develop

        source = _source(options.source)
        mode = collection_admin.input_mode(options)
        fetcher = (
            PublicHTTPS(board_hosts(source))
            if options.live
            else collection_admin.Capture.open(options.bundle)
        )
        return auto_develop(
            chiron.public,
            source,
            fetcher,
            holdout_url=options.holdout_url,
            expected=_read_json(options.labels, 65536) if options.labels else None,
            mode=mode,
            frozen=_frozen(),
            repair=options.repair,
        )
    if command == "board-activate":
        return chiron.public.activate_rule(
            options.source_id, options.rule_version, frozen=_frozen()
        )
    if command == "board-collect":
        _ensure_mutable()
        source = chiron.public.source(options.source_id)
        active = chiron.public.rule(source.id)
        if active["lifecycle_state"] == "DEGRADED":
            raise ChironError("RULE_DEGRADED", "Repair the degraded rule before collection")
        mode = collection_admin.input_mode(options)
        if mode != "fixture" and active["report"].get("mode") not in {"live", "live_snapshot"}:
            raise ChironError(
                "RULE_UNVALIDATED",
                "Collection from real pages requires a rule checked on real pages",
            )
        config = active["config"]
        if options.live:
            fetcher = PublicHTTPS(board_hosts(source))
        elif options.bundle:
            fetcher = collection_admin.Capture.open(options.bundle)
        else:
            fetcher = SnapshotFetcher(_page(source.listing_url, options.html))
        details = options.details if options.details is not None else (0 if options.html else 3)
        scan, report = run_collection(
            source,
            config,
            fetcher,
            max_pages=options.pages,
            max_details=details,
            max_attachments=options.attachments,
            mode=mode,
        )
        return {"scans": chiron.public.apply([scan]), "diagnostics": report}
    return None


def _personal(chiron: Chiron, options) -> dict:
    memory = chiron.memory
    command = options.command
    if command == "account-new":
        return memory.create_account(options.token_file)
    if command == "local-init":
        target = chiron.data_dir / "local-owner.token"
        if (
            target.is_symlink()
            or target.is_junction()
            or (target.exists() and not target.is_file())
        ):
            raise ChironError("LOCAL_PATH", "Owner credential must be a regular file")
        if target.is_file():
            if memory.local_access(target.read_text(encoding="ascii").strip()) != "owner":
                raise ChironError("ACCESS_DENIED", "Existing file does not authorize the owner")
            return {"credential_file": str(target), "state": "existing"}
        memory.create_account(target, only_if_empty=True)
        return {"credential_file": str(target), "state": "created"}
    if command == "local-client-config":
        from .local_memory import client_config

        return client_config(memory, options.client_id, options.token_file)
    token = _token()
    if command == "copilot":
        from .copilot_cli import execute as execute_copilot

        return execute_copilot(chiron, token, options)
    if command == "profile":
        return memory.read(token)
    if command == "export":
        return memory.export(token)
    if command == "local-client-grant":
        return memory.grant_client(token, options.client_id, options.permission, options.token_file)
    if command == "local-qualification-access":
        from .qualification_access import set_qualification_access

        return set_qualification_access(memory, token, options.client_id, options.scope)
    if command == "local-copilot-access":
        from .copilot_access import set_client_access

        return set_client_access(memory, token, options.client_id, options.scope)
    if command == "local-client-revoke":
        return memory.revoke_client(token, options.client_id)
    if command == "local-export":
        from .local_memory import export_local_files

        return export_local_files(memory, token)
    if command == "local-apply-profile":
        from .local_memory import apply_profile_file

        return apply_profile_file(memory, token, options.input, confirmed=options.confirm)
    if command == "local-apply-state":
        from .local_memory import apply_work_state_files

        return apply_work_state_files(memory, token, options.bundle, confirmed=options.confirm)
    if command == "delete-account":
        return memory.delete_account(token)
    if command == "put-profile":
        return memory.put_profile(token, _read_json(options.input, 32768), options.expected_version)
    if command == "put-experience":
        return memory.put_experience(
            token,
            _read_json(options.input, 32768),
            key=options.experience_id,
            expected_version=options.expected_version,
        )
    if command == "delete-experience":
        return memory.delete_experience(token, options.experience_id)
    if command == "recommend":
        return chiron.recommendations(
            token,
            options.limit,
            mode=options.mode,
            category=options.category,
            keyword=options.keyword,
            after_id=options.after_id,
            use_owner_context=options.use_owner_context,
        )
    if command == "application":
        return chiron.application(token, options.opportunity_id)
    if command == "mark":
        return chiron.mark_application(
            token,
            options.opportunity_id,
            options.status,
            confirmed=options.confirm,
            expected_version=options.expected_version,
        )
    if command == "put-event":
        return chiron.put_event(
            token,
            options.opportunity_id,
            _read_json(options.input, 32768),
            expected_version=options.expected_version,
        )
    if command == "prepare":
        return chiron.prepare(token, options.opportunity_id, **_read_json(options.input, 32768))
    if command == "approve-draft":
        return chiron.approve_draft(token, options.opportunity_id, options.draft_id)
    raise ValueError("Unknown command")


def execute(options) -> dict | list | None:
    command = options.command
    if command in {"local-verify-backup", "local-restore-backup"}:
        from .operations import restore_backup, verify_backup

        return (
            verify_backup(options.bundle)
            if command == "local-verify-backup"
            else restore_backup(options.bundle, options.destination)
        )
    if command == "local-verify":
        from .local_memory import verify_local_files

        return verify_local_files(options.bundle)
    if command == "builder-preflight":
        from .integrations.builder_check import preflight

        return preflight()
    if command == "demo":
        from .demo import run

        with TemporaryDirectory(prefix="chiron-demo-") as location:
            return run(Path(location))
    if command == "demo-collection":
        from .engine_demo import run

        with TemporaryDirectory(prefix="chiron-collection-demo-") as location:
            return run(Path(location))
    if command == "skills":
        return read_registry(options.registry, options.module)
    if command == "universities":
        return candidates(options.csv, encoding=options.encoding)
    if command == "board-discover":
        source = _source(options.source)
        hosts = board_hosts(source)
        fetcher = PublicHTTPS(hosts) if options.live else None
        return discover(_page(options.homepage, options.html, fetcher), hosts)
    location = data_directory(options.data_dir)
    if command in {"builder-contract", "builder-call"}:
        from .integrations.builder import BuilderAdapter

        adapter = BuilderAdapter(location)
        if command == "builder-contract":
            return adapter.contract()
        return adapter.call(_read_json(options.request, 131072))
    if command == "refresh-public":
        from .collectors.public_refresh import refresh_public

        return refresh_public(location)
    if command == "ops-status":
        from .operations import status_report

        return status_report(location)
    if command == "ops-backup":
        from .operations import backup

        return backup(location, options.destination, include_personal=options.include_personal)
    if command == "local-migrate":
        from .operations import migrate_personal

        return migrate_personal(location, options.destination)
    if command == "doctor":
        from .diagnostics import doctor

        return doctor(location, probe=options.probe, probe_legacy=options.probe_legacy)
    if command == "init-sample":
        _ensure_mutable()
        from .sample import initialize

        return initialize(location)
    if command in {"import-legacy", "sync-legacy"}:
        _ensure_mutable()
        if command == "sync-legacy":
            from .integrations.legacy_client import snapshot

            payload = asyncio.run(
                snapshot(
                    options.provider,
                    options.checkout,
                    options.python,
                    options.source,
                    limit=options.limit,
                    details=options.details,
                    registry_only=options.registry_only,
                    command=options.legacy_command,
                )
            )
            mode = "live"
        else:
            payload = _read_json(options.snapshot)
            mode = "live_snapshot" if options.live_snapshot else "fixture"
        return Chiron(location).ingest(options.provider, payload, mode=mode)
    chiron = Chiron(location)
    if command in collection_admin.COMMANDS:
        return collection_admin.execute(chiron.public, options)
    if command == "rest":
        from .integrations.rest import serve

        serve(chiron, options.port)
        return None
    if command == "mcp":
        from .integrations.mcp_server import create_mcp

        create_mcp(
            chiron, _token() if options.personal else None, collection=options.collection
        ).run(transport="stdio")
        return None
    result = _public(chiron, options)
    return _personal(chiron, options) if result is None else result


def main(argv: list[str] | None = None) -> int:
    options = parser().parse_args(argv)
    if os.environ.get("CHIRON_LOG_SCANS") == "1":
        logging.basicConfig(level=logging.INFO, format="%(name)s %(message)s")
    try:
        result = execute(options)
    except ChironError as error:
        print(json.dumps({"error": error.code, "message": str(error)}), file=sys.stderr)
        return 1
    except (OSError, ValueError, TypeError, KeyError, sqlite3.Error):
        print(
            '{"error":"INPUT_OR_ENVIRONMENT","message":"Check parameters, input files and runtime access"}',
            file=sys.stderr,
        )
        return 1
    except KeyboardInterrupt:
        return 130
    if result is not None:
        if options.command == "doctor" and not options.json:
            from .diagnostics import render

            output = render(result)
        else:
            output = json.dumps(result, ensure_ascii=False, indent=2)
        # UTF-8 output also works when a Windows client reads a redirected pipe.
        if hasattr(sys.stdout, "buffer"):
            sys.stdout.buffer.write((output + "\n").encode("utf-8"))
            sys.stdout.buffer.flush()
        else:
            print(output)
    if options.command == "refresh-public":
        return 0 if result["ok"] else 1
    if options.command in {"ops-status", "local-verify"}:
        return 0 if result["ready" if options.command == "ops-status" else "ok"] else 1
    return 1 if options.command == "doctor" and not result["ok"] else 0


def mcp_main() -> int:
    args = argparse.ArgumentParser(prog="chiron-mcp")
    args.add_argument("--version", action="version", version=__version__)
    args.add_argument("--data-dir", type=Path)
    args.add_argument("--personal", action="store_true")
    mode = args.add_mutually_exclusive_group()
    mode.add_argument("--collection", action="store_true", help="Full public tool set (default)")
    mode.add_argument("--basic", action="store_true", help="Use the three v0.1 public tools")
    options = args.parse_args()
    return main(
        [
            "--data-dir",
            str(data_directory(options.data_dir)),
            "mcp",
            *(["--collection"] if not options.basic else []),
            *(["--personal"] if options.personal else []),
        ]
    )


if __name__ == "__main__":
    raise SystemExit(main())

"""Probe CHIRON's real HTTPS, SQLite, MCP stdio and loopback REST using public data only."""

import argparse
import asyncio
import hashlib
import http.client
import importlib.util
import json
import os
import subprocess
import sys
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from time import monotonic
from urllib.parse import urlsplit
from wsgiref.simple_server import make_server

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from chiron.collectors.factory import board_hosts  # noqa: E402
from chiron.collectors.network import PublicHTTPS, validate_destination  # noqa: E402
from chiron.collectors.runtime import run_collection  # noqa: E402
from chiron.core import ChironError, Source, canonical_url  # noqa: E402
from chiron.integrations.rest import QuietRequestHandler, create_app  # noqa: E402
from chiron.service import Chiron  # noqa: E402


class ObservedHTTPS(PublicHTTPS):
    """Observe genuine transport results. Requests and policy enforcement use PublicHTTPS."""

    def __init__(self, source, **limits):
        super().__init__(board_hosts(source), **limits)
        self.listing_url = source.listing_url
        self.stage = "listing"
        self.listing_media_type = None
        self.events = []
        self.decisions = []

    def get(self, url):
        self.stage = (
            "listing" if canonical_url(url) == canonical_url(self.listing_url) else "detail"
        )
        page = super().get(url)
        if self.stage == "listing":
            self.listing_media_type = page.media_type
        return page

    def get_document(self, url):
        self.stage = "attachment"
        return super().get_document(url)

    def _request(self, url, delay):
        start = monotonic()
        stage = "robots" if urlsplit(url).path == "/robots.txt" else self.stage
        event = {
            "stage": stage,
            "host": urlsplit(url).hostname,
            "resource_sha256": hashlib.sha256(url.encode()).hexdigest(),
        }
        try:
            status, headers, body = super()._request(url, delay)
        except ChironError as exc:
            event["code"] = exc.code
            raise
        else:
            event.update(http_status=status, bytes_read=len(body))
            return status, headers, body
        finally:
            event["elapsed_ms"] = round((monotonic() - start) * 1000, 2)
            self.events.append(event)

    def _policy(self, url):
        try:
            allowed, delay = super()._policy(url)
        except ChironError as exc:
            self.decisions.append(
                {
                    "stage": self.stage,
                    "code": exc.code,
                    "cause": getattr(exc.__cause__, "code", None),
                }
            )
            raise
        self.decisions.append({"stage": self.stage, "allowed": allowed})
        return allowed, delay


def transport_stages(events, decisions):
    reached_http = any("http_status" in event for event in events)
    codes = {event.get("code") for event in events}
    dns = (
        "PASSED"
        if reached_http or "TLS_ERROR" in codes
        else ("FAILED" if "DNS_ERROR" in codes else "UNVERIFIED")
    )
    tls = "PASSED" if reached_http else ("FAILED" if "TLS_ERROR" in codes else "NOT_VERIFIED")
    policy = "NOT_ATTEMPTED"
    if decisions:
        policy = (
            "PASSED"
            if decisions[0].get("allowed")
            else (decisions[0].get("code") or "ROBOTS_DISALLOWED")
        )
    return {
        "dns": {"status": dns},
        "tls": {"status": tls},
        "robots": {"status": policy, "resource_decisions": decisions},
    }


def loopback(location=None, notice_id=None):
    if location is None:
        with TemporaryDirectory(prefix="chiron-port-probe-") as temp:
            return loopback(Path(temp), notice_id)
    paths = [("/health", "health"), ("/v1/opportunities?limit=1", "search")]
    if notice_id:
        paths.append((f"/v1/opportunities/{notice_id}", "live_detail_id"))
    replies = {}
    try:
        with make_server(
            "127.0.0.1", 0, create_app(Chiron(location)), handler_class=QuietRequestHandler
        ) as server:
            thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.1}, daemon=True)
            thread.start()
            try:
                for path, operation in paths:
                    with closing(
                        http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=4)
                    ) as client:
                        client.request("GET", path)
                        reply = client.getresponse()
                        body = reply.read(4_000_001)
                        if len(body) > 4_000_000:
                            return {
                                "status": "FAILED",
                                "reason": "RESPONSE_SIZE",
                                "requests": replies,
                            }
                        payload = json.loads(body)
                    ok = {
                        "health": payload.get("status") == "ok",
                        "search": isinstance(payload.get("items"), list),
                        "live_detail_id": bool(notice_id and payload.get("id") == notice_id),
                    }[operation]
                    replies[operation] = {
                        "http_status": reply.status,
                        "matched": reply.status == 200 and ok,
                    }
            finally:
                server.shutdown()
                thread.join(3)
    except OSError as exc:
        return {
            "status": "BLOCKED",
            "type": type(exc).__name__,
            "errno": exc.errno,
            "requests": replies,
        }
    except (ValueError, http.client.HTTPException) as exc:
        return {"status": "FAILED", "type": type(exc).__name__, "requests": replies}
    return {
        "status": "PASSED" if all(r["matched"] for r in replies.values()) else "FAILED",
        "requests": replies,
    }


async def mcp_lookup(location, row_id):
    if importlib.util.find_spec("mcp") is None:
        return {"status": "NOT_ATTEMPTED", "reason": "MCP_SDK_UNAVAILABLE"}
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    runner = StdioServerParameters(
        command=sys.executable,
        args=[
            "-B",
            str(ROOT / "run_chiron.py"),
            "--data-dir",
            str(location),
            "mcp",
            "--collection",
        ],
        cwd=ROOT,
        env={"CHIRON_FREEZE": "1", "PYTHONDONTWRITEBYTECODE": "1"},
    )
    async with (
        asyncio.timeout(16),
        stdio_client(runner) as (rx, tx),
        ClientSession(rx, tx) as client,
    ):
        init = await client.initialize()
        output = await client.call_tool("get_opportunity", {"opportunity_id": row_id})
        value = output.structuredContent or {}
        matched = not output.isError and value.get("id") == row_id
        return {
            "status": "PASSED" if matched else "FAILED",
            "tool": "get_opportunity",
            "same_live_sqlite_id": matched,
            "protocol": init.protocolVersion,
        }


def probe_mcp(location, row_id, python):
    if not row_id:
        return {"status": "NOT_ATTEMPTED", "reason": "NO_LIVE_DETAIL_ROW"}
    command = [
        str(python or sys.executable),
        "-I",
        "-B",
        str(Path(__file__).resolve()),
        "--mcp-probe-id",
        row_id,
        "--probe-db",
        str(location),
    ]
    try:
        child = subprocess.run(command, cwd=ROOT, capture_output=True, timeout=25, check=False)
        if child.returncode:
            return {
                "status": "FAILED",
                "reason": "MCP_PROCESS_ERROR",
                "return_code": child.returncode,
            }
        return json.loads(child.stdout)
    except (OSError, subprocess.TimeoutExpired, ValueError) as exc:
        return {"status": "FAILED", "reason": type(exc).__name__}


def registered_rule(source, requested):
    path = requested or ROOT / "benchmarks/fieldwork/snu_validated_rule.json"
    if not path.is_file():
        if requested:
            raise ValueError("The requested validation report is missing")
        return None
    raw = json.loads(path.read_text(encoding="utf-8-sig"))
    if Source(**raw["source"]) != source:
        if requested:
            raise ValueError("The validation report belongs to a different source or trust scope")
        return None
    rule = raw["rule"]
    report = rule["report"]
    if (
        rule["source_id"] != source.id
        or report.get("passed") is not True
        or report.get("mode") not in {"live_snapshot", "live"}
    ):
        raise ValueError("A previously validated public source rule is required")
    return rule


def live_probe(location, source, rule, sdk_python=None):
    fetcher = ObservedHTTPS(source, seconds=30, requests=8)
    stages = {}
    row_id = None
    media = None
    error = None
    cause = None
    if rule:
        scan, result = run_collection(
            source,
            rule["config"],
            fetcher,
            max_pages=1,
            max_details=1,
            max_attachments=1,
            retries=0,
            mode="live",
        )
        failure = (result["failures"] or [{}])[0]
        error, cause = failure.get("code"), failure.get("cause")
        stages["listing"] = {
            "status": "PASSED" if scan.listing_parsed else "UNVERIFIED",
            "pages": scan.pages_scanned,
            "rows": len(scan.records),
        }
        stages["detail"] = {
            "status": "PASSED" if scan.details_checked else "UNVERIFIED",
            "attempted": result["details_attempted"],
            "parsed": scan.details_checked,
        }
        att = result["attachments_attempted"]
        stages["attachment"] = {
            "status": "PASSED"
            if result["attachments_parsed"]
            else ("UNVERIFIED" if att else "NOT_ATTEMPTED"),
            "discovered": result["attachments_discovered"],
            "attempted": att,
            "parsed": result["attachments_parsed"],
        }
        service = Chiron(location)
        service.public.apply([scan])
        # Only the same record whose live detail was actually parsed qualifies for the following stages.
        checked = {canonical_url(url) for url in result["detail_ok_urls"]}
        for record in scan.records:
            if (
                canonical_url(record.url) in checked
                and service.public.get(record.key)["id"] == record.key
            ):
                row_id = record.key
                break
        with service.public.db.transaction() as connection:
            stored = connection.execute("SELECT COUNT(*) FROM opportunities").fetchone()[0]
        stages["sqlite"] = {
            "status": "PASSED" if row_id else "NO_LIVE_DETAIL_ROW",
            "stored_list_rows": stored,
            "detail_row_id": row_id,
            "scan_status": str(scan.status),
        }
        stages["collection"] = {
            "mode": scan.mode,
            "scope": scan.window,
            "failures": result["failures"],
            "end_reason": result["end_reason"],
        }
    else:
        try:
            page = fetcher.get(source.listing_url)
            media = page.media_type
        except ChironError as exc:
            error, cause = exc.code, getattr(exc.__cause__, "code", None)
        stages["listing"] = {"status": "FETCHED_UNPARSED" if media else "UNVERIFIED"}
        for key in ("detail", "attachment", "sqlite"):
            stages[key] = {"status": "NOT_ATTEMPTED", "reason": "NO_VALIDATED_RULE"}
    stages.update(transport_stages(fetcher.events, fetcher.decisions))
    stages["mcp_stdio"] = probe_mcp(location, row_id, sdk_python)
    wire = any(e["stage"] == "listing" and e.get("http_status") == 200 for e in fetcher.events)
    result = {
        "status": "PASSED"
        if stages["listing"]["status"] in {"PASSED", "FETCHED_UNPARSED"}
        else "UNVERIFIED",
        "source_id": source.id,
        "listing_url": source.listing_url,
        "mode": "live",
        "requests": fetcher.request_limit - fetcher.remaining,
        "listing_http_200_received": wire,
        "rule_version": rule["version"] if rule else None,
        "stages": stages,
        "events": fetcher.events,
    }
    if error:
        result.update(failure=error, cause=cause)
    if fetcher.listing_media_type:
        result["media_type"] = fetcher.listing_media_type
    return result, row_id


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, help="Operator-approved public Source JSON")
    parser.add_argument(
        "--rule", type=Path, help="Previously validated public rule report for the same source"
    )
    parser.add_argument(
        "--sdk-python", type=Path, help="Local interpreter for the optional real MCP query"
    )
    parser.add_argument(
        "--strict", action="store_true", help="Require the local REST socket and live listing"
    )
    parser.add_argument(
        "--strict-chain",
        action="store_true",
        help="Additionally require an actual detail, attachment, SQLite record and successful MCP lookup",
    )
    parser.add_argument(
        "--output", type=Path, help="Write the same public measurements to a JSON file"
    )
    parser.add_argument("--mcp-probe-id", help=argparse.SUPPRESS)
    parser.add_argument("--probe-db", type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.mcp_probe_id:
        print(json.dumps(asyncio.run(mcp_lookup(args.probe_db, args.mcp_probe_id))))
        return 0
    if args.rule and not args.source:
        parser.error("--rule requires --source")
    with TemporaryDirectory(prefix="chiron-live-probe-") as temp:
        location = Path(temp)
        row_id = None
        direct = {"status": "NOT_ATTEMPTED"}
        if os.environ.get("CHIRON_FREEZE") == "1":
            report = {
                "rest_loopback": {"status": "NOT_ATTEMPTED", "reason": "FROZEN"},
                "direct_https": {"status": "NOT_ATTEMPTED", "reason": "FROZEN"},
            }
        else:
            if args.source:
                config = json.loads(args.source.read_text(encoding="utf-8-sig"))
                source = Source(**config.get("source", config))
                if not source.enabled:
                    parser.error("The registered source is disabled")
                try:
                    validate_destination(source.listing_url, board_hosts(source))
                except ChironError:
                    parser.error("The registered listing URL fails the public network policy")
                direct, row_id = live_probe(
                    location, source, registered_rule(source, args.rule), args.sdk_python
                )
            report = {"rest_loopback": loopback(location, row_id), "direct_https": direct}
    success = all(check["status"] == "PASSED" for check in report.values())
    checked_at = datetime.now(UTC).isoformat(timespec="seconds")
    for section in report.values():
        section["checked_at_utc"] = checked_at
    text = json.dumps(report, ensure_ascii=False, indent=2)
    if args.output:
        args.output.write_text(text + "\n", encoding="utf-8")
    print(text)
    if args.strict_chain:
        required = (
            "dns",
            "robots",
            "tls",
            "listing",
            "detail",
            "attachment",
            "sqlite",
            "mcp_stdio",
        )
        return int(
            not (success and all(direct["stages"][key]["status"] == "PASSED" for key in required))
        )
    return int(args.strict and not success)


if __name__ == "__main__":
    raise SystemExit(main())

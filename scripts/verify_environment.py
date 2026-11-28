"""Probe the real installed transport and loopback listener using public data only."""

import argparse
import http.client
import json
import sys
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from wsgiref.simple_server import make_server

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from chiron.collectors.factory import board_hosts  # noqa: E402
from chiron.collectors.network import PublicHTTPS  # noqa: E402
from chiron.core import ChironError, Source  # noqa: E402
from chiron.integrations.rest import QuietRequestHandler, create_app  # noqa: E402
from chiron.service import Chiron  # noqa: E402


def loopback():
    with TemporaryDirectory(prefix="chiron-port-probe-") as path:
        app = create_app(Chiron(Path(path)))
        try:
            with make_server("127.0.0.1", 0, app, handler_class=QuietRequestHandler) as server:
                server.timeout = 4
                thread = Thread(target=server.handle_request, daemon=True)
                thread.start()
                with closing(
                    http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=3)
                ) as client:
                    client.request("GET", "/health")
                    reply = client.getresponse()
                    payload = json.loads(reply.read(4096))
                thread.join(5)
                return {
                    "status": "PASSED"
                    if reply.status == 200 and payload.get("status") == "ok"
                    else "FAILED"
                }
        except OSError as exc:
            return {"status": "BLOCKED", "type": type(exc).__name__, "errno": exc.errno}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", type=Path, help="Operator-approved public Source JSON")
    parser.add_argument("--strict", action="store_true")
    args = parser.parse_args()
    report = {"rest_loopback": loopback(), "direct_https": {"status": "NOT_ATTEMPTED"}}
    if args.source:
        config = json.loads(args.source.read_text(encoding="utf-8-sig"))
        source = Source(**config.get("source", config))
        fetcher = PublicHTTPS(board_hosts(source), seconds=15, requests=5)
        try:
            page = fetcher.get(source.listing_url)
            report["direct_https"] = {
                "status": "PASSED",
                "source_id": source.id,
                "media_type": page.media_type,
            }
        except ChironError as exc:
            report["direct_https"] = {
                "status": "UNVERIFIED",
                "source_id": source.id,
                "failure": exc.code,
                "cause": getattr(exc.__cause__, "code", None),
            }
        report["direct_https"]["requests"] = fetcher.request_limit - fetcher.remaining
    print(json.dumps(report, indent=2))
    return int(args.strict and any(row["status"] != "PASSED" for row in report.values()))


if __name__ == "__main__":
    raise SystemExit(main())

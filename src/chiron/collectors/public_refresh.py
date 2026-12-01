"""Opt-in first collection from a reviewed public board. No Career Memory is opened."""

import json
import os

from ..core import ChironError, Health, Source
from ..opportunities import OpportunityStore
from .factory import board_hosts
from .network import PublicHTTPS
from .runtime import run_collection

BOARD = Source(
    "snu-sees-notices",
    "서울대학교 지구환경과학부 공지",
    "university",
    "https://sees.snu.ac.kr/community/notice?page=0",
    "board-rule",
    "snu",
    True,
)
# This listing signature was checked on separate official pages; no article text is shipped.
REVIEWED_RULE = {
    "format": "html",
    "rule": {
        "host": "sees.snu.ac.kr",
        "prefix": "/community/notice",
        "query_key": "bbsidx",
        "suffix": None,
    },
}


def _settings(connection):
    row = connection.execute("SELECT config FROM sources WHERE id=?", (BOARD.id,)).fetchone()
    source = Source(**json.loads(row[0])) if row else BOARD
    if not source.enabled:
        raise ChironError("SOURCE_DISABLED", "The registered board is disabled")
    if source.collection_scope() != BOARD.collection_scope() or source.adapter != BOARD.adapter:
        raise ChironError(
            "RULE_SCOPE_CHANGED", "Review the existing source configuration before collection"
        )
    rule = connection.execute(
        "SELECT r.version, r.config, r.report, "
        "(SELECT state FROM rule_events WHERE source_id=r.source_id AND version=r.version "
        "ORDER BY id DESC LIMIT 1) AS lifecycle FROM active_rules a JOIN rules r USING(source_id,version) "
        "WHERE a.source_id=?",
        (BOARD.id,),
    ).fetchone()
    if rule is not None:
        if rule["lifecycle"] != "ACTIVE" or json.loads(rule["report"]).get("mode") not in {
            "live",
            "live_snapshot",
        }:
            raise ChironError("RULE_UNVALIDATED", "Review the active rule before collection")
        return source, json.loads(rule["config"]), rule["version"]
    if connection.execute(
        "SELECT 1 FROM rule_events WHERE source_id=? LIMIT 1", (BOARD.id,)
    ).fetchone():
        raise ChironError(
            "RULE_UNVALIDATED", "Review and activate the local rule before collection"
        )
    return source, REVIEWED_RULE, "bundled-snu-listing"


def refresh_public(directory):
    if os.environ.get("CHIRON_FREEZE") == "1":
        raise ChironError("FROZEN", "Public collection changes are disabled in freeze mode")
    store = OpportunityStore(directory)
    with store.db.transaction() as connection:
        settings = _settings(connection)
    source, config, version = settings
    fetcher = PublicHTTPS(board_hosts(source), seconds=45, requests=8)
    scan, report = run_collection(
        source,
        config,
        fetcher,
        max_pages=1,
        max_details=3,
        max_attachments=0,
        retries=0,
        select_details=lambda rows, limit: sorted(rows, key=lambda row: "장학" not in row.title)[
            :limit
        ],
    )
    with store.db.transaction(write=True) as connection:
        if _settings(connection) != settings:
            raise ChironError(
                "VERSION_CONFLICT", "The board configuration changed during collection"
            )
        (saved,) = store.apply_in_transaction(connection, [scan])
    return {
        "ok": bool(
            report["pages_parsed"]
            and not report["failures"]
            and (scan.records or scan.status == Health.EMPTY_VERIFIED)
        ),
        "source_id": source.id,
        "listing_url": source.listing_url,
        "rule_version": version,
        "transport": "direct_https",
        "run_id": saved["run_id"],
        "observed_at": scan.observed_at,
        "status": scan.status,
        "records_observed": len(scan.records),
        "diagnostics": report,
    }

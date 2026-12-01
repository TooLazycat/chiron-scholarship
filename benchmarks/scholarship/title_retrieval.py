"""Compare local title retrieval on the dated 218-notice development snapshot."""

import argparse
import hashlib
import inspect
import json
import math
import platform
import re
import sqlite3
import statistics
import sys
import tempfile
import time
import unicodedata
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

# Preselected user terms, including whitespace variants, short words and negative queries.
QUERIES = (
    "장학",
    "장학금",
    "국가 장학금",
    "근로 장학생",
    "생활비 지원",
    "교내 근로",
    "학자금 지원",
    "현장 실습",
    "공모전",
    "인턴십",
    "청년 지원",
    "등록금",
    "지원 자격",
    "현장실습",
)
TITLE_QUERIES = {
    "literal": "SELECT id FROM titles WHERE instr(lower(title),lower(?))>0 ORDER BY id",
    "normalized": "SELECT id FROM titles WHERE instr(normalized,?)>0 ORDER BY id",
    "unicode61_prefix_bm25": "SELECT titles.id FROM idx JOIN titles ON titles.rowid=idx.rowid WHERE idx MATCH ? ORDER BY bm25(idx), titles.id",
    "trigram_phrase_bm25": "SELECT titles.id FROM idx JOIN titles ON titles.rowid=idx.rowid WHERE idx MATCH ? ORDER BY bm25(idx), titles.id",
}


def normalized(text):
    # Collapse spacing only between Hangul syllables. Keep punctuation and token boundaries elsewhere.
    return re.sub(r"(?<=[가-힣])\s+(?=[가-힣])", "", unicodedata.normalize("NFC", text).casefold())


def argument(method, query):
    if method == "normalized":
        return normalized(query)
    if method == "unicode61_prefix_bm25":
        return " AND ".join('"' + word.replace('"', '""') + '"*' for word in query.split())
    if method == "trigram_phrase_bm25":
        return '"' + query.replace('"', '""') + '"'
    return query


def size(db):
    return (
        db.execute("PRAGMA page_count").fetchone()[0] * db.execute("PRAGMA page_size").fetchone()[0]
    )


def measure(path, method, rows, reps):
    with closing(sqlite3.connect(path)) as db:
        db.execute("CREATE TABLE titles(id TEXT PRIMARY KEY,title TEXT NOT NULL)")
        db.executemany("INSERT INTO titles VALUES(?,?)", rows)
        db.commit()
        base = size(db)
        begin = time.perf_counter_ns()
        if method == "normalized":
            db.execute("ALTER TABLE titles ADD COLUMN normalized TEXT")
            db.executemany(
                "UPDATE titles SET normalized=? WHERE id=?",
                ((normalized(title), key) for key, title in rows),
            )
        elif method in ("trigram_phrase_bm25", "unicode61_prefix_bm25"):
            tokenizer = "trigram" if method == "trigram_phrase_bm25" else "unicode61"
            try:
                db.execute(
                    f"CREATE VIRTUAL TABLE idx USING fts5(title, content='titles', content_rowid='rowid', tokenize='{tokenizer}')"
                )
            except sqlite3.OperationalError as error:
                return {"status": "UNSUPPORTED", "sqlite_error": str(error)}
            db.execute("INSERT INTO idx(idx) VALUES('rebuild')")
        db.commit()
        setup_ms = (time.perf_counter_ns() - begin) / 1e6
        output = {}
        elapsed = []
        for query in QUERIES:
            args = (argument(method, query),)
            statement = TITLE_QUERIES[method]
            expected = [key for (key,) in db.execute(statement, args)]
            for _ in range(reps):
                t = time.perf_counter_ns()
                observed = [key for (key,) in db.execute(statement, args)]
                elapsed.append((time.perf_counter_ns() - t) / 1e6)
                if observed != expected:
                    raise RuntimeError("Non-repeatable ordered lookup")
            output[query] = {"count": len(expected), "ids": expected}
        return {
            "status": "PASSED",
            "sqlite_database_bytes": size(db),
            "extra_bytes_over_title_table": size(db) - base,
            "setup_ms": round(setup_ms, 3),
            "warm_p50_ms": round(statistics.median(elapsed), 4),
            "warm_p95_ms": round(sorted(elapsed)[math.ceil(len(elapsed) * 0.95) - 1], 4),
            "queries": output,
        }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--engine-root", type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument("--repetitions", type=int, default=20)
    args = parser.parse_args()
    if not 1 <= args.repetitions <= 1000:
        parser.error("repetitions must be 1–1000")
    sys.path.insert(0, str(args.engine_root.resolve() / "src"))
    from chiron.opportunities import OpportunityStore
    from chiron.sample import SAMPLE_IDENTITY, initialize

    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp)
        seed = initialize(path / "snapshot")
        if (seed["stored_unique_opportunities"], seed["identity_sha256"]) != SAMPLE_IDENTITY:
            raise RuntimeError("Historical QA snapshot required")
        store = OpportunityStore(path / "snapshot", read_only=True)
        rows = []
        for offset in range(0, SAMPLE_IDENTITY[0], 100):
            rows.extend(
                (row["id"], row["title"])
                for row in store.search(limit=100, offset=offset, include_coverage=False)["items"]
            )
        rows.sort()
        methods = {
            method: measure(path / (method + ".db"), method, rows, args.repetitions)
            for method in TITLE_QUERIES
        }

        def api_results(method, options):
            actual = {}
            for query in QUERIES:
                results = []
                offset = 0
                while offset is not None:
                    page = store.search(
                        keyword=query, limit=100, offset=offset, include_coverage=False, **options
                    )
                    results.extend(row["id"] for row in page["items"])
                    offset = page["next_offset"]
                projection = methods[method]["queries"][query]["ids"]
                actual[query] = {
                    "ids": results,
                    "count": len(results),
                    "same_set_as_projection": set(results) == set(projection),
                }
            return actual

        actual = api_results("literal", {})
        supports_spacing = "title_match" in inspect.signature(store.search).parameters
        normalized_api = (
            api_results("normalized", {"title_match": "hangul_spacing"})
            if supports_spacing
            else None
        )
        print(
            json.dumps(
                {
                    "schema": "chiron.title-retrieval/1",
                    "observed_at": datetime.now(UTC).isoformat(),
                    "python": platform.python_version(),
                    "sqlite": sqlite3.sqlite_version,
                    "platform": platform.system() + " " + platform.machine(),
                    "snapshot_count": len(rows),
                    "snapshot_identity_sha256": seed["identity_sha256"],
                    "id_title_projection_sha256": hashlib.sha256(
                        json.dumps(rows, ensure_ascii=False, separators=(",", ":")).encode()
                    ).hexdigest(),
                    "fields": ["id", "title"],
                    "query_count": len(QUERIES),
                    "repetitions_per_query": args.repetitions,
                    "measurement_scope": "local warm SQL lookup and ID materialization on same title projection; excludes hydration, network and model inference",
                    "index_bytes_scope": "allocated SQLite pages, excluding common raw ID/title table; normalized uses materialized text with a full scan",
                    "metrics": {
                        "human_relevance_labels": None,
                        "precision": None,
                        "recall": None,
                        "ndcg": None,
                        "model_calls": 0,
                        "external_calls": 0,
                        "external_cost": 0,
                    },
                    "production_literal_api": actual,
                    "production_hangul_spacing_api": normalized_api,
                    "measured_methods": methods,
                },
                ensure_ascii=False,
                indent=2,
            )
        )


if __name__ == "__main__":
    main()

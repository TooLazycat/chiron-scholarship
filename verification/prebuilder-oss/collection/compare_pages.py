"""Replay three previously unseen full official HTML captures in an isolated process.

Files official-{0,1,2}.html correspond to the three URLs below. The report records
their hashes. Page contents can change on the public site.
"""

import argparse
import hashlib
import json
import re
import resource
import statistics
import sys
import time
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

# Isolated Python omits the script directory. Import the adjacent local benchmark.
sys.path.insert(0, str(Path(__file__).resolve().parent))
from compare import installation, patch_reader  # noqa: E402

BASE = "https://sees.snu.ac.kr/community/notice"
IDS = ("18568", "19069")
URLS = [BASE + "?page=4", *(f"{BASE}?bbsidx={i}&md=v&page=4" for i in IDS)]
TITLES = (
    "2026학년도 자연과학대학 학부생연구인턴십(하반기,유형2) 모집 안내",
    "기후에너지환경부 주최 2026 재생에너지의날 기념 AI숏폼 공모전 안내",
)
# Whitespace alone is ignored. No label is passed to the candidate extractor.
FACTS = (
    ("2026.9.4(금)마감", "재학생(2~4학년)"),
    ("9.28.18:00까지", "재생에너지,대한민국을켜다"),
)
DUE = ("2026-09-04", "2026-09-28")


def run(args):
    sys.path.insert(0, str(args.source_root.resolve() / "src"))
    from chiron.collectors.extraction import extract_detail
    from chiron.collectors.factory import Rule, _record, parse
    from chiron.collectors.network import Page
    from chiron.core import Source

    pkg = args.backend
    check = None if pkg == "CHIRON" else installation(pkg)
    if check and check["status"] != "LOCALLY_VERIFIED":
        raise ValueError(check)
    if pkg == "trafilatura":
        import trafilatura

    raw = [(args.captures / f"official-{i}.html").read_bytes() for i in range(3)]
    source = Source("snu", "서울대", "university", URLS[0], "board-rule", "snu", True)
    rule = Rule("sees.snu.ac.kr", "/community/notice", query_key="bbsidx")
    hosts = frozenset({rule.host})
    with patch_reader("CHIRON" if pkg == "trafilatura" else pkg):
        found, following = parse(Page(URLS[0], raw[0].decode()), rule, hosts)
    selected = {
        parse_qs(urlsplit(u).query)["bbsidx"][0]: (u, title)
        for u, title in found.items()
        if "bbsidx" in parse_qs(urlsplit(u).query)
    }
    records = [_record(source, rule, u, title) for u, title in zip(URLS[1:], TITLES, strict=True)]

    def detail(index, body_index):
        body = raw[body_index + 1]
        mime = "text/html"
        if pkg == "trafilatura":
            # Preserve the first extracted body line as-is for CHIRON's own title gate.
            # Never substitute the expected label or the known article title.
            extracted = trafilatura.extract(body, include_comments=False, include_tables=True) or ""
            body = extracted.encode()
            mime = "text/plain"
        result = extract_detail(records[index], body, source=source, content_type=mime)
        text = "".join(block.text for block in result.document.blocks) if result.document else ""
        if pkg == "trafilatura":
            text = body.decode()
        text = re.sub(r"\s+", "", text)
        due = result.record.evidence.get("deadline_at")
        return {
            "same_notice": result.identity_confirmed,
            "parsed": result.parsed,
            "warnings": list(result.warnings),
            "retained_labelled_spans": [fact in text for fact in FACTS[index]],
            "labelled_deadline_extracted": bool(due and due.value.startswith(DUE[index])),
            "reported_deadline": due.value if due else None,
            "source_hash_preserved": bool(
                result.document
                and result.document.content_sha256
                == hashlib.sha256(raw[body_index + 1]).hexdigest()
            ),
        }

    correct = [detail(i, i) for i in range(2)]
    swapped = [detail(i, 1 - i) for i in range(2)]
    times = []
    for _ in range(10):
        started = time.perf_counter_ns()
        for index in range(2):
            detail(index, index)
        times.append((time.perf_counter_ns() - started) / 1e6)
    return {
        "package": check,
        "candidate": pkg,
        "input_sha256": {
            url: hashlib.sha256(s).hexdigest() for url, s in zip(URLS, raw, strict=True)
        },
        "listing_rows": len(found),
        "labelled_listing_matches": [
            selected.get(i, (None, None))[1] == t for i, t in zip(IDS, TITLES, strict=True)
        ],
        "page_five_discovered": following == BASE + "?page=5",
        "candidate_purpose": "detail extraction" if pkg == "trafilatura" else "list parsing",
        "positive_details": correct,
        "swapped_notice_accepted": [x["same_notice"] for x in swapped],
        "warm_two_detail_median_ms": statistics.median(times),
        "warm_trials": len(times),
        "peak_process_rss_mib": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        / (1024**2 if sys.platform == "darwin" else 1024),
        "network_requests": 0,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--backend", choices=["CHIRON", "Scrapy", "scrapling", "lxml", "trafilatura"], required=True
    )
    parser.add_argument("--source-root", type=Path, required=True)
    parser.add_argument("--captures", type=Path, required=True)
    print(json.dumps(run(parser.parse_args()), indent=2))

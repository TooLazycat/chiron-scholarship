"""Replay independent official board links against two isolated CHIRON code versions."""

import argparse
import hashlib
import html
import json
import subprocess
import sys
from dataclasses import asdict
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

FOLDER = Path(__file__).resolve().parent
ROOT = FOLDER.parents[1]
CORPUS = FOLDER.parent / "fieldwork" / "board_holdouts.json"
RESULT = FOLDER / "board_rule_results.json"
INPUT_SHA = "cd6b944719a298230ed896e500885249bff854e647f90d1392c320d3116ee2f6"
BASE_COMMIT = "27aa957c3fc72259424b7bd8857b1ee42805f950"
BASE_FILE_HASHES = {
    "core.py": "17cbfc396f7e30eef305a9846b6933f4bbb55cdd3cc764eafd8ed0b6ad847ef6",
    "collectors/network.py": "b3f3e631441cb31723f316285fa49f55a1c77c5c8b4a3fea98b6edecc7b24f3b",
    "collectors/factory.py": "584d880e0c109791183b0d14b78574384bfb90c922cccaaf7e3edf2e5947c2c5",
}
# These only establish identities in the independent count of repeats between pages.
# Neither the factory nor its runtime receives this information.
LIST_CONTEXT = {"article.offset", "articlelimit", "board_page", "page", "mode"}


def sha(data):
    return hashlib.sha256(data).hexdigest()


def json_bytes(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()


def url_key(url, *, item=False):
    parts = urlsplit(url)
    query = parse_qsl(parts.query, keep_blank_values=True)
    if item:
        query = [(k, v) for k, v in query if k.casefold() not in LIST_CONTEXT]
    return urlunsplit(parts._replace(query=urlencode(sorted(query)), fragment=""))


def normalized(title):
    return " ".join(title.split())


def page_html(snapshot):
    """Mix actual non-post links with actual rows. Order within each category is preserved."""
    rows, other = snapshot["posts"], snapshot["other_links"]
    insertions = {j * len(rows) // len(other): link for j, link in enumerate(other)}
    if len(insertions) != len(other):
        raise ValueError("Too many other links to interleave into this panel")
    anchors = []
    for i, row in enumerate(rows):
        for link in [insertions[i], row] if i in insertions else [row]:
            href = html.escape(link["url"], quote=True)
            anchors.append(f'<a href="{href}">{html.escape(link["title"])}</a>')
    return "<main>\n" + "\n".join(anchors) + "\n</main>"


def expected_rows(snapshot):
    labels = {url_key(r["url"]): normalized(r["title"]) for r in snapshot["posts"]}
    if len(labels) != len(snapshot["posts"]):
        raise ValueError("Separate rows with duplicate URLs require adjudication")
    return labels


def measure(found, labels):
    hits = sum(found.get(url) == title for url, title in labels.items())
    return counts(hits, len(found), len(labels))


def missing(found, labels):
    return sorted(url for url, title in labels.items() if found.get(url) != title)


def counts(hits, returned, expected):
    return {
        "hits": hits,
        "returned": returned,
        "expected": expected,
        "precision": round(hits / returned, 6) if returned else None,
        "recall": round(hits / expected, 6) if expected else None,
    }


def load_corpus(path, expected_hash):
    raw = path.read_bytes()
    if expected_hash and sha(raw) != expected_hash:
        raise ValueError("Board capture differs from the requested independent corpus")
    return json.loads(raw)


def novel_rows(board):
    known = {url_key(row["url"], item=True) for row in board["train"]["posts"]}
    return {
        url_key(row["url"]): normalized(row["title"])
        for row in board["holdout"]["posts"]
        if url_key(row["url"], item=True) not in known
    }


def board_inventory(board):
    data = {}
    for side in ("train", "holdout"):
        snapshot = board[side]
        posts = snapshot["posts"]
        data[side] = {
            "url": snapshot["url"],
            "displayed_posts": len(posts),
            "other_links": len(snapshot["other_links"]),
            "marked_pinned": sum(row["pinned"] for row in posts),
            "separate_title_corroborations": sum(row["detail_title_checked"] for row in posts),
            "projected_sha256": sha(page_html(snapshot).encode()),
            "labels_sha256": sha(json_bytes(expected_rows(snapshot))),
        }
    novel = novel_rows(board)
    repeated = len(board["holdout"]["posts"]) - len(novel)
    return {
        "school": board["school"],
        "board_scope": board["scope"],
        "pages": data,
        "holdout_new_publication_ids": len(novel),
        "holdout_repeated_publication_ids": repeated,
        "holdout_link_in_training_projection": any(
            url_key(row["url"]) == url_key(board["holdout"]["url"])
            for row in board["train"]["other_links"]
        ),
    }


def acquisition(corpus):
    observed = {board["school"] for board in corpus["boards"]}
    if len(observed) != len(corpus["boards"]):
        raise ValueError("Panel expects one board pair per university")
    result = {"observed_board_pairs": len(observed), "preregistered_universities": None}
    if "unobserved" in corpus:
        failed = corpus["unobserved"]
        names = {row["school"] for row in failed}
        if observed & names or len(names) != len(failed):
            raise ValueError("A preregistered university has conflicting observation outcomes")
        requested = observed | names
        if "selection" in corpus:
            planned = {row["school"] for row in corpus["selection"]}
            if planned != requested or len(requested) != corpus["requested_universities"]:
                raise ValueError("Results do not account for all originally selected universities")
            result["selection_locked_at"] = corpus["selection_locked_at"]
        result.update(preregistered_universities=len(requested), unobserved=failed)
    return result


def worker(tree, engine, corpus):
    package = tree / "src" / "chiron"
    modules = list(BASE_FILE_HASHES)
    if engine == "v020":
        modules.extend(("collectors/formats.py", "collectors/runtime.py"))
    fingerprints = {path: sha((package / path).read_bytes()) for path in modules}
    if engine == "v010" and fingerprints != BASE_FILE_HASHES:
        raise ValueError("The v0.1 baseline modules do not match the pinned revision")
    sys.path.insert(0, str(package.parent))
    from chiron import __version__
    from chiron.collectors import factory
    from chiron.collectors.network import Page
    from chiron.core import ChironError, Source

    if engine == "v020":
        from chiron.collectors.formats import _listing, _proposals
        from chiron.collectors.runtime import develop_rule, run_collection
    else:
        develop_rule = factory.develop

    class FrozenRegistry:
        def rule(self, source_id):
            raise ChironError("NOT_FOUND", "No active rules in the replay registry")

    class RecordedPages:
        def __init__(self, pages):
            self.pages = {url_key(p.url): p for p in pages}
            self.calls = []

        def get(self, address):
            self.calls.append(url_key(address))
            try:
                return self.pages[self.calls[-1]]
            except KeyError:
                raise ChironError("UNOBSERVED_REPLAY_URL", "Outside the captured pages") from None

    def first_prediction(page, config, hosts):
        try:
            if engine == "v020":
                batch = _listing(page, config, hosts)
                rows = batch.rows
            else:
                rows, _ = factory.parse(page, factory.Rule(**config), hosts)
        except ChironError as exc:
            return {}, exc.code
        return {url_key(url): normalized(title) for url, title in rows.items()}, None

    boards = []
    for index, board in enumerate(corpus["boards"], 1):
        source = Source(
            f"board-{index}",
            board["school"],
            "university",
            board["train"]["url"],
            "board-benchmark",
            f"school-{index}",
            True,
        )
        hosts = factory.board_hosts(source)
        train, holdout = [
            Page(board[side]["url"], page_html(board[side])) for side in ("train", "holdout")
        ]
        original_labels = {r["url"]: r["title"] for r in board["holdout"]["posts"]}
        labels = expected_rows(board["holdout"])
        # Generate the first proposal before revealing the held-out page or its labels.
        if engine == "v020":
            proposed = _proposals(train, hosts)
        else:
            proposed = [asdict(rule) for rule in factory.propose(train, hosts)]
        proposal_error = "NO_RULE_CANDIDATE"
        try:
            development = develop_rule(
                FrozenRegistry(),
                source,
                train,
                holdout,
                original_labels,
                mode="fixture",
                frozen=True,
            )
        except ChironError as exc:
            attempts = []
            proposal_error = exc.code
        else:
            attempts = development["attempts"]
        approved = next((entry for entry in attempts if entry["passed"]), None)
        predicted, error = {}, "NO_RULE_CANDIDATE"
        train_found = {}
        if proposed:
            first = proposed[0]
            predicted, error = first_prediction(holdout, first, hosts)
            train_found, _ = first_prediction(train, first, hosts)
        novel = novel_rows(board)
        item_hits = sum(predicted.get(url) == title for url, title in novel.items())
        training_labels = expected_rows(board["train"])
        pinned = {
            url_key(r["url"]): normalized(r["title"])
            for r in board["holdout"]["posts"]
            if r["pinned"]
        }
        reason = proposal_error
        if approved:
            reason = "VALIDATED"
        elif attempts:
            reason = attempts[-1].get("code", "HOLDOUT_MISMATCH")
        details = {
            "training_first_proposal": measure(train_found, training_labels),
            "holdout_first_proposal": measure(predicted, labels),
            "first_proposal_rule": proposed[0] if proposed else None,
            "holdout_first_proposal_error": error,
            "novel_holdout_first_proposal": {"hits": item_hits, "expected": len(novel)},
            "pinned_holdout_first_proposal": {
                "hits": len(pinned) - len(missing(predicted, pinned)),
                "expected": len(pinned),
            },
            "proposal_misses_on_training": missing(train_found, training_labels)
            if proposed
            else [],
            "proposal_misses_on_holdout": missing(predicted, labels) if proposed else [],
            "validated": bool(approved),
            "diagnosis": reason,
            "validation_attempts": [
                {
                    key: entry[key]
                    for key in (
                        "version",
                        "rule",
                        "passed",
                        "code",
                        "expected",
                        "returned",
                        "precision_hits",
                        "novel_holdout_rows",
                    )
                    if key in entry
                }
                for entry in attempts
            ],
            "validated_candidate": None,
            "walk": {"attempted": False, "reason": "NO_VALIDATED_RULE", "novel_hits": 0},
        }
        if approved:
            fields = ("version", "rule", "training_sha256", "holdout_sha256", "labels_sha256")
            details["validated_candidate"] = {
                "activated": False,
                **{key: approved[key] for key in fields if key in approved},
            }
            transport = RecordedPages([train, holdout])
            if engine == "v020":
                scan, stages = run_collection(
                    source,
                    approved["rule"],
                    transport,
                    max_pages=2,
                    max_details=0,
                    retries=0,
                    mode="fixture",
                )
                stop = stages["end_reason"]
            else:
                scan = factory.collect(
                    source, factory.Rule(**approved["rule"]), transport, max_pages=2, mode="fixture"
                )
                stop = scan.failure_code or "STOPPED_WITHOUT_MORE_PAGES"
            walked = {url_key(row.url): normalized(row.title) for row in scan.records}
            reached = url_key(holdout.url) in transport.calls
            details["walk"] = {
                "attempted": True,
                "requests": transport.calls,
                "pages_parsed": scan.pages_scanned,
                "reached_holdout": reached,
                "status": str(scan.status),
                "end_reason": stop,
                "novel_hits": sum(walked.get(url) == title for url, title in novel.items())
                if reached
                else 0,
            }
        boards.append(details)
    return {
        "package_version": __version__,
        "pinned_commit": BASE_COMMIT if engine == "v010" else None,
        "engine_module_sha256": fingerprints,
        "schools": boards,
    }


def merged(engine, raw_boards):
    schools = engine["schools"]
    if len(schools) != len(raw_boards):
        raise ValueError("Stored baseline does not cover every school")
    accepted = [
        next(attempt for attempt in row["validation_attempts"] if attempt["passed"])
        for row in schools
        if row["validated"]
    ]
    walkable = [r["walk"] for r in schools if r["walk"]["attempted"]]
    metrics = [row["holdout_first_proposal"] for row in schools]
    scores = counts(*(sum(m[key] for m in metrics) for key in ("hits", "returned", "expected")))
    accepted_hits = sum(row["precision_hits"] for row in accepted)
    accepted_returns = sum(row["returned"] for row in accepted)
    engine["summary"] = {
        "universities": len(schools),
        "universities_passing_holdout": len(accepted),
        "first_proposal_micro": scores,
        "validated_rules_micro_including_unsupported": counts(
            accepted_hits, accepted_returns, scores["expected"]
        ),
        "holdout_rows_on_validated_boards": sum(row["expected"] for row in accepted),
        "novel_publications_on_holdouts": sum(len(novel_rows(b)) for b in raw_boards),
        "walk_attempted": len(walkable),
        "walk_reached_holdout": sum(w["reached_holdout"] for w in walkable),
        "walk_reached_correct_novel_publications": sum(w["novel_hits"] for w in walkable),
    }
    return engine


def subprocess_worker(engine, source, input_path, input_hash):
    command = [
        sys.executable,
        "-I",
        str(Path(__file__).resolve()),
        "--worker",
        engine,
        "--source",
        str(source.resolve()),
        "--input",
        str(input_path.resolve()),
        "--input-sha",
        input_hash,
    ]
    return json.loads(subprocess.check_output(command, encoding="utf-8"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", type=Path, help="Source tree at CHIRON 27aa957")
    parser.add_argument("--input", type=Path, default=CORPUS, help="Independent board-pair capture")
    parser.add_argument("--input-sha", help="Expected SHA-256 for a new frozen capture")
    parser.add_argument(
        "--baseline-report",
        type=Path,
        help="Reuse the v0.1 output from a comparison of this exact capture",
    )
    parser.add_argument(
        "--stage",
        choices=("replay", "after_diagnosis", "independent_confirmation"),
        default="replay",
    )
    parser.add_argument("--output", type=Path, help="Write full comparison JSON to this path")
    parser.add_argument("--worker", choices=("v010", "v020"), help=argparse.SUPPRESS)
    parser.add_argument("--source", type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args()
    input_hash = args.input_sha or (
        INPUT_SHA if args.input.resolve() == CORPUS else sha(args.input.read_bytes())
    )
    corpus = load_corpus(args.input, input_hash)
    if args.worker:
        print(json.dumps(worker(args.source, args.worker, corpus), ensure_ascii=False))
        return
    boards = corpus["boards"]
    inventory = [board_inventory(board) for board in boards]
    if args.baseline:
        old = subprocess_worker("v010", args.baseline, args.input, input_hash)
    else:
        baseline_report = args.baseline_report or RESULT
        frozen = json.loads(baseline_report.read_text(encoding="utf-8"))
        if frozen["corpus_sha256"] != input_hash or frozen["inventory"] != inventory:
            raise ValueError("Captured baseline saw a different anchor reconstruction")
        old = frozen["engines"]["v010"]
        if old["engine_module_sha256"] != BASE_FILE_HASHES:
            raise ValueError("Stored output does not identify the pinned v0.1 engines")
    report = {
        "schema_version": 1,
        "observed_at": corpus["checked_at"],
        "corpus_sha256": input_hash,
        "assessment_stage": args.stage,
        "mode": "ordered_rendered_anchor_projection_with_recorded_nonpost_links",
        "human_reviewed": corpus["human_reviewed"],
        "activated_rules": 0,
        "runtime_network_requests": 0,
        "runtime_llm_calls": 0,
        "runtime_paid_api_krw": 0,
        "acquisition": acquisition(corpus),
        "inventory": inventory,
        "engines": {
            "v010": merged(old, boards),
            "v020": merged(subprocess_worker("v020", ROOT, args.input, input_hash), boards),
        },
    }
    if args.output:
        args.output.write_text(
            json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
    else:
        print(json.dumps({key: r["summary"] for key, r in report["engines"].items()}, indent=2))


if __name__ == "__main__":
    main()

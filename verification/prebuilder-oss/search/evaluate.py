"""Compare a fixed public-title panel and an untouched four-notice transfer panel."""

import argparse
import hashlib
import json
import math
import os
import platform
import sqlite3
import statistics
import subprocess
import sys
import tarfile
import tempfile
import time
import zipfile
from contextlib import closing
from datetime import UTC, datetime
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

ROOT = Path(__file__).resolve().parents[3]
BASE = "13a8d814a75d58b34c5c038f580eb86c543a6747"
MUTABLE_MODULES = ("matching", "service", "semantic_retrieval")
MODES = (
    "overlap_031",
    "fts5_words",
    "kiwi_fts5",
    "fts5_korean",
    "python_korean_bm25",
    "local_context",
    "numpy_lsa",
    "fusion",
    "personal_semantic",
    "personal_ranked_031",
)
TRANSFER_QUERIES = (
    ("연재 장학금", "scholarship", ["19216"]),
    ("말레이시아 버디", "education", ["19208"]),
    ("수강 신청", "education", ["19046"]),
    ("리포트 지도", "education", ["19137"]),
    ("우주 발사체", "education", []),
)
STAMP = "2026-11-28T12:00:00+00:00"


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


class Headline(HTMLParser):
    def __init__(self):
        super().__init__()
        self.link = None
        self.rows = {}

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            values = parse_qs(urlsplit(dict(attrs)["href"]).query).get("bbsidx", [])
            self.link = next(iter(values), None)

    def handle_data(self, data):
        if self.link:
            self.rows[self.link] = self.rows.get(self.link, "") + data

    def handle_endtag(self, tag):
        if tag == "a":
            self.link = None


def panels():
    panel = ROOT / "verification/prebuilder-checkpoint/ranking-interim.json"
    public = ROOT / "benchmarks/recruitment_022/notices.json"
    budget = json.loads(panel.read_bytes())
    if sha(public) != budget["source_sha256"]:
        raise ValueError("Development title corpus fingerprint changed")
    rows = json.loads(public.read_bytes())["records"]
    development = {
        "corpus_sha256": sha(public),
        "rows": [(str(i), row["title"], row["category"]) for i, row in enumerate(rows)],
        "queries": [
            (row["query"], row["preferred_category"], list(map(str, row["relevant_rows"])))
            for row in budget["cases"]
        ],
    }
    file = ROOT / "verification/collection-032/snu-sees/bundle.json"
    data = json.loads(file.read_bytes())
    titles = Headline()
    for key in ("listing", "next_listing"):
        titles.feed(data["pages"][data["metadata"][key]])
    return {
        "development": development,
        "transfer": {
            "corpus_sha256": sha(file),
            "rows": [
                (key, val, "scholarship" if key == "19216" else "education")
                for key, val in titles.rows.items()
            ],
            "queries": TRANSFER_QUERIES,
        },
    }


def ordered(scores):
    return [
        key for key, value in sorted(scores.items(), key=lambda row: (-row[1], row[0])) if value > 0
    ]


def fts(rows, korean, *, kiwi=False):
    from chiron.semantic_retrieval import korean_terms, words

    tokens = korean_terms if korean else words
    metadata = {}
    if kiwi:
        from kiwipiepy import Kiwi, __version__

        model = Path(sys.path[0]) / "kiwipiepy_model"
        analyzer = Kiwi(num_workers=1, model_path=str(model), model_type="cong")

        def content_terms(text):
            return [
                term.form.casefold()
                for term in analyzer.tokenize(text)
                if term.tag.startswith(("N", "V", "XR", "SL", "SN"))
            ]

        tokens = content_terms
        metadata = {
            "kiwi": __version__,
            "model_version": "0.25.0",
            "model_type": "cong",
            "workers": 1,
        }
    db = sqlite3.connect(":memory:")
    # All statements and identifiers are authored here. Only titles enter the synthetic index.
    db.execute("CREATE VIRTUAL TABLE titles USING fts5(key UNINDEXED, tokens)")
    db.executemany(
        "INSERT INTO titles VALUES(?,?)", ((key, " ".join(tokens(title))) for key, title, _ in rows)
    )
    size = db.execute(
        "SELECT page_count*page_size FROM pragma_page_count,pragma_page_size"
    ).fetchone()[0]

    def run(query, _category):
        needle = " OR ".join(f'"{term}"' for term in sorted(set(tokens(query))))
        if not needle:
            return []
        return [
            key
            for (key,) in db.execute(
                "SELECT key FROM titles WHERE titles MATCH ? ORDER BY bm25(titles),key", (needle,)
            )
        ]

    return run, {"index_bytes": size, **metadata}


def latent(rows):
    import numpy as np

    from chiron.semantic_retrieval import korean_terms

    # Corpus-only latent semantic analysis. Fit uses no relevance labels or personal text.
    docs = [list(korean_terms(row[1])) for row in rows]
    vocab = {t: i for i, t in enumerate(sorted({t for text in docs for t in text}))}
    matrix = np.zeros((len(rows), len(vocab)))
    for i, doc in enumerate(docs):
        for word in doc:
            matrix[i, vocab[word]] += 1
    idf = np.log((1 + len(rows)) / (1 + (matrix > 0).sum(axis=0))) + 1
    matrix *= idf
    _, _, vectors = np.linalg.svd(matrix, full_matrices=False)
    rank = min(32, max(1, len(rows) - 1), len(vectors))
    basis = vectors[:rank]
    embedded = matrix @ basis.T
    embedded /= np.maximum(np.linalg.norm(embedded, axis=1, keepdims=True), 1e-12)

    def run(query, _category):
        q = np.zeros(len(vocab))
        for word in korean_terms(query):
            if word in vocab:
                q[vocab[word]] += idf[vocab[word]]
        q = q @ basis.T
        norm = np.linalg.norm(q)
        if norm < 1e-12:
            return []
        return ordered(
            {
                row[0]: value
                for row, value in zip(rows, embedded @ (q / norm), strict=True)
                if value > 1e-8
            }
        )

    return run, {
        "numpy": np.__version__,
        "rank": rank,
        "native_extension_sha256": sha(Path(np._core._multiarray_umath.__file__)),
    }


def personal(rows, directory, mode):
    from chiron.core import Health, Record, Scan, Source
    from chiron.service import Chiron

    home = "https://ranking.example.org/"
    source = Source("ranking-panel", "Synthetic board", "external", home, "fixture", None, True)
    records = [Record(key, home + key, title, (cat,), home + key) for key, title, cat in rows]
    ids = {r.key: r.external_id for r in records}
    app = Chiron(directory)
    app.public.apply([Scan(source, Health.PARTIAL, STAMP, tuple(records), mode="fixture")])
    token = app.memory.create_account()["token"]
    clock = datetime.fromisoformat(STAMP)
    last_profile = None

    def run(query, category):
        nonlocal last_profile
        if (query, category) != last_profile:
            app.memory.put_profile(
                token, {"interests": [query], "preferred_categories": [category]}
            )
            last_profile = query, category
        # The released route applies a literal title filter with an explicit keyword.
        result = app.recommendations(token, 5, keyword=query, mode=mode, clock=clock)
        return [ids[item["opportunity"]["id"]] for item in result["items"]]

    return run, {"profile": "generated interests and synthetic category, no eligibility evidence"}


def backend(method, rows, directory):
    if method.startswith("personal_"):
        return personal(rows, directory, "semantic" if method == "personal_semantic" else "ranked")
    if method == "overlap_031":
        from chiron.matching import preference_matcher, relevance_score

        def score(query, _category):
            match = preference_matcher({"interests": [query]}, [])
            return ordered({key: relevance_score(match(title, [])) for key, title, _ in rows})

        return score, {}
    if method == "kiwi_fts5":
        return fts(rows, False, kiwi=True)
    if method.startswith("fts5_"):
        return fts(rows, method == "fts5_korean")
    if method == "numpy_lsa":
        return latent(rows)
    from chiron.semantic_retrieval import _bm25, _context_scores, korean_terms, score_titles

    mapping = [(key, title) for key, title, _ in rows]
    keys, titles = zip(*mapping, strict=True)
    if method == "fusion":

        def score(query, _category):
            return ordered(
                {key: row["fusion"] for key, row in score_titles(mapping, query).items()}
            )
    elif method == "local_context":

        def score(query, _category):
            return ordered(dict(zip(keys, _context_scores(titles, query), strict=True)))
    else:

        def score(query, _category):
            values = _bm25([list(korean_terms(title)) for title in titles], korean_terms(query))
            return ordered(dict(zip(keys, values, strict=True)))

    return score, {}


def worker(engine, method, kiwi_site=None):
    sys.path.insert(0, str(engine / "src"))
    if kiwi_site:
        sys.path.insert(0, str(kiwi_site))
    payload = json.load(sys.stdin)
    with tempfile.TemporaryDirectory() as temp:
        if method == "fts_compare":
            sys.path.append(str(Path(__file__).resolve().parent))
            from fts_equivalence import measure

            return measure(payload["rows"], payload["queries"])
        start = time.perf_counter_ns()
        search, metadata = backend(method, payload["rows"], Path(temp))
        setup_ms = (time.perf_counter_ns() - start) / 1e6
        answers, elapsed = [], []
        for query, category in payload["queries"]:
            expected = search(query, category)[:5]
            for _ in range(3):
                start = time.perf_counter_ns()
                observed = search(query, category)[:5]
                elapsed.append((time.perf_counter_ns() - start) / 1e6)
                if observed != expected:
                    raise ValueError("Ranking changed on repeat")
            answers.append(expected)
        rss = None
        if sys.platform in {"darwin", "linux"}:
            import resource

            rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
            if sys.platform == "linux":
                rss *= 1024
        with closing(sqlite3.connect(":memory:")) as db:
            sqlite_id = db.execute("select sqlite_source_id()").fetchone()[0]
        return {
            "status": "MEASURED",
            "answers": answers,
            "setup_ms": round(setup_ms, 3),
            "warm_p50_ms": round(statistics.median(elapsed), 4),
            "warm_p95_ms": round(sorted(elapsed)[math.ceil(0.95 * len(elapsed)) - 1], 4),
            "peak_process_rss_bytes": rss,
            "python": platform.python_version(),
            "sqlite_source_id": sqlite_id,
            **metadata,
        }


def summary(queries, result):
    recall, ndcg, negative_hits = [], [], 0
    for (_, _, expected), predicted in zip(queries, result["answers"], strict=True):
        if not expected:
            negative_hits += bool(predicted)
            continue
        positives = set(expected)
        hits = [int(key in positives) for key in predicted]
        recall.append(sum(hits) / len(positives))
        ideal = sum(1 / math.log2(i + 2) for i in range(min(len(positives), 5)))
        ndcg.append(sum(hit / math.log2(i + 2) for i, hit in enumerate(hits)) / ideal)
    return {
        "recall_at_5": round(statistics.mean(recall), 4),
        "ndcg_at_5": round(statistics.mean(ndcg), 4),
        "negative_queries_with_hits": negative_hits,
    }


KIWI_PACKAGES = {
    "kiwipiepy-0.25.1-cp39-abi3-macosx_11_0_arm64.whl": "98e29d6a2cff85387a81d5eb4806f0c8f532b8cc3affd7607e29ba4b0c0f8dbc",
    "kiwipiepy_model-0.25.0.tar.gz": "a0636ca58dd1b058747dff5199f3e90e21c92822abb805cc0786895896e59bef",
    "tqdm-4.67.1-py3-none-any.whl": "26445eca388f82e72884e0d580d5464cd801a3ea01e63e5601bdff9ba6a48de2",
}


def unpack_kiwi(downloads, site):
    """Unpack the three hash-locked inputs. No packaging build hooks are invoked."""
    if platform.system() != "Darwin" or platform.machine() != "arm64":
        raise ValueError("Pinned Kiwi wheel requires macOS arm64")
    site = site.resolve()
    site.mkdir()
    for name, fingerprint in KIWI_PACKAGES.items():
        file = downloads / name
        if sha(file) != fingerprint:
            raise ValueError(f"Unexpected bytes for {name}")
        if name.endswith(".whl"):
            with zipfile.ZipFile(file) as wheel:
                for member in wheel.infolist():
                    target = site / member.filename
                    if not target.resolve().is_relative_to(site) or member.is_dir():
                        raise ValueError("Unexpected wheel entry")
                    target.parent.mkdir(exist_ok=True, parents=True)
                    target.write_bytes(wheel.read(member))
        else:
            with tarfile.open(file) as archive:
                for member in archive.getmembers():
                    parts = Path(member.name).parts
                    if (
                        member.isfile()
                        and len(parts) == 3
                        and parts[:2] == ("kiwipiepy_model-0.25.0", "kiwipiepy_model")
                    ):
                        target = site / parts[1] / parts[2]
                        target.parent.mkdir(exist_ok=True)
                        target.write_bytes(archive.extractfile(member).read())


def study(baseline, numpy_python, kiwi_archives):
    # The baseline fixture suite may point to a later verification-only checkout.
    subprocess.run(["git", "diff", "--quiet", BASE, "--", "src"], cwd=baseline, check=True)
    if subprocess.check_output(
        ["git", "ls-files", "--others", "--exclude-standard", "src"], cwd=baseline
    ):
        raise ValueError("Unexpected baseline source files")
    out = {}
    with tempfile.TemporaryDirectory() as temp:
        clean = {
            "PATH": os.defpath,
            "HOME": temp,
            "TMPDIR": temp,
            "OPENBLAS_NUM_THREADS": "1",
            "VECLIB_MAXIMUM_THREADS": "1",
            "OMP_NUM_THREADS": "1",
            "PYTHONDONTWRITEBYTECODE": "1",
        }
        kiwi_site = Path(temp, "kiwi-site")
        if kiwi_archives:
            unpack_kiwi(kiwi_archives, kiwi_site)
        for label, panel in panels().items():
            queries = panel["queries"]
            payload = json.dumps({"rows": panel["rows"], "queries": [case[:2] for case in queries]})
            methods = {}
            for method in (*MODES, "fts_compare"):
                if method == "kiwi_fts5" and (not kiwi_archives or not numpy_python):
                    methods[method] = {
                        "status": "NOT_RUN",
                        "reason": "verified Kiwi archives and NumPy runtime required",
                    }
                    continue
                if method == "numpy_lsa" and not numpy_python:
                    methods[method] = {
                        "status": "NOT_RUN",
                        "reason": "isolated NumPy runtime not supplied",
                    }
                    continue
                root = baseline if method.endswith("_031") else ROOT
                python = numpy_python if method in {"numpy_lsa", "kiwi_fts5"} else sys.executable
                proc = subprocess.run(
                    [
                        str(python),
                        "-IB",
                        str(Path(__file__).resolve()),
                        "--worker",
                        method,
                        "--engine",
                        str(root),
                        *(["--kiwi-site", str(kiwi_site)] if method == "kiwi_fts5" else []),
                    ],
                    cwd=temp,
                    input=payload,
                    text=True,
                    capture_output=True,
                    env=clean,
                    timeout=90,
                    check=True,
                )
                result = json.loads(proc.stdout)
                methods[method] = (
                    result if method == "fts_compare" else result | summary(queries, result)
                )
            out[label] = {
                "titles": len(panel["rows"]),
                "queries": queries,
                "corpus_sha256": panel["corpus_sha256"],
                "methods": methods,
            }
    return {
        "baseline_source": BASE,
        "run_at_utc": datetime.now(UTC).isoformat(),
        "platform": platform.platform(),
        "worker_sha256": sha(Path(__file__)),
        "fts_comparison_sha256": sha(Path(__file__).with_name("fts_equivalence.py")),
        "candidate_sources": {
            name: sha(ROOT / "src" / "chiron" / (name + ".py")) for name in MUTABLE_MODULES
        },
        "panels": out,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kiwi-archives", type=Path)
    parser.add_argument("--kiwi-site", type=Path, help=argparse.SUPPRESS)
    parser.add_argument("--worker", choices=(*MODES, "fts_compare"))
    parser.add_argument("--engine", type=Path)
    parser.add_argument("--baseline", type=Path)
    parser.add_argument("--numpy-python", type=Path)
    args = parser.parse_args()
    result = (
        worker(args.engine, args.worker, args.kiwi_site)
        if args.worker
        else study(args.baseline.resolve(), args.numpy_python, args.kiwi_archives)
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))

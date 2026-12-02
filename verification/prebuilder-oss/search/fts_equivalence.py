"""Immutable title index prototype. Compare equal-score fusion with setup included or amortized."""

import math
import sqlite3
import statistics
from collections import Counter, defaultdict
from time import perf_counter_ns

from chiron.semantic_retrieval import _context_scores, korean_terms, score_titles, words


def measure(rows, queries):
    ids = [row[0] for row in rows]
    titles = [row[1] for row in rows]
    docs = list(zip(ids, titles, strict=True))

    def reference(query):
        return [r["fusion"] for r in score_titles(docs, query).values()]

    class Index:
        def __init__(self):
            self.db = sqlite3.connect(":memory:")
            self.db.execute("CREATE VIRTUAL TABLE idx USING fts5(word,ko)")
            self.db.execute("CREATE VIRTUAL TABLE terms USING fts5vocab(idx,'instance')")
            self.lengths = {"word": [], "ko": []}
            for title in titles:
                wt, kt = words(title), list(korean_terms(title))
                self.lengths["word"].append(len(wt))
                self.lengths["ko"].append(len(kt))
                self.db.execute("INSERT INTO idx VALUES(?,?)", (" ".join(wt), " ".join(kt)))

        def column(self, col, query):
            score = [0.0] * len(docs)
            lengths = self.lengths[col]
            avg = sum(lengths) / len(lengths)
            if not avg or not query:
                return score
            for token in sorted(set(query)):
                frequencies = Counter(
                    doc - 1
                    for (doc,) in self.db.execute(
                        "SELECT doc FROM terms WHERE col=? AND term=?", (col, token)
                    )
                )
                if not frequencies:
                    continue
                idf = math.log1p((len(docs) - len(frequencies) + 0.5) / (len(frequencies) + 0.5))
                for doc, freq in frequencies.items():
                    k = 1.2 * (0.25 + 0.75 * lengths[doc] / avg)
                    score[doc] += idf * 2.2 * freq / (freq + k)
            return score

        def rank(self, query):
            word = self.column("word", words(query))
            ko = self.column("ko", list(korean_terms(query)))
            context = _context_scores(titles, query)
            return [
                (a / (a + 3) + b / (b + 3) + c) / 3
                for a, b, c in zip(word, ko, context, strict=True)
            ]

    def cold(query):
        index = Index()
        try:
            return index.rank(query)
        finally:
            index.db.close()

    started = perf_counter_ns()
    warm = Index()
    build_ms = (perf_counter_ns() - started) / 1e6
    times = defaultdict(list)
    compared = 0
    max_error = 0.0
    try:
        for query, _ in queries:
            expected = reference(query)
            for _ in range(3):
                for name, fn in (
                    ("reference", reference),
                    ("fts5_cold", cold),
                    ("fts5_warm", warm.rank),
                ):
                    t = perf_counter_ns()
                    result = fn(query)
                    times[name].append((perf_counter_ns() - t) / 1e6)
                    error = max(
                        (abs(a - b) for a, b in zip(expected, result, strict=True)), default=0.0
                    )
                    max_error = max(max_error, error)
            compared += len(expected)
    finally:
        warm.db.close()
    return {
        "compared_query_document_pairs": compared,
        "max_absolute_fusion_score_difference": max_error,
        "build_ms": round(build_ms, 3),
        "p50_ms": {name: round(statistics.median(ns), 4) for name, ns in times.items()},
        "p95_ms": {
            name: round(sorted(ns)[math.ceil(len(ns) * 0.95) - 1], 4) for name, ns in times.items()
        },
    }

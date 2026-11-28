"""Recompute the v0.2.2 pre-registered panel from the preceding released Git tree."""

import csv
import hashlib
import io
import json
import subprocess
import unicodedata
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[2]
LOCK = Path(__file__).with_name("university_holdout.json")
BASE = "1540673b00f0582e6dbb913e3a0755a72d8d836e"
SEED = "PROJECT-CHIRON/v0.2.2/university-holdout/1"
EXTENSIONS = {".json", ".jsonl", ".md", ".html", ".csv", ".py", ".toml", ".yaml", ".yml"}
REGISTRY = "configs/universities.csv"


def sha(text):
    return hashlib.sha256(text).hexdigest()


def git(*args, input=None):
    return subprocess.run(
        ["git", *args], input=input, cwd=ROOT, stdout=subprocess.PIPE, check=True
    ).stdout


def selection():
    candidates_csv = git("show", f"{BASE}:{REGISTRY}")
    rows = list(csv.DictReader(io.StringIO(candidates_csv.decode("utf-8-sig"))))
    repo_paths = [
        p.decode() for p in git("ls-tree", "-r", "-z", "--name-only", BASE).split(b"\0") if p
    ]
    historical_paths = sorted(
        p
        for p in repo_paths
        if Path(p).suffix in EXTENSIONS
        and (
            p.startswith(("benchmarks/", "tests/", "src/chiron/", "docs/"))
            or p
            in {
                "configs/legacy_sources.json",
                "configs/site.example.json",
                "BENCHMARK.md",
                "README.md",
                "DEVELOPMENT_LOG.md",
                "KNOWN_ISSUES.md",
            }
        )
    )
    contents = git(
        "cat-file", "--batch", input="".join(f"{BASE}:{p}\n" for p in historical_paths).encode()
    )
    stream = io.BytesIO(contents)
    history = {}
    manifest = {}
    for name in historical_paths:
        header = stream.readline().split()
        assert header[1] == b"blob"
        blob = stream.read(int(header[2]))
        assert stream.read(1) == b"\n"
        history[name] = unicodedata.normalize("NFC", blob.decode("utf-8-sig")).casefold()
        manifest[name] = sha(blob)
    excluded = []
    eligible = []
    for row in rows:
        name = unicodedata.normalize("NFC", row["학교명"])
        base = name.removeprefix("국립")
        short = base.removesuffix("학교") if base.endswith("대학교") else base
        host = urlsplit(row["홈페이지주소"]).hostname
        terms = {name, base, short, host.removeprefix("www.").casefold()}
        hits = [p for p, body in history.items() if any(term in body for term in terms)]
        if hits:
            excluded.append({"name": name, "first_prior_reference": hits[0]})
            continue
        eligible.append(
            {
                "name": name,
                "homepage": row["홈페이지주소"],
                "region": row["시도명"],
                "registry_source": row["registry_source"],
                "rank_sha256": sha((SEED + "\0" + name).encode()),
            }
        )
    eligible.sort(key=lambda x: (x["rank_sha256"], x["name"]))
    return {
        "baseline_commit": BASE,
        "registry_sha256": sha(candidates_csv),
        "historical_files_checked": len(history),
        "historical_manifest_sha256": sha(
            json.dumps(manifest, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
        ),
        "seed": SEED,
        "registered_rows": len(rows),
        "excluded_rows": len(excluded),
        "eligible_rows": len(eligible),
        "excluded": excluded,
        "selected": eligible[:10],
    }


if __name__ == "__main__":
    observed = selection()
    if LOCK.exists():
        locked = json.loads(LOCK.read_text(encoding="utf-8"))["selection"]
        assert observed == locked, (
            "Release history/registered panel differs from the pre-registration"
        )
        print(
            json.dumps(
                {
                    "locked_sha256": sha(LOCK.read_bytes()),
                    "registered": observed["registered_rows"],
                    "eligible": observed["eligible_rows"],
                    "selected": [r["name"] for r in observed["selected"]],
                },
                ensure_ascii=False,
            )
        )
    else:
        print(json.dumps(observed, ensure_ascii=False, indent=2))

"""Recompute the five-school ranking using only the frozen rc1 tree and its registry."""

import csv
import hashlib
import io
import json
import subprocess
import tarfile
import unicodedata
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[2]
PANEL = Path(__file__).with_name("panel.json")
HISTORICAL_PANEL = "benchmarks/operational/university_holdout.json"
EXTENSIONS = {".json", ".jsonl", ".md", ".html", ".csv", ".py", ".toml", ".yaml", ".yml"}


def normalize(text):
    return unicodedata.normalize("NFKC", text).casefold()


def verify():
    specification = json.loads(PANEL.read_bytes())
    base = specification["baseline_commit"]
    selection = specification["selection"]
    paths = ["src", "tests", "docs", "benchmarks", selection["university_registry"]]
    result = subprocess.run(
        ["git", "archive", "--format=tar", base, "--", *paths],
        cwd=ROOT,
        check=True,
        capture_output=True,
        timeout=30,
    )
    texts = []
    with tarfile.open(fileobj=io.BytesIO(result.stdout)) as source:
        for member in source:
            if not member.isfile() or Path(member.name).suffix not in EXTENSIONS:
                continue
            if member.name in {selection["university_registry"], HISTORICAL_PANEL}:
                continue
            with source.extractfile(member) as stream:
                texts.append(normalize(stream.read().decode("utf-8-sig")))
        registry = source.extractfile(selection["university_registry"]).read()
        previous = source.extractfile(HISTORICAL_PANEL).read()
    if hashlib.sha256(registry).hexdigest() != selection["registry_sha256"]:
        raise ValueError("Baseline university registry changed")
    if hashlib.sha256(previous).hexdigest() != selection["previous_panel_sha256"]:
        raise ValueError("Baseline university panel changed")
    prior = json.loads(previous)["selection"]
    used = {r["name"] for r in [*prior["excluded"], *prior["selected"]]}
    history = "\n".join(texts)
    eligible = []
    for row in csv.DictReader(io.StringIO(registry.decode("utf-8-sig"))):
        name = row["학교명"]
        short = name.removeprefix("국립").removesuffix("학교")
        host = urlsplit(row["홈페이지주소"]).hostname.removeprefix("www.")
        if name in used or any(normalize(s) in history for s in (name, short, host)):
            continue
        rank = hashlib.sha256((selection["seed"] + "\0" + name).encode()).hexdigest()
        eligible.append((rank, name))
    chosen = sorted(eligible)[:5]
    expected = [(s["rank_sha256"], s["school"]) for s in specification["schools"]]
    if len(eligible) != selection["eligible"] or chosen != expected:
        raise ValueError("School population or ranking differs from the frozen panel")
    return {
        "eligible": len(eligible),
        "prior_excluded": len(used),
        "selected": len(chosen),
        "panel_sha256": hashlib.sha256(PANEL.read_bytes()).hexdigest(),
    }


if __name__ == "__main__":
    print(json.dumps(verify()))

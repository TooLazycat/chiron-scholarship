"""Freeze source-only materials, replay the pinned products and seal predictions before scoring."""

import argparse
import base64
import hashlib
import importlib.metadata
import io
import json
import math
import platform
import re
import sqlite3
import subprocess
import sys
import tarfile
import tempfile
import time
from pathlib import Path

if __package__:
    from . import adaptive_study, evaluate, metrics, rc4_gate
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import adaptive_study
    import evaluate
    import metrics
    import rc4_gate

HERE = Path(__file__).resolve().parent
RC2 = rc4_gate.A
RC6 = "5f521673f6cac8a7c589b3e29e54101fb37fbc8b"
POST_ALPHA_TARGETS = {
    "0.3.2rc1": "4766e2651990b545e2f86dfc4ce0f5f84f72d6ec",
    "0.3.2": "7a23d3e95772a2e22136f342083484d20dd66a17",
}
RELEASES = ("0.3.0rc6", "0.3.1", *POST_ALPHA_TARGETS)
ARMS = ("A", "B", "C", "D")
PROMPTS = {"C": "rc6-independent/neutral-prompt.md", "D": "rc6-independent/hybrid-prompt.md"}
HARNESS = (
    "rc6_gate.py",
    "rc6_score.py",
    "rc4_gate.py",
    "rc4_measures.py",
    "metrics.py",
    "evaluate.py",
    "adaptive_study.py",
    "neutral_packet.py",
    "gold.schema.json",
    "proposal.schema.json",
)
HEX = rc4_gate.HEX


def require(ok, message):
    if not ok:
        raise ValueError(message)


def write(path, obj):
    adaptive_study.save(path, obj)


def file_hashes(paths):
    return {p.name: evaluate.sha(p) for p in paths}


def environment():
    try:
        pdf = importlib.metadata.version("pypdf")
    except importlib.metadata.PackageNotFoundError:
        pdf = None
    return {"python": platform.python_version(), "sqlite": sqlite3.sqlite_version, "pypdf": pdf}


def source_fingerprint(root, revision=None):
    """Hash the Python implementation and SQL migrations used to construct the public test DB."""
    if revision:
        archive = subprocess.check_output(
            ["git", "-C", root, "archive", "--format=tar", revision, "src/chiron"]
        )
        with tarfile.open(fileobj=io.BytesIO(archive)) as contents:
            files = {
                m.name: hashlib.sha256(contents.extractfile(m).read()).digest()
                for m in contents.getmembers()
                if m.isfile() and m.name.endswith((".py", ".sql"))
            }
    else:
        files = {
            path.relative_to(root).as_posix(): hashlib.sha256(path.read_bytes()).digest()
            for path in (root / "src/chiron").rglob("*")
            if path.is_file() and path.suffix in (".py", ".sql")
        }
    require(bool(files), "Missing product source")
    digest = hashlib.sha256()
    for name, value in sorted(files.items()):
        digest.update(name.encode() + b"\0" + value)
    return digest.hexdigest()


def check_product(root, expected, source_sha):
    revision = subprocess.check_output(["git", "-C", root, "rev-parse", "HEAD"], text=True).strip()
    require(
        revision == expected and source_fingerprint(root) == source_sha,
        f"Use the unmodified product checkout at {expected}",
    )


def target_revision(release):
    if release == "0.3.0rc6":
        return RC6
    if release in POST_ALPHA_TARGETS:
        return POST_ALPHA_TARGETS[release]
    require(release == "0.3.1", "Unsupported evaluation release")
    pin = evaluate.read(evaluate.ROOT / "verification/v031/frozen-product.json")
    require(
        pin["version"] == release and re.fullmatch(r"[a-f0-9]{40}", pin["product_commit"]),
        "Invalid Public Alpha validation pin",
    )
    return pin["product_commit"]


def baseline_revision(release):
    return target_revision("0.3.1") if release in POST_ALPHA_TARGETS else RC2


def target_from_lock(lock):
    return target_revision(lock.get("release", "0.3.0rc6"))


def check_inputs(data, partition):
    dimensions = rc4_gate.cohort(data)
    require(
        partition != "independent" or dimensions["notices"] == 20,
        "Freeze all 20 independent source notices together",
    )
    for case in data["cases"]:
        for attachment in case.get("attachments", []):
            require(
                isinstance(attachment["filename"], str)
                and attachment["filename"].strip()
                and isinstance(attachment["url"], str)
                and attachment["url"].startswith("https://")
                and isinstance(attachment["bytes_b64"], str),
                "Invalid attachment identity",
            )
            base64.b64decode(attachment["bytes_b64"], validate=True)
    return dimensions


def model_control(path, partition):
    if path is None:
        return None
    control = evaluate.read(path)
    require(
        isinstance(control, dict)
        and set(control) == {"model", "settings"}
        and isinstance(control["model"], str)
        and control["model"].strip()
        and isinstance(control["settings"], dict)
        and control["settings"].get("external_tools") is False
        and type(control["settings"].get("repetitions")) is int
        and control["settings"]["repetitions"] == 1,
        "Set a single source-only model session and identify the model",
    )
    if partition == "independent":
        require(
            "FILL_IN_" not in json.dumps(control) and control["settings"].get("host"),
            "Fill in the approved host and displayed model before freezing",
        )
    return control


def freeze(args):
    data, digest = evaluate.read_snapshot(args.input)
    dimensions = check_inputs(data, args.partition)
    require(
        HEX.fullmatch(args.gold_sha256)
        and re.fullmatch(r"[a-zA-Z0-9._:-]{1,100}", args.experiment),
        "Expected a custodian SHA-256 and a short experiment ID",
    )
    control = model_control(args.model_config, args.partition)
    target = target_revision(args.release)
    baseline = baseline_revision(args.release)
    products = {r: source_fingerprint(evaluate.ROOT, r) for r in (baseline, target)}
    for path, revision in [(args.baseline, baseline), (args.product, target)]:
        check_product(path, revision, products[revision])
    lock = {
        "schema": "chiron.rc6-independent/1",
        "experiment_id": args.experiment,
        "release": args.release,
        "partition": args.partition,
        "input_sha256": digest,
        "custodian_gold_sha256": args.gold_sha256,
        "cohort": dimensions,
        "products": products,
        "model_control": control,
        "prompts": {k: evaluate.sha(HERE / name) for k, name in PROMPTS.items()},
        "harness": file_hashes([HERE / name for name in HARNESS]),
        "runtime": environment(),
    }
    args.run.mkdir(exist_ok=False, parents=True)
    write(args.run / "lock.json", lock)
    return {"lock_sha256": evaluate.sha(args.run / "lock.json")}


def locked(input_path, run, lock_sha, product=None):
    lock, observed = evaluate.read_snapshot(run / "lock.json")
    require(
        observed == lock_sha and lock.get("schema") == "chiron.rc6-independent/1",
        "Lock differs from the custodian's preregistered digest",
    )
    data, digest = evaluate.read_snapshot(input_path)
    require(
        digest == lock["input_sha256"] and rc4_gate.cohort(data) == lock["cohort"],
        "Sources, attachments or profiles changed",
    )
    target = target_from_lock(lock)
    if product is not None:
        check_product(product, target, lock["products"][target])
    else:
        require(
            source_fingerprint(evaluate.ROOT) == lock["products"][target],
            "Use the locked source parser",
        )
    require(
        file_hashes([HERE / n for n in HARNESS]) == lock["harness"]
        and {k: evaluate.sha(HERE / n) for k, n in PROMPTS.items()} == lock["prompts"]
        and environment() == lock["runtime"],
        "Use the locked harness, source parser and runtime",
    )
    return data, lock


def neutral(case):
    from chiron.collectors.attachments import parse_attachment
    from chiron.core import ChironError

    obj = {k: case[k] for k in ("id", "title", "official_url", "body")}
    obj.update(
        content_type=case.get("content_type", "text/plain"),
        body_locator="text line N (one-based newline count in body)",
        attachments=[],
    )
    for item in case.get("attachments", []):
        payload = base64.b64decode(item["bytes_b64"], validate=True)
        attachment = {
            "filename": item["filename"],
            "url": item["url"],
            "sha256": hashlib.sha256(payload).hexdigest(),
            "lines": [],
        }
        try:
            doc = parse_attachment(payload, filename=item["filename"])
            attachment["lines"] = [{"locator": v.locator, "text": v.text} for v in doc.lines]
            attachment["status"] = "TEXT" if any(v.text.strip() for v in doc.lines) else "NO_TEXT"
        except (ChironError, ValueError, OSError) as exc:
            attachment["status"] = getattr(exc, "code", "PARSE_FAILED")
        obj["attachments"].append(attachment)
    return obj


def capture(engine, revision, data, proposals, release):
    """Run in a fresh interpreter. Only the temporary public store receives captured records."""
    sys.path.insert(0, str(engine.resolve() / "src"))
    from chiron.core import ChironError
    from chiron.matching import eligibility
    from chiron.opportunities import OpportunityStore

    target = target_revision(release)
    require(revision in (baseline_revision(release), target), "Unexpected engine revision")
    docs, tasks, records = [], {}, {}
    with tempfile.TemporaryDirectory(prefix="chiron-rc6-panel-") as folder:
        store = OpportunityStore(Path(folder))
        for case in data["cases"]:
            key = case["id"]
            record = {
                "official_url": case["official_url"],
                "fields": {},
                "decisions": {},
                "attachments": {a["url"]: a["filename"] for a in case.get("attachments", [])},
                "requirements_complete": None,
            }
            records[key] = record
            if revision == target:
                doc = neutral(case)
                docs.append(doc)
            try:
                ids = adaptive_study.load_notices({"cases": [case]}, store)
            except (ChironError, ValueError, OSError) as exc:
                # No invented product verdict for an unparsed source. The case stays in the panel.
                record["capture_status"] = getattr(exc, "code", "SOURCE_CAPTURE_FAILED")
                continue
            source = store.get(ids[key])
            if revision == target:
                from chiron.hybrid_extraction import extraction_task, review_proposal

                task = extraction_task(source)
                if task["supplement_requested"]:
                    tasks[key] = {
                        "notice": doc,
                        "task": {k: v for k, v in task.items() if k != "output_schema"},
                    }
                    if proposals is not None:
                        proposal = proposals.get(key)
                        require(
                            isinstance(proposal, dict)
                            and proposal.get("task_sha256") == task["task_sha256"]
                            and proposal.get("notice_id") == task["notice_id"]
                            and proposal.get("official_url") == case["official_url"],
                            "D proposal has wrong identity",
                        )
                        try:
                            reviewed = review_proposal(source, proposal)
                            record["proposal_review"] = reviewed["status"]
                            if reviewed["status"] == "CORROBORATED":
                                store.apply_eligibility_proposal(ids[key], proposal)
                                source = store.get(ids[key])
                        except ChironError as exc:
                            record["proposal_review"] = exc.code
            if revision == RC2:
                record["requirements_complete"] = source["requirements_complete"]
            else:
                from chiron.hybrid_extraction import extraction_task

                record["requirements_complete"] = extraction_task(source)["completeness"][
                    "complete"
                ]
            record["capture_status"] = "CAPTURED"
            record["fields"] = source["evidence"]
            for name, profile in data["synthetic_profiles"].items():
                answer = eligibility(source, profile)
                record["decisions"][name] = (
                    answer.get("decision")
                    or {
                        "eligible": "ELIGIBLE",
                        "ineligible": "INELIGIBLE",
                        "needs_review": "NEEDS_VERIFICATION",
                    }[answer["status"]]
                )
    require(
        proposals is None or proposals.keys() == tasks.keys(),
        "D responses must cover exactly its requested notices",
    )
    return {"records": records, "tasks": tasks, "docs": docs}


def worker(args, data, lock, revision, proposals=None):
    engine = args.product if revision == target_from_lock(lock) else args.baseline
    check_product(engine, revision, lock["products"][revision])
    result = subprocess.run(
        [
            sys.executable,
            "-IB",
            str(Path(__file__).resolve()),
            "_capture",
            "--engine",
            str(engine),
            "--revision",
            revision,
            "--release",
            lock.get("release", "0.3.0rc6"),
        ],
        input=json.dumps([data, proposals]).encode(),
        stdout=subprocess.PIPE,
        check=True,
    )
    return json.loads(result.stdout)


def prediction(arm, records, lock, provenance):
    return {
        "schema": "chiron.scholarship-predictions/1",
        "arm": arm,
        "experiment_id": lock["experiment_id"],
        "method": {"A": "rules", "B": "rules", "C": "llm", "D": "hybrid"}[arm],
        "engine_revision": baseline_revision(lock.get("release"))
        if arm == "A"
        else target_from_lock(lock),
        "input_sha256": lock["input_sha256"],
        "provenance": provenance,
        "records": records,
    }


def publish_files(run, items):
    # A retried run either reproduces its issued files or stops before making any changes.
    for name, obj in items.items():
        path = run / name
        require(
            not path.exists() or evaluate.read(path) == obj,
            f"Existing {name} differs; preserve this run",
        )
    for name, obj in items.items():
        if not (run / name).exists():
            write(run / name, obj)


def predict(args):
    data, lock = locked(args.input, args.run, args.lock_sha256, args.product)
    require(not (args.run / "predictions.lock.json").exists(), "Predictions already sealed")
    started = time.perf_counter()
    a = worker(args, data, lock, baseline_revision(lock.get("release")))
    finished_a = time.perf_counter()
    b = worker(args, data, lock, target_from_lock(lock))
    finished_b = time.perf_counter()
    items = {
        "A.json": prediction("A", a["records"], lock, "product_replay"),
        "B.json": prediction("B", b["records"], lock, "product_replay"),
        "C-request.json": {
            "input_sha256": lock["input_sha256"],
            "notices": b["docs"],
            "synthetic_profiles": data["synthetic_profiles"],
        },
        "D-request.json": b["tasks"],
    }
    if not b["tasks"]:
        items["D.json"] = prediction("D", b["records"], lock, "no_supplement_requested")
    publish_files(args.run, items)
    publish_files(args.run, {"rule-replay.json": file_hashes([args.run / name for name in items])})
    return {
        "requests": file_hashes([args.run / "C-request.json", args.run / "D-request.json"]),
        "supplements_requested": len(b["tasks"]),
        "product_replay_seconds": {"A": finished_a - started, "B": finished_b - finished_a},
    }


def receipt_ok(meta, arm, lock, run, raw_path):
    require(lock["model_control"] is not None, "Model arm was not preregistered")
    require(
        isinstance(meta, dict)
        and meta.get("provenance") in ("host_model", "provider_api", "synthetic_response")
        and meta.get("model") == lock["model_control"]["model"]
        and meta.get("settings") == lock["model_control"]["settings"]
        and isinstance(meta.get("session_id"), str)
        and meta["session_id"].strip()
        and meta.get("request_sha256") == evaluate.sha(run / f"{arm}-request.json")
        and meta.get("prompt_sha256") == lock["prompts"][arm]
        and meta.get("response_sha256") == evaluate.sha(raw_path),
        "Model receipt must bind the locked model/settings, prompt, request and original response",
    )
    simulated = meta["provenance"] == "synthetic_response"
    require(
        not simulated or lock["partition"] == "synthetic",
        "A rehearsal cannot be an independent model run",
    )
    usage = meta.get("usage")
    require(
        isinstance(usage, dict)
        and set(usage) == {"model_calls", "input_tokens", "output_tokens", "cost_usd"},
        "Record usage, with null for unknown values",
    )
    for name in ("model_calls", "input_tokens", "output_tokens"):
        x = usage[name]
        require(x is None or type(x) is int and x >= 0, "Invalid observed usage")
    for x in (usage["cost_usd"], meta.get("elapsed_seconds")):
        require(
            x is None or type(x) in (int, float) and math.isfinite(x) and x >= 0,
            "Invalid cost or time",
        )
    require(
        "elapsed_seconds" in meta
        and (
            usage["model_calls"] == 0
            if simulated
            else usage["model_calls"] is None or usage["model_calls"] > 0
        ),
        "Invalid model call count",
    )
    other = run / f"{'D' if arm == 'C' else 'C'}-receipt.json"
    if other.exists():
        require(
            evaluate.read(other)["session_id"] != meta["session_id"],
            "C and D need separate model sessions",
        )


def record(args):
    data, lock = locked(args.input, args.run, args.lock_sha256, args.product)
    require(not (args.run / "predictions.lock.json").exists(), "Predictions already sealed")
    arm = args.arm
    target = target_from_lock(lock)
    check_product(args.product, target, lock["products"][target])
    raw, raw_hash = evaluate.read_snapshot(args.response)
    meta = evaluate.read(args.receipt)
    require(
        raw_hash == meta.get("response_sha256") and isinstance(raw, dict),
        "Original response hash or format differs",
    )
    receipt_ok(meta, arm, lock, args.run, args.response)
    # Reissue source-only packets from the fixed input before using recorded model data.
    replay = worker(args, data, lock, target, raw if arm == "D" else None)
    packet = (
        {
            "input_sha256": lock["input_sha256"],
            "notices": replay["docs"],
            "synthetic_profiles": data["synthetic_profiles"],
        }
        if arm == "C"
        else replay["tasks"]
    )
    require(
        packet == evaluate.read(args.run / f"{arm}-request.json"),
        "Model packet differs from locked sources or request",
    )
    if arm == "C":
        index = {c["id"]: c for c in data["cases"]}
        require(raw.keys() == index.keys(), "Missing or extra standalone notice")
        rows = {}
        for key, rec in raw.items():
            require(
                isinstance(rec, dict)
                and set(rec) == {"official_url", "fields", "decisions", "requirements_complete"}
                and rec["official_url"] == index[key]["official_url"]
                and isinstance(rec["decisions"], dict)
                and rec["decisions"].keys() == data["synthetic_profiles"].keys()
                and all(s in metrics.DECISIONS for s in rec["decisions"].values())
                and isinstance(rec["fields"], dict)
                and all(isinstance(v, dict) for v in rec["fields"].values())
                and (
                    type(rec["requirements_complete"]) is bool
                    or rec["requirements_complete"] is None
                ),
                "Invalid standalone model record",
            )
            rows[key] = dict(
                rec,
                attachments={a["url"]: a["filename"] for a in index[key].get("attachments", [])},
            )
    else:
        require(bool(packet), "D has no supplement requests; no model session is needed")
        rows = replay["records"]
    output = prediction(arm, rows, lock, meta["provenance"])
    saved = args.run / f"{arm}-response.json"
    if saved.exists():
        require(evaluate.sha(saved) == raw_hash, "Existing raw response differs")
    else:
        payload = args.response.read_bytes()
        require(hashlib.sha256(payload).hexdigest() == raw_hash, "Response changed during reading")
        with saved.open("xb") as dest:
            dest.write(payload)
    publish_files(args.run, {f"{arm}-receipt.json": meta, f"{arm}.json": output})
    if arm == "D":
        paths = [saved, args.run / "D-receipt.json", args.run / "D.json"]
        publish_files(args.run, {"D-replay.json": file_hashes(paths)})
    return {
        "arm": arm,
        "prediction_sha256": evaluate.sha(args.run / f"{arm}.json"),
        "provenance": meta["provenance"],
    }


def manifest(data, lock, run, lock_sha):
    initial = ["A.json", "B.json", "C-request.json", "D-request.json"]
    if not evaluate.read(run / "D-request.json"):
        initial.append("D.json")
    paths = [run / name for name in initial]
    replay_file = run / "rule-replay.json"
    require(
        evaluate.read(replay_file) == file_hashes(paths),
        "First product replay or model packet changed",
    )
    paths.append(replay_file)
    recorded = {}
    for arm in ARMS:
        path = run / f"{arm}.json"
        if not path.is_file():
            require(arm in ("C", "D"), "Missing deterministic arm")
            require(
                not any((run / f"{arm}-{name}.json").exists() for name in ("response", "receipt")),
                "Incomplete model arm",
            )
            continue
        p = evaluate.read(path)
        require(
            p["arm"] == arm
            and p["input_sha256"] == lock["input_sha256"]
            and p["experiment_id"] == lock["experiment_id"]
            and p["engine_revision"]
            == (baseline_revision(lock.get("release")) if arm == "A" else target_from_lock(lock))
            and p["records"].keys() == metrics.unique_cases(data).keys(),
            "Prediction provenance or dimensions differ",
        )
        paths.append(path)
        if arm in ("A", "B"):
            require(p.get("provenance") == "product_replay", "Expected native rule prediction")
        if arm == "C" or (arm == "D" and p.get("provenance") != "no_supplement_requested"):
            raw = run / f"{arm}-response.json"
            meta = run / f"{arm}-receipt.json"
            recording = evaluate.read(meta)
            receipt_ok(recording, arm, lock, run, raw)
            require(p["provenance"] == recording["provenance"], "Prediction provenance differs")
            if arm == "C":
                original = evaluate.read(raw)
                actual = {
                    key: {field: val for field, val in row.items() if field != "attachments"}
                    for key, row in p["records"].items()
                }
                require(original == actual, "Standalone prediction differs from raw model output")
            else:
                projection = run / "D-replay.json"
                require(
                    evaluate.read(projection) == file_hashes([raw, meta, path]),
                    "Hybrid projection differs from the reviewed product replay",
                )
                paths.append(projection)
            paths.extend([raw, meta])
        elif arm == "D":
            require(
                evaluate.read(run / "D-request.json") == {}
                and p["records"] == recorded["B"]["records"],
                "D cannot skip requested review",
            )
        recorded[arm] = p
    return {
        "schema": "chiron.pre-unblind-predictions/1",
        "lock_sha256": lock_sha,
        "files": file_hashes(paths),
        "arms": list(recorded),
    }, recorded


def seal(args):
    data, lock = locked(args.input, args.run, args.lock_sha256, args.product)
    stamp, _ = manifest(data, lock, args.run, args.lock_sha256)
    write(args.run / "predictions.lock.json", stamp)
    return {
        "predictions_sha256": evaluate.sha(args.run / "predictions.lock.json"),
        "arms": stamp["arms"],
    }


def validate_run(input_path, run, lock_sha256, predictions_sha256, product=None):
    data, lock = locked(input_path, run, lock_sha256, product)
    stamp, digest = evaluate.read_snapshot(run / "predictions.lock.json")
    require(digest == predictions_sha256, "Prediction commitment differs from the custodian's copy")
    expected, predictions = manifest(data, lock, run, lock_sha256)
    require(
        expected == stamp, "Prediction, model receipt or packet changed after prediction freeze"
    )
    return data, lock, predictions


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    sub = cli.add_subparsers(dest="action", required=True)
    preflight = sub.add_parser(
        "preflight",
        help="Validate the independent predictor packet without opening gold or writing a run",
    )
    preflight.add_argument("--input", type=Path, required=True)
    child = sub.add_parser("_capture", help=argparse.SUPPRESS)
    child.add_argument("--engine", type=Path, required=True)
    child.add_argument("--revision", required=True)
    child.add_argument("--release", choices=RELEASES, required=True)
    for name in ("freeze", "predict", "record", "seal"):
        p = sub.add_parser(name)
        p.add_argument("--input", required=True, type=Path)
        p.add_argument("--run", required=True, type=Path)
        if name in ("freeze", "predict"):
            p.add_argument("--baseline", "--rc2", dest="baseline", type=Path, required=True)
        p.add_argument("--product", "--rc6", dest="product", type=Path, required=name != "seal")
        if name == "freeze":
            p.add_argument("--release", choices=RELEASES, default="0.3.0rc6")
            model = p.add_mutually_exclusive_group(required=True)
            model.add_argument("--model-config", type=Path)
            model.add_argument(
                "--rules-only",
                action="store_true",
                help="Preregister that no model sessions will run",
            )
            p.add_argument("--gold-sha256", required=True)
            p.add_argument("--experiment", required=True)
            p.add_argument("--partition", required=True, choices=("independent", "synthetic"))
        else:
            p.add_argument("--lock-sha256", required=True)
        if name == "record":
            p.add_argument("--arm", required=True, choices=("C", "D"))
            p.add_argument("--response", required=True, type=Path)
            p.add_argument("--receipt", required=True, type=Path)
    args = cli.parse_args()
    if args.action == "preflight":
        data, digest = evaluate.read_snapshot(args.input)
        result = {"input_sha256": digest, "cohort": check_inputs(data, "independent")}
    elif args.action == "_capture":
        data, proposals = json.load(sys.stdin.buffer)
        result = capture(args.engine, args.revision, data, proposals, args.release)
    else:
        result = {"freeze": freeze, "predict": predict, "record": record, "seal": seal}[
            args.action
        ](args)
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()

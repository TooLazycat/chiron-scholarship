"""Freeze the RC4 scholarship experiment before prediction; score only in the custodian's checkout."""

import argparse
import hashlib
import io
import json
import re
import subprocess
import sys
import tarfile
from collections import Counter
from pathlib import Path

if __package__:
    from . import evaluate, metrics, rc4_measures
else:
    import evaluate
    import metrics
    import rc4_measures

HERE = Path(__file__).resolve().parent
A = "3a542a6292ec788a05c3b5a1be05a11e50616dc4"
B = "1069369ab65fe3def0ab51fe616a759306e65278"
ARMS = {"A": (A, "rules"), "B": (B, "rules"), "C": (B, "llm"), "D": (B, "hybrid")}
REQUIRED_CLASSES = {"ELIGIBLE", "INELIGIBLE", "NEEDS_VERIFICATION", "CONFLICTING_EVIDENCE"}
SCORER = (
    "evaluate.py",
    "metrics.py",
    "rc4_gate.py",
    "rc4_measures.py",
    "gold.schema.json",
    "prepare_host_packet.py",
)
HEX = re.compile(r"[0-9a-f]{64}")


def engine_sha(revision):
    archive = subprocess.check_output(
        ["git", "archive", "--format=tar", revision, "src/chiron"], cwd=evaluate.ROOT
    )
    with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
        payload = b"".join(
            m.name.encode() + bytes([0]) + hashlib.sha256(tar.extractfile(m).read()).digest()
            for m in sorted(tar.getmembers(), key=lambda m: Path(m.name).parts)
            if m.isfile() and m.name.endswith(".py")
        )
    return hashlib.sha256(payload).hexdigest()


def tools_manifest():
    return {name: evaluate.sha(HERE / name) for name in SCORER}


def cohort(data):
    metrics.validate_input(data)
    if not data.get("synthetic_profiles"):
        raise ValueError("The eligibility experiment requires synthetic profiles")
    for case in data["cases"]:
        docs = case.get("attachments", [])
        if any(len({a[k] for a in docs}) != len(docs) for k in ("url", "filename")):
            raise ValueError("Attachment URLs and names must be unique within a notice")
        if any(a["url"] == case["official_url"] for a in docs):
            raise ValueError("Attachment URL cannot equal the notice's official URL")
    return {
        "notices": len(data["cases"]),
        "attachment_files": sum(len(c.get("attachments", [])) for c in data["cases"]),
        "profiles": len(data["synthetic_profiles"]),
    }


def freeze(args):
    data, digest = evaluate.read_snapshot(args.input)
    counts = cohort(data)
    if args.partition == "independent" and counts["notices"] != 20:
        raise ValueError("Freeze all twenty independent notices together")
    if not HEX.fullmatch(args.gold_sha256) or not re.fullmatch(
        r"[A-Za-z0-9][A-Za-z0-9._:-]{0,100}", args.experiment
    ):
        raise ValueError("Invalid experiment ID or custodian gold commitment")
    packet, packet_sha = evaluate.read_snapshot(args.packet)
    expected_packet = subprocess.check_output(
        [sys.executable, str(HERE / "prepare_host_packet.py"), str(args.input)]
    )
    if json.dumps(packet, sort_keys=True) != json.dumps(
        json.loads(expected_packet), sort_keys=True
    ):
        raise ValueError("Model packet omits or changes information from the RC4 input program")
    config = evaluate.read(args.model_config)
    if (
        set(config) != {"model", "settings"}
        or not isinstance(config["settings"], dict)
        or not isinstance(config["model"], str)
        or not config["model"].strip()
    ):
        raise ValueError("Model config requires model and settings")
    return {
        "schema": "chiron.rc4-independent-gate/1",
        "experiment_id": args.experiment,
        "partition": args.partition,
        "input_sha256": digest,
        "packet_sha256": packet_sha,
        "custodian_gold_sha256": args.gold_sha256,
        "prompt_sha256": evaluate.sha(args.prompt),
        "model_control": config,
        "products": {rev: engine_sha(rev) for rev in (A, B)},
        "scorer": tools_manifest(),
        "cohort": counts,
        "required_classes": sorted(REQUIRED_CLASSES),
    }


def verify_arm(arm, lock, pred):
    revision, method = ARMS[arm]
    if (
        pred.get("experiment_id") != lock["experiment_id"]
        or pred.get("method") != method
        or pred.get("engine_revision") != revision
        or pred.get("working_engine_changes") is not False
        or pred.get("engine_source_sha256") != lock["products"][revision]
        or pred.get("run", {}).get("tool_sha256")
        != {n: lock["scorer"][n] for n in ("evaluate.py", "metrics.py")}
    ):
        raise ValueError(f"Arm {arm} does not match the locked engine, experiment or predictor")
    if arm in ("C", "D"):
        rec = pred.get("model_recording") or {}
        usage = rec.get("usage", {})
        if (
            rec.get("provenance") not in {"host_model", "provider_api"}
            or not HEX.fullmatch(pred.get("recording_sha256") or "")
            or (rec.get("model"), rec.get("settings"))
            != (lock["model_control"]["model"], lock["model_control"]["settings"])
            or rec.get("prompt_sha256") != lock["prompt_sha256"]
            or type(usage.get("model_calls")) is not int
            or usage["model_calls"] < 1
        ):
            raise ValueError(f"Arm {arm} needs the locked actual model and prompt")


def compare(args):
    lock, lock_hash = evaluate.read_snapshot(args.lock)
    if lock_hash != args.lock_sha256 or lock["schema"] != "chiron.rc4-independent-gate/1":
        raise ValueError("The supplied lock differs from the custodian's retained commitment")
    input_snapshot = evaluate.read_snapshot(args.input)
    data, digest = input_snapshot
    if (
        digest != lock["input_sha256"]
        or cohort(data) != lock["cohort"]
        or tools_manifest() != lock["scorer"]
        or {r: engine_sha(r) for r in (A, B)} != lock["products"]
    ):
        raise ValueError("Data, scorer or engine differs from the lock")
    # Source location checks use the RC4 document parser; prevent using a future checkout by mistake.
    current_src = evaluate.ROOT / "src" / "chiron"
    current_engine = hashlib.sha256(
        b"".join(
            p.relative_to(evaluate.ROOT).as_posix().encode()
            + bytes([0])
            + hashlib.sha256(p.read_bytes()).digest()
            for p in sorted(current_src.rglob("*.py"))
        )
    ).hexdigest()
    if current_engine != lock["products"][B]:
        raise ValueError(
            "Run the custodian scorer in the checkout containing the locked RC4 parser"
        )
    gold_snapshot = evaluate.load_gold(args.gold)
    gold, gold_hash = gold_snapshot
    if gold_hash != lock["custodian_gold_sha256"] or gold["partition"] != lock["partition"]:
        raise ValueError("Gold differs from the locked partition or the custodian commitment")
    classes = Counter(v for c in gold["cases"] for v in c["decisions"].values())
    if gold["partition"] == "independent" and REQUIRED_CLASSES.difference(classes):
        raise ValueError(
            "Independent gold must contain eligible, ineligible, unknown and conflict decisions"
        )
    if not any(getattr(args, arm) for arm in ARMS):
        raise ValueError("Supply at least one measured arm")
    recording_sha = raw_sha = None
    if args.C or args.D:
        if not args.recording or not args.response:
            raise ValueError("Model arms require the recording and unedited raw JSON response")
        recording, recording_sha = evaluate.read_snapshot(args.recording)
        raw, raw_sha = evaluate.read_snapshot(args.response)
        evaluate.validate_recording(data, digest, recording)
        if json.dumps(raw, sort_keys=True) != json.dumps(recording["records"], sort_keys=True):
            raise ValueError("Recorded model proposals or decisions differ from the raw response")
    arms = {}
    for arm in ARMS:
        path = getattr(args, arm)
        if not path:
            arms[arm] = {"status": "NOT_TESTED"}
            continue
        pred, pred_hash = evaluate.read_snapshot(path)
        verify_arm(arm, lock, pred)
        legacy = evaluate.assess(pred, gold_snapshot, input_snapshot, digest)
        if arm in ("C", "D") and pred["recording_sha256"] != recording_sha:
            raise ValueError("C and D must reuse the supplied actual model recording")
        arms[arm] = {
            "status": "MEASURED",
            "prediction_sha256": pred_hash,
            "replay_seconds": pred["elapsed_seconds"],
            "model_recording_sha256": pred.get("recording_sha256"),
            "model_recording": pred.get("model_recording"),
            "historical_strict": legacy["rates_rc3"],
            "quality_gate": rc4_measures.score(pred, data, gold),
        }
    return {
        "schema": "chiron.rc4-quality-comparison/1",
        "partition": gold["partition"],
        "lock_sha256": lock_hash,
        "experiment_id": lock["experiment_id"],
        "input_sha256": digest,
        "cohort": lock["cohort"],
        "gold_classes": classes,
        "raw_response_sha256": raw_sha,
        "arms": arms,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest="action", required=True)
    first = subs.add_parser("freeze")
    first.add_argument("--experiment", required=True)
    first.add_argument(
        "--partition", choices=("independent", "development", "synthetic"), required=True
    )
    first.add_argument("--gold-sha256", required=True)
    first.add_argument("--packet", type=Path, required=True)
    first.add_argument("--prompt", type=Path, required=True)
    first.add_argument("--model-config", type=Path, required=True)
    last = subs.add_parser("compare")
    last.add_argument("--recording", type=Path)
    last.add_argument("--response", type=Path)
    last.add_argument("--gold", type=Path, required=True)
    last.add_argument("--lock", type=Path, required=True)
    last.add_argument("--lock-sha256", required=True)
    for arm in ARMS:
        last.add_argument("--" + arm.lower(), dest=arm, type=Path)
    for cmd in (first, last):
        cmd.add_argument("--input", required=True, type=Path)
        cmd.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    result = freeze(args) if args.action == "freeze" else compare(args)
    with args.output.open("x", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
        f.write("\n")


if __name__ == "__main__":
    main()

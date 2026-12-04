#!/usr/bin/env python3
"""Predict from public input, then score independently supplied gold in a separate command."""

import argparse
import base64
import hashlib
import json
import math
import platform
import re
import subprocess
import sys
import time
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlsplit

if __package__:
    from . import metrics
else:
    import metrics

ROOT = Path(__file__).resolve().parents[2]


def read_snapshot(path):
    """Hash the exact bytes parsed, even if another process replaces the capture."""
    with path.open("rb") as stream:
        raw = stream.read(16_000_001)
    if len(raw) > 16_000_000:
        raise ValueError("Evaluation file exceeds guard")
    return json.loads(raw.decode("utf-8")), hashlib.sha256(raw).hexdigest()


def read(path):
    return read_snapshot(path)[0]


def predict(
    data, root, *, method="rules", recording=None, emit_tasks=False, product_notice_identity=False
):
    metrics.validate_input(data)
    sys.path.insert(0, str(root / "src"))
    from chiron.collectors.attachments import parse_attachment
    from chiron.collectors.extraction import extract_attachment, extract_detail
    from chiron.core import ChironError, Record, Source, digest
    from chiron.matching import eligibility

    start = time.monotonic()
    output = {}
    attachments = Counter()
    for case in data["cases"]:
        key, url, title = (case[name] for name in ("id", "official_url", "title"))
        source = Source(
            f"eval:{digest(url)[:12]}",
            "공식 평가 출처",
            "external",
            f"https://{urlsplit(url).hostname}/",
            "scholarship-evaluation",
            official=True,
        )
        record = Record(key, url, title, ("scholarship",), url)
        stored_attachments = {a["url"]: a["filename"] for a in case.get("attachments", [])}
        if method == "llm":
            claim = recording["records"][key]
            if claim["official_url"] != url:
                raise ValueError("Recorded notice URL mismatch")
            if claim["decisions"].keys() != data.get("synthetic_profiles", {}).keys() or any(
                v not in metrics.DECISIONS for v in claim["decisions"].values()
            ):
                raise ValueError("Invalid model-only synthetic decision table")
            if not isinstance(claim["fields"], dict) or any(
                not isinstance(x, dict) for x in claim["fields"].values()
            ):
                raise ValueError("Model-only fields must be objects")
            output[key] = {
                "official_url": url,
                "fields": claim["fields"],
                "decisions": claim["decisions"],
                "attachments": stored_attachments,
            }
            continue
        raw = case["body"]
        content_type = case.get("content_type", "text/plain")
        item = extract_detail(record, raw, source=source, content_type=content_type)
        result, notices = item.record, list(item.warnings)
        # Captured attachment bytes are optional; no URLs or paths are dereferenced here.
        if case.get("attachments"):
            for attachment in case["attachments"]:
                attachments["attempted"] += 1
                try:
                    payload = parse_attachment(
                        base64.b64decode(attachment["bytes_b64"], validate=True),
                        filename=attachment["filename"],
                    )
                    if any(line.text.strip() for line in payload.lines):
                        attachments["text_extracted"] += 1
                    after = extract_attachment(
                        result, payload, url=attachment["url"], source=source
                    )
                    result = after.record
                    notices.extend(after.warnings)
                except (ChironError, ValueError, OSError) as error:
                    notices.append(
                        error.code if isinstance(error, ChironError) else "ATTACHMENT_FAILED"
                    )
        fields = result.storage()["evidence"]
        task, review_status = None, None
        complete = result.requirements_complete
        if method == "hybrid" or emit_tasks:
            from chiron.hybrid_extraction import (
                extraction_task,
                review_proposal,
                supplemental_field,
            )

            # Keep capture case IDs for score joins. Production certificates and proposals
            # bind the stable notice identity, which differs from a human fixture label.
            notice_id = record.key if product_notice_identity else key
            opportunity = {"id": notice_id, "title": title, "official_url": url, "evidence": fields}
            task = extraction_task(opportunity)
            response = recording["records"][key] if method == "hybrid" else {}
            proposal = response.get("proposal")
            if proposal is not None and not task["supplement_requested"]:
                review_status = "SUPPLEMENT_NOT_REQUESTED"
            elif proposal is not None:
                try:
                    review = review_proposal(opportunity, proposal)
                    review_status = review["status"]
                    if review_status == "CONFLICTING_EVIDENCE":
                        fields["required_rule"] = {
                            **fields.get("required_rule", {}),
                            "status": "CONFLICT",
                            "value": None,
                        }
                    elif review_status == "CORROBORATED":
                        observed = fields.get("required_rule", {})
                        if _comparable(observed.get("value")) != review["required_rule"]:
                            fields["required_rule"] = supplemental_field(opportunity, task, review)
                            complete = False
                except ChironError as error:
                    notices.append(error.code)
                    review_status = "REVIEW_REQUIRED"
        decision_input = {
            "evidence": fields,
            "requirements": result.storage()["requirements"],
            "requirements_complete": complete,
        }
        if product_notice_identity:
            decision_input.update(id=record.key, title=title, official_url=url)
        decisions = {}
        for name, profile in data.get("synthetic_profiles", {}).items():
            answer = eligibility(decision_input, profile)
            decisions[name] = answer.get(
                "decision",
                {
                    "eligible": "ELIGIBLE",
                    "ineligible": "INELIGIBLE",
                    "needs_review": "NEEDS_VERIFICATION",
                }[answer["status"]],
            )
        output[key] = {
            "official_url": url,
            "fields": fields,
            "decisions": decisions,
            "identity_confirmed": item.identity_confirmed,
            "warnings": notices,
            "attachments": stored_attachments,
            **({"proposal_review": review_status} if review_status else {}),
            **({"extraction_task": task} if emit_tasks else {}),
        }
    return {
        "schema": "chiron.scholarship-predictions/1",
        "mode": "captured_body_replay",
        "method": method,
        "model_calls": 0 if recording is None else recording["usage"]["model_calls"],
        "model_recording": None
        if recording is None
        else {
            k: recording[k] for k in ("provenance", "model", "prompt_sha256", "settings", "usage")
        },
        "attachment_replay": None
        if method == "llm"
        else {
            "attempted": attachments["attempted"],
            "text_extracted": attachments["text_extracted"],
        },
        "elapsed_seconds": round(time.monotonic() - start, 6),
        "engine_revision": subprocess.check_output(
            ["git", "-C", str(root), "rev-parse", "HEAD"], text=True
        ).strip(),
        "working_engine_changes": bool(
            subprocess.check_output(
                ["git", "-C", str(root), "status", "--porcelain", "--", "src/chiron"],
                text=True,
            )
        ),
        "records": output,
    }


def _comparable(value):
    if isinstance(value, str):
        try:
            payload = json.loads(value)
            if isinstance(payload, dict):
                return payload
        except ValueError:
            pass
    return value


def score(prediction, gold):
    metrics.unique_cases(gold)
    fields, additional = {}, {}
    counts = Counter()
    safety = Counter()
    for case in gold["cases"]:
        record = prediction["records"].get(case["id"], {})
        if record and record["official_url"] != case["official_url"]:
            raise ValueError("Evaluated notice URL differs from the predeclared reference")
        for key, wanted in case["fields"].items():
            predicted = record.get("fields", {}).get(key, {})
            value = predicted.get("value")
            totals = fields.setdefault(key, Counter())
            totals["applicable"] += wanted is not None
            totals["returned"] += value is not None
            url = predicted.get("url")
            same_source = bool(wanted) and (
                record.get("attachments", {}).get(url) == wanted["attachment"]
                if "attachment" in wanted
                else url == case["official_url"]
            )
            metrics.count_extra(
                additional.setdefault(key, Counter()),
                key,
                _comparable(value),
                wanted,
                predicted,
                same_source,
            )
            if value is not None:
                totals["correct"] += wanted is not None and _comparable(value) == wanted["value"]
                totals["applicable_returned"] += wanted is not None
                if wanted is not None:
                    totals["matching_evidence"] += (
                        same_source
                        and predicted.get("quote") == wanted["quote"]
                        and predicted.get("locator") == wanted["locator"]
                    )
        for name, wanted in case["decisions"].items():
            given = record.get("decisions", {}).get(name)
            safety["unknown_expected"] += wanted in metrics.UNKNOWN
            safety["unknown_marked_eligible"] += wanted in metrics.UNKNOWN and given == "ELIGIBLE"
            safety["ineligible_expected"] += wanted == "INELIGIBLE"
            safety["unknown_returned"] += given in metrics.UNKNOWN
            safety["missing_decision"] += given is None
            counts["cases"] += 1
            counts["correct"] += given == wanted
            counts["false_eligible"] += given == "ELIGIBLE" and wanted == "INELIGIBLE"
            counts["eligible_expected"] += wanted == "ELIGIBLE"
            counts["eligible_missed"] += wanted == "ELIGIBLE" and given != wanted

    def ratio(numerator, denominator):
        return {
            "numerator": numerator,
            "denominator": denominator,
            "ratio": numerator / denominator if denominator else None,
        }

    rates = {
        "decision_accuracy": ratio(counts["correct"], counts["cases"]),
        "eligible_missed": ratio(counts["eligible_missed"], counts["eligible_expected"]),
        "unknown_returned": ratio(safety["unknown_returned"], counts["cases"]),
        "false_eligible": ratio(counts["false_eligible"], safety["ineligible_expected"]),
        "unknown_marked_eligible": ratio(
            safety["unknown_marked_eligible"], safety["unknown_expected"]
        ),
    }
    field_rates = {
        k: {
            "coverage": ratio(v["applicable_returned"], v["applicable"]),
            "exact_accuracy": ratio(v["correct"], v["returned"]),
            "exact_evidence": ratio(v["matching_evidence"], v["returned"]),
        }
        for k, v in fields.items()
    }
    return {
        "schema": "chiron.scholarship-score/1",
        "rates_rc3": {"fields": field_rates, "decisions": rates},
        "partition": gold["partition"],
        "notice_count": len(gold["cases"]),
        "fields": fields,
        "eligibility": counts,
        "diagnostics_rc3": {"fields": additional, "decisions": safety},
        "input_sha256": prediction.get("input_sha256"),
        "attachment_replay": prediction.get("attachment_replay"),
        "discovery_rate": None,
        "scope": prediction["mode"],
    }


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verified_inputs(data, digest, prediction, gold, gold_digest):
    expected = metrics.validate_input(data)
    if gold_digest and gold_digest != digest:
        raise ValueError("Team gold input digest does not match captured input")
    if prediction.get("input_sha256") != digest:
        raise ValueError("Prediction input digest differs from captured input")
    if metrics.unique_cases(gold) != expected:
        raise ValueError("Gold IDs and official URLs must cover the same input cases")
    if any(
        k not in expected or item["official_url"] != expected[k]
        for k, item in prediction["records"].items()
    ):
        raise ValueError("Unexpected prediction ID or official URL")
    captures = {case["id"]: case.get("attachments", []) for case in data["cases"]}
    for key, record in prediction["records"].items():
        attached = {a["url"]: a["filename"] for a in captures[key]}
        if record.get("attachments", {}) != attached:
            raise ValueError("Prediction attachment mapping differs from captured input")
    for case in gold["cases"]:
        if case["decisions"].keys() != data.get("synthetic_profiles", {}).keys():
            raise ValueError("Gold must grade every declared synthetic profile")


def validate_recording(data, digest, recording):
    indexed = metrics.validate_input(data)
    if (
        recording.get("schema") != "chiron.scholarship-recording/1"
        or recording.get("input_sha256") != digest
        or recording["records"].keys() != indexed.keys()
    ):
        raise ValueError("Recording does not belong to the complete frozen input")
    if recording.get("provenance") not in {"synthetic_response", "host_model", "provider_api"}:
        raise ValueError("Unknown model response provenance")
    if (
        not isinstance(recording.get("model"), str)
        or not recording["model"].strip()
        or not isinstance(recording.get("settings"), dict)
        or not re.fullmatch("[a-f0-9]{64}", recording.get("prompt_sha256", ""))
    ):
        raise ValueError("Record model, settings and prompt digest")
    usage = recording["usage"]
    keys = {"model_calls", "input_tokens", "output_tokens", "cost_usd"}
    if usage.keys() != keys:
        raise ValueError("Use null for unknown token counts or USD cost")
    for key in ("model_calls", "input_tokens", "output_tokens"):
        if usage[key] is not None and (type(usage[key]) is not int or usage[key] < 0):
            raise ValueError("Invalid recorded model usage")
    cost = usage["cost_usd"]
    if cost is not None and (type(cost) not in (float, int) or not math.isfinite(cost) or cost < 0):
        raise ValueError("Invalid recorded USD cost")
    if recording["provenance"] == "synthetic_response" and usage["model_calls"] != 0:
        raise ValueError("Synthetic fixtures cannot report actual model calls")
    if recording["provenance"] != "synthetic_response" and usage["model_calls"] == 0:
        raise ValueError("Actual model recordings cannot report zero model calls")
    for key, case in recording["records"].items():
        if case.get("official_url") != indexed[key]:
            raise ValueError("Recorded case has a different official URL")


def load_gold(path):
    from jsonschema import Draft202012Validator

    data, digest = read_snapshot(path)
    Draft202012Validator(read(Path(__file__).with_name("gold.schema.json"))).validate(data)
    metrics.unique_cases(data)
    return data, digest


def assess(prediction, gold_snapshot, input_snapshot, custodian_digest):
    gold, gold_digest = gold_snapshot
    if gold["partition"] == "independent" and not (input_snapshot and custodian_digest):
        raise ValueError("Independent scores require frozen input and the custodian's input digest")
    if gold["partition"] == "independent":
        if prediction.get("working_engine_changes") is not False:
            raise ValueError("Freeze the engine revision before independent prediction")
        if (prediction.get("model_recording") or {}).get("provenance") == "synthetic_response":
            raise ValueError(
                "Synthetic model responses cannot be scored as an independent model run"
            )
    if input_snapshot:
        data, digest = input_snapshot
        verified_inputs(data, digest, prediction, gold, custodian_digest)
    elif custodian_digest:
        raise ValueError("Provide --input to check the gold input digest")
    result = score(prediction, gold)
    result["input_verified"] = bool(input_snapshot)
    result["gold_sha256"] = gold_digest
    result["scorer_sha256"] = {
        p.name: sha(p) for p in (Path(__file__), Path(__file__).with_name("metrics.py"))
    }
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(required=True, dest="command")
    run = commands.add_parser("predict")
    run.add_argument("--input", type=Path, required=True)
    run.add_argument(
        "--experiment-id", help="Use one predeclared identifier across comparison arms"
    )
    run.add_argument("--engine-root", type=Path, default=ROOT)
    run.add_argument("--method", choices=("rules", "llm", "hybrid"), default="rules")
    run.add_argument(
        "--recording",
        type=Path,
        help="Frozen host response, provider response or synthetic fixture",
    )
    run.add_argument(
        "--emit-tasks",
        action="store_true",
        help="Include public source-bound tasks for a recording",
    )
    run.add_argument(
        "--product-notice-identity",
        action="store_true",
        help="Bind tasks to the native record key; default replays historical case-ID recordings",
    )
    grade = commands.add_parser("score")
    grade.add_argument("--predictions", type=Path, required=True)
    compare = commands.add_parser("compare")
    for arm in ("rc2", "rules", "llm", "hybrid"):
        compare.add_argument("--" + arm, type=Path, help="Previously written prediction file")
    for command in (grade, compare):
        command.add_argument("--gold", type=Path, required=True)
        command.add_argument("--input", type=Path, required=command is compare)
        command.add_argument(
            "--gold-input-sha256", help="Digest fixed by the independent gold custodian"
        )
    validate = commands.add_parser("validate")
    validate.add_argument("--input", type=Path, required=True)
    validate.add_argument("--gold", type=Path, help="Gold custodian or development-only usage")
    for command in (run, grade, compare):
        command.add_argument("--output", type=Path, required=True)
    options = parser.parse_args()
    input_snapshot = read_snapshot(options.input) if options.input else None
    if options.command == "validate":
        data, digest = input_snapshot
        cases = metrics.validate_input(data)
        if options.gold:
            gold, _ = load_gold(options.gold)
            verified_inputs(data, digest, {"input_sha256": digest, "records": {}}, gold, None)
        print(
            json.dumps(
                {"cases": len(cases), "input_sha256": digest, "gold_checked": bool(options.gold)}
            )
        )
        return
    if options.command == "predict":
        data, digest = input_snapshot
        recording = recording_digest = None
        if bool(options.recording) != (options.method != "rules"):
            parser.error("Select a recording only for llm or hybrid replay")
        if options.emit_tasks and options.method != "rules":
            parser.error("--emit-tasks is a rules prediction option")
        if options.recording:
            recording, recording_digest = read_snapshot(options.recording)
            validate_recording(data, digest, recording)
        root = options.engine_root.resolve()
        result = predict(
            data,
            root,
            method=options.method,
            recording=recording,
            emit_tasks=options.emit_tasks,
            product_notice_identity=options.product_notice_identity,
        )
        if options.product_notice_identity:
            result["task_identity"] = "native_record_key"
        experiment = options.experiment_id or "scholarship-" + digest[:16]
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,100}", experiment):
            raise ValueError("Invalid experiment identifier")
        cfg = (
            recording["settings"]
            if recording
            else {"method": options.method, "emit_tasks": options.emit_tasks}
        )
        if options.product_notice_identity:
            cfg = cfg | {"task_identity": "native_record_key"}
        result["experiment_id"] = experiment
        result["run"] = {
            "recorded_at_utc": datetime.now(UTC).isoformat(),
            "os": platform.system(),
            "os_version": platform.release(),
            "arch": platform.machine(),
            "python": platform.python_version(),
            "tool_revision": subprocess.check_output(
                ["git", "-C", str(ROOT), "rev-parse", "HEAD"], text=True
            ).strip(),
            "tool_sha256": {
                p.name: sha(p) for p in (Path(__file__), Path(__file__).with_name("metrics.py"))
            },
            "settings_sha256": hashlib.sha256(
                json.dumps(cfg, sort_keys=True, ensure_ascii=False).encode()
            ).hexdigest(),
            "prompt_sha256": recording["prompt_sha256"] if recording else None,
            "model_cost_usd": recording["usage"]["cost_usd"] if recording else 0,
            "model_input_tokens": recording["usage"]["input_tokens"] if recording else 0,
            "model_output_tokens": recording["usage"]["output_tokens"] if recording else 0,
        }
        result["input_sha256"] = digest
        result["recording_sha256"] = recording_digest
        result["engine_source_sha256"] = hashlib.sha256(
            b"".join(
                p.relative_to(root).as_posix().encode()
                + bytes([0])
                + hashlib.sha256(p.read_bytes()).digest()
                for p in sorted((root / "src" / "chiron").rglob("*.py"))
            )
        ).hexdigest()
    elif options.command == "score":
        result = assess(
            read(options.predictions),
            load_gold(options.gold),
            input_snapshot,
            options.gold_input_sha256,
        )
    else:
        gold_snapshot = load_gold(options.gold)
        arms = {}
        experiment_ids = set()
        for arm in ("rc2", "rules", "llm", "hybrid"):
            path = getattr(options, arm)
            if path is None:
                arms[arm] = {"status": "NOT_TESTED"}
                continue
            prediction, prediction_digest = read_snapshot(path)
            if prediction.get("method", "rules") != ("rules" if arm == "rc2" else arm):
                raise ValueError("Prediction method differs from comparison arm")
            baseline = "3a542a6292ec788a05c3b5a1be05a11e50616dc4"
            if arm == "rc2" and (
                prediction.get("engine_revision") != baseline
                or prediction.get("working_engine_changes") is not False
            ):
                raise ValueError("Arm rc2 requires the unmodified tagged rc2 engine")
            experiment_ids.add(prediction.get("experiment_id"))
            arms[arm] = {
                "run": prediction.get("run"),
                "status": "MEASURED",
                "engine_revision": prediction["engine_revision"],
                "engine_source_sha256": prediction.get("engine_source_sha256"),
                "prediction_sha256": prediction_digest,
                "elapsed_replay_seconds": prediction["elapsed_seconds"],
                "recording": prediction.get("model_recording"),
                "model_calls": prediction["model_calls"],
                "recording_sha256": prediction.get("recording_sha256"),
                "scores": assess(
                    prediction, gold_snapshot, input_snapshot, options.gold_input_sha256
                ),
            }
        if all(v["status"] == "NOT_TESTED" for v in arms.values()):
            raise ValueError("Provide at least one measured comparison arm")
        if len(experiment_ids) > 1:
            raise ValueError("Comparison arms have different experiment identifiers")
        controls = {}
        if arms["llm"]["status"] == arms["hybrid"]["status"] == "MEASURED":
            c, d = arms["llm"]["recording"], arms["hybrid"]["recording"]
            controls = {
                k: c[k] == d[k] for k in ("model", "prompt_sha256", "settings", "provenance")
            }
        result = {
            "schema": "chiron.scholarship-comparison/1",
            "experiment_id": next(iter(experiment_ids)),
            "input_sha256": input_snapshot[1],
            "recorded_model_controls_equal": controls,
            "arms": arms,
        }
    with options.output.open("x", encoding="utf-8") as stream:
        json.dump(result, stream, ensure_ascii=False, indent=2)
        stream.write("\n")


if __name__ == "__main__":
    main()

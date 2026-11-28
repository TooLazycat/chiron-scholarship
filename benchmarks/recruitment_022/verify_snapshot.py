"""Replay the dated import in a temporary DB and score it against the preselected primary details."""

import hashlib
import json
import sys
import tempfile
from collections import Counter
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "src"))

from chiron import recruitment_snapshot as snapshot  # noqa: E402
from chiron.core import KST, canonical_url, digest, json_text, now, timestamp  # noqa: E402
from chiron.opportunities import OpportunityStore  # noqa: E402
from chiron.sample import SAMPLE_IDENTITY, initialize  # noqa: E402


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def local_day(value, precision):
    return (
        datetime.fromisoformat(value).astimezone(KST).date().isoformat()
        if precision == "datetime"
        else value
    )


def measure():
    bundle = json.loads(snapshot.snapshot_file().read_text(encoding="utf-8"))
    reference = json.loads((HERE / "field_reference.json").read_text(encoding="utf-8"))
    if sha(HERE / "field_panel.json") != reference["locked_panel_sha256"]:
        raise ValueError("Panel changed")
    ids = {row["url"] for row in json.loads((HERE / "field_panel.json").read_text())["items"]}
    if len(reference["items"]) != len(ids) or {row["url"] for row in reference["items"]} != ids:
        raise ValueError("Field reference no longer covers its fixed panel")
    fields, precisions, categories, routes, predictions = (
        Counter(),
        Counter(),
        Counter(),
        Counter(),
        {},
    )
    historical_hashes = {}
    with tempfile.TemporaryDirectory(prefix="chiron-recruitment-eval-") as stage:
        path = Path(stage)
        initialize(path)
        store = OpportunityStore(path)
        with store.db.transaction() as conn:
            old = [row[0] for row in conn.execute("SELECT id FROM opportunities ORDER BY id")]
        if len(old) != SAMPLE_IDENTITY[0]:
            raise ValueError("Historical input changed")

        def history_digest():
            return digest(json_text([store.get(key, history=True) for key in old]))

        historical_hashes["before"] = history_digest()
        first = snapshot.import_snapshot(path)
        historical_hashes["after"] = history_digest()
        second = snapshot.import_snapshot(path)
        historical_hashes["after_repeat"] = history_digest()
        with store.db.transaction() as conn:
            integrity = conn.execute("PRAGMA integrity_check").fetchone()[0]
            fk_errors = len(conn.execute("PRAGMA foreign_key_check").fetchall())
        checks = [
            historical_hashes["before"]
            == historical_hashes["after"]
            == historical_hashes["after_repeat"],
            first["inserted"] == len(bundle["records"]),
            second["inserted"] == 0,
            integrity == "ok",
            fk_errors == 0,
        ]
        if not all(checks):
            raise ValueError("Historical preservation, idempotency or integrity check failed")
        for row in bundle["records"]:
            obj = store.get(digest(canonical_url(row["url"]))[:32])
            if obj["last_observed_at"] != timestamp(row["checked_at"]):
                raise ValueError("Importer retimed an observation")
            c = {
                field: claim
                for field, claim in obj["evidence"].items()
                if claim.get("value") is not None
            }
            if any(
                not claim["quote"] or claim["url"] != row["source_detail_url"]
                for claim in c.values()
            ):
                raise ValueError("Claim lost its official source")
            fields.update(
                [field + ":" + claim["status"] for field, claim in obj["evidence"].items()]
            )
            claim = obj["evidence"]["deadline_at"]
            if claim.get("value"):
                precisions[claim["precision"]] += 1
            categories[row["category"]] += 1
            routes[row["portal"]] += 1
            predictions[row["url"]] = claim
    fixed = Counter()
    outcomes = []
    support = Counter()
    for r in reference["items"]:
        pred = predictions.get(r["url"]) or {}
        pred_val, pred_precision = pred.get("value"), pred.get("precision")
        kind = r["reference_state"]
        if kind == "fixed":
            fixed["reference_fixed"] += 1
            if pred_val:
                fixed["returned"] += 1
                if local_day(pred_val, pred_precision) == local_day(r["deadline"], r["precision"]):
                    fixed["same_korean_date"] += 1
                if pred_val == r["deadline"] and pred_precision == r["precision"]:
                    fixed["exact_value_and_precision"] += 1
        elif kind == "conditional":
            fixed["reference_conditional"] += 1
            fixed["false_fixed_on_conditional"] += int(bool(pred_val))
        elif kind == "insufficient_evidence":
            fixed["insufficient_to_adjudicate"] += 1
            fixed["fixed_returned_on_insufficient"] += int(bool(pred_val))
        else:
            fixed[kind] += 1
        spans = r["second_read_spans_match"]
        support["second_read_excerpts"] += len(spans)
        support["matching_second_read_excerpts"] += sum(spans.values())
        if spans:
            support["records_with_second_read_excerpts"] += 1
        for field, matched in spans.items():
            support[field + "_checked"] += 1
            support[field + "_matching"] += int(matched)
        outcomes.append(
            {
                "source_id": r["source_id"],
                "reference_state": kind,
                "predicted_deadline": pred_val,
                "predicted_precision": pred_precision,
                "present_in_release": r["url"] in predictions,
            }
        )
    dates = [timestamp(r["checked_at"]) for r in bundle["records"]]
    return {
        "schema_version": 1,
        "measured_at": now(),
        "mode": "offline_replay_of_dated_live_observations",
        "bundle_sha256": sha(snapshot.snapshot_file()),
        "field_panel_sha256": sha(HERE / "field_panel.json"),
        "field_reference_sha256": sha(HERE / "field_reference.json"),
        "projection_js_sha256": sha(HERE / "project_detail.cjs"),
        "importer_sha256": sha(Path(snapshot.__file__)),
        "core_extraction_sha256": sha(ROOT / "src/chiron/collectors/extraction.py"),
        "public_sources": len(bundle["sources"]),
        "new_recruitment_records": len(bundle["records"]),
        "checked_from": min(dates),
        "checked_through": max(dates),
        "route_counts": dict(sorted(routes.items())),
        "category_counts": dict(sorted(categories.items())),
        "field_status_counts": dict(sorted(fields.items())),
        "deadline_precision_counts": dict(sorted(precisions.items())),
        "original_sample_records": len(old),
        "first_import": first,
        "repeat_import": second,
        "original_detail_and_history_sha256": historical_hashes,
        "sqlite_integrity": integrity,
        "sqlite_fk_violations": fk_errors,
        "written_private_database": False,
        "panel_deadline": dict(fixed),
        "panel_excerpt_agreement": dict(support),
        "panel_predictions": outcomes,
    }


if __name__ == "__main__":
    print(json.dumps(measure(), ensure_ascii=False, indent=2))

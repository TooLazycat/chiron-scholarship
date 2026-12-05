"""기존 개발 평가기를 고정하고 지정한 제품에서 같은 70개 판정을 다시 계산한다."""

import argparse
import hashlib
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
FINAL = HERE.parent / "copilot-040/final-eligibility"
sys.path.insert(0, str(FINAL))
import compare_final  # noqa: E402


def summarize(report):
    arm = report["final"]
    metrics = arm["supplementary"]
    team = arm["historical_team_score"]
    coverage = metrics["decision_coverage"]
    missed = metrics["eligible_missed"]
    model = report["historical_model_replay"]
    return {
        "schema": "chiron.qualification-dev-replay/1",
        "product": arm["revision"],
        "predictor_settings_sha256": arm["settings_sha256"],
        "registration_sha256": report["registration_sha256"],
        "case_records_sha256": arm["case_records_sha256"],
        "product_source_sha256": arm["product_source_sha256"],
        "full_report_sha256": hashlib.sha256(
            (json.dumps(report, ensure_ascii=False, indent=2) + "\n").encode()
        ).hexdigest(),
        "accuracy": metrics["accuracy"],
        "abstained": compare_final.compare.ratio(
            coverage["denominator"] - coverage["numerator"], coverage["denominator"]
        ),
        "false_eligible_among_noneligible": metrics["false_eligible_all_noneligible"],
        "false_ineligible_among_nonineligible": arm["false_ineligible_among_non_ineligible"],
        "eligible_recall": None
        if missed["denominator"] == 0
        else compare_final.compare.ratio(
            missed["denominator"] - missed["numerator"],
            missed["denominator"],
        ),
        "gold_eligible_count": missed["denominator"],
        "ineligible_recall": metrics["ineligible_recall"],
        "rule_returned": compare_final.compare.ratio(
            team["notice_count"] - team["rule_not_returned_rate"]["numerator"],
            team["notice_count"],
        ),
        "strict_typed_leaf_recall": metrics["supported_leaf_recall_strict_path"],
        "strict_leaf_recall_including_unparsed": metrics["all_leaf_recall_strict_path"],
        "synthetic_prior_contrasts": arm["developer_synthetic_contrasts"]["correct"],
        "historical_model_replay": {
            "outcome": model["outcome"],
            "new_calls": model["new_calls_during_replay"],
            "request_sha256": model["request_sha256"],
            "response_sha256": model["response_sha256"],
            "schema_valid": model.get("schema_valid"),
            "corroborated": model.get("corroborated"),
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--candidate", required=True)
    parser.add_argument("--workdir", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    work = args.workdir.resolve()
    if work.is_relative_to(compare_final.compare.ROOT):
        parser.error("별도 임시 디렉터리를 지정하세요.")
    work.mkdir(parents=True, exist_ok=True)
    report = compare_final.run(args.candidate, work)
    args.output.write_text(
        json.dumps(summarize(report), ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    main()

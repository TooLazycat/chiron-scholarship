"""정정본을 옛 마감일과 연장 마감일 사이의 시각에 대입한다."""

import argparse
import io
import json
import runpy
import subprocess
import sys
import tempfile
from datetime import datetime
from pathlib import Path
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
AS_OF = datetime.fromisoformat("2026-09-24T12:00:00+09:00")


def check(product):
    scorer = runpy.run_path(str(HERE / "evaluate.py"))
    registration = json.loads((HERE / "registration.json").read_bytes())
    fixed = scorer["fixed_inputs"]()
    if any(registration[key] != value for key, value in fixed.items()):
        raise ValueError("등록한 입력과 채점기 지문이 일치하지 않습니다.")
    case = next(row for row in scorer["eligible_source_cases"]() if row["id"] == "yu-hope")
    correction = case["source_revision"]["correction"]
    if (
        not correction["prior_deadline_date"]
        < AS_OF.date().isoformat()
        < correction["corrected_deadline_date"]
    ):
        raise ValueError("검증 시각이 두 마감일 사이에 있어야 합니다.")
    git = ["git", "-C", str(scorer["ROOT"])]
    sha = subprocess.check_output(
        [*git, "rev-parse", "--verify", product + "^{commit}"], text=True
    ).strip()
    source = subprocess.check_output([*git, "archive", "--format=zip", sha, "src/chiron"])
    with tempfile.TemporaryDirectory() as folder:
        with ZipFile(io.BytesIO(source)) as archive:
            archive.extractall(folder)
        sys.path.insert(0, str(Path(folder) / "src"))
        from chiron.opportunities import OpportunityStore

        result = scorer["evaluate_one"](
            OpportunityStore(Path(folder) / "data"), case, case["body"], AS_OF
        )
    return {
        "product": sha,
        "id": case["id"],
        "as_of": AS_OF.isoformat(),
        "snapshot_observed_at": case["observed_at"],
        "sources_sha256": fixed["sources_sha256"],
        "source_html_sha256": case["raw_html_sha256"],
        "prior_deadline_date": correction["prior_deadline_date"],
        "corrected_deadline_date": correction["corrected_deadline_date"],
        "reference": "open",
        "match": result["detail_parsed"] and result["window"] in scorer["REFERENCE"]["open"],
        **result,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--product", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = check(args.product)
    with args.output.open("x", encoding="utf-8") as output:
        output.write(json.dumps(result, ensure_ascii=False, indent=2) + "\n")

"""공식 정정 공고의 같은 판본을 연장 기간 중간 시점으로 되감아 접수 상태를 확인한다."""

import argparse
import io
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parent))
import evaluate  # noqa: E402


def probe(revision, full_body_dir):
    commit = subprocess.check_output(
        ["git", "rev-parse", "--verify", revision + "^{commit}"], cwd=evaluate.ROOT, text=True
    ).strip()
    archive = subprocess.check_output(
        ["git", "archive", "--format=zip", commit, "src/chiron"], cwd=evaluate.ROOT
    )
    case = next(row for row in evaluate.eligible_source_cases() if row["id"] == "yu-hope")
    body = (full_body_dir / case["full_body_file"]).read_bytes()
    if evaluate.fingerprint(body) != case["full_body_sha256"]:
        raise ValueError("정정 공고의 본문 지문이 사전 등록 파일과 다릅니다.")
    as_of = datetime.fromisoformat("2026-09-23T15:00:00+09:00")
    with TemporaryDirectory() as tmp:
        folder = Path(tmp)
        with ZipFile(io.BytesIO(archive)) as zipped:
            zipped.extractall(folder)
        sys.path.insert(0, str(folder / "src"))
        from chiron.opportunities import OpportunityStore

        result = evaluate.evaluate_one(
            OpportunityStore(folder / "db"), case, body.decode("utf-8"), as_of
        )
    return {
        "product": commit,
        "id": case["id"],
        "source_observed_at": case["observed_at"],
        "counterfactual_as_of": as_of.isoformat(),
        "full_body_sha256": case["full_body_sha256"],
        "registered_in_primary_study": False,
        "correction": case["source_revision"]["correction"],
        "expected_window": "published_window",
        "match": result["window"] == "published_window",
        "observed": result,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--product", required=True)
    parser.add_argument("--full-body-dir", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    evaluate.save_new(args.output, probe(args.product, args.full_body_dir))

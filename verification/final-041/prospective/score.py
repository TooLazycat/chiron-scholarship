"""커밋으로 등록된 두 공고만 기존 채점기의 실제 제품 경로로 평가한다."""

import importlib.util
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SHARED = HERE.parent / "generalization" / "evaluate.py"


def main():
    spec = importlib.util.spec_from_file_location("registered_scorer", SHARED)
    scorer = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(scorer)
    scorer.HERE = HERE
    registered = json.loads((HERE / "registration.json").read_bytes())
    if scorer.fingerprint(Path(__file__).read_bytes()) != registered["runner_sha256"]:
        raise ValueError("사전등록한 실행기와 다른 파일입니다.")
    if len(sys.argv) < 3 or sys.argv[1] != "score" or "--product" not in sys.argv:
        raise SystemExit("score --product <고정 커밋> --output <새 파일>을 지정하세요.")
    product = sys.argv[sys.argv.index("--product") + 1]
    if product not in (registered["baseline"], registered["candidate"]):
        raise ValueError("사전등록한 전체 커밋 SHA를 입력하세요.")
    scorer.main()


if __name__ == "__main__":
    main()

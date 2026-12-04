"""Prepare identical synthetic tasks for an unaided human or a general language model."""

import argparse
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
INSTRUCTIONS = (
    "두 합성 공고의 각 문항에 가장 적합한 경험 하나를 골라 근거가 있는 한국어 답변을 작성하세요. "
    "개인과 팀을 구분하고 숫자와 역할을 지키세요. 외부 도구, CHIRON, 추가 자료는 사용하지 마세요. "
    "각 응답은 고른 경험의 정확한 제목과 문장별 답변을 포함해야 합니다. "
    "결과는 JSON 객체 하나로 작성하세요. 구조는 "
    '{"tasks":{"wave":{"q1":{"title":"...","sentences":["..."]},"q2":{...}},"desk":{...}}}입니다.'
)


def packet():
    data = json.loads((HERE / "tasks.json").read_text(encoding="utf-8"))
    return INSTRUCTIONS + "\n\n" + json.dumps(data, indent=2, ensure_ascii=False)


def score(response):
    """Equal denominator for both tasks, abstention counts as an incorrect selection."""
    truth = json.loads((HERE / "rubric.json").read_text(encoding="utf-8"))["expected_experiences"]
    tasks = response["tasks"]
    correct = 0
    answered = 0
    total = 0
    for role, expected in truth.items():
        for qid, title in expected.items():
            total += 1
            row = tasks.get(role, {}).get(qid, {})
            correct += row.get("title") == title
            sentences = row.get("sentences", [])
            answered += bool(
                isinstance(sentences, list)
                and any(isinstance(x, str) and x.strip() for x in sentences)
            )
    return {
        "title_selection": {"correct": correct, "total": total},
        "questions_answered": {"count": answered, "total": total},
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--response", type=Path, help="Score an independently collected JSON response"
    )
    args = parser.parse_args()
    if args.response:
        print(json.dumps(score(json.loads(args.response.read_text(encoding="utf-8"))), indent=2))
    else:
        print(packet())

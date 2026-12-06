# 튜닝 v2에서 원문 검토 후보와 자격 판정을 대조한 결과

2026년 12월 6일, 동결 후보 `d06d859873cf4912199cb1de727e594f162d5616`에서 공고 20건 중 19건에 대해 검토용 구절을 구성했다. 기본 정책 260쌍과 국소 증명 정책 260쌍의 최종 판정은 각각 기준판 `00b2822`와 전부 일치했다. 두 정책 모두 완전한 조건식을 승인한 공고는 0건이었다. [등록 기록](registration.json), [동결한 두 예측의 지문](frozen-predictions.json), [같은 입력의 판정과 필드 대조](comparison.json)

## 검토 경로가 닿은 범위

| 점검 대상 | 결과 |
| --- | ---: |
| 자격 후보 구절이 있어 검토 작업을 만들 수 있는 공고 | 19/20 |
| 두 정책 사이에 문서 검토 요약이 일치한 공고 | 20/20 |
| 검토 작업 19개에 들어간 모든 역할의 구절 합계 | 283개 |
| 검토가 가능해도 전체 판정에 영향을 줄 수 있는 범위가 미확정인 공고 | 19/19 |
| 상세 공고 식별 경고와 함께 `INVALID_EVIDENCE`로 검토에 실패 | 1/20 |
| 새 검토 요약을 제외한 기존 출력 필드가 기준판과 같은 공고 | 정책별 20/20 |

검토 가능은 자격 후보 구절이 적어도 하나 있다는 뜻이다. 공고마다 올바른 구간을 모두 찾았는지 판정할 구절별 정답이 없어 문단 발견 정밀도와 재현율은 계산할 수 없다. 후보 19건에는 각주 범위 미확인 15건, 첨부 누락 및 문서 간 적용 범위 미확인 각 14건, 목록 구조 미확인 13건, 순번 미확인 12건, 목록 기호 범위 미확인 11건, 표 범위 미확인 6건, 정정 관련 범위 미확인 5건이 있었다. 빈 목록 항목과 생략된 구절이 각각 2건, 구절 수 상한에 도달한 공고가 1건이었다. 한 공고에서 여러 항목이 겹친다.

기존 구조 검증기에서 평문 전체와 제목을 확인하지 못한 공고는 19건, 근거 식별에 실패한 공고는 1건이었다. 새 검토 작업에서 수집한 구절과 기존 구조 검증기의 승인은 측정 대상이 다르다. 모델 제안 생성과 신규 모델 호출은 각각 0회였다.

## 기준판과 후보의 일치 여부

| 항목 | 기본 `off` | `scoped_necessity` |
| --- | ---: | ---: |
| 최종 판정이 기준판과 일치한 조합 | 260/260 | 260/260 |
| 두 판본에서 각각 맞힌 조합 | 104/260 | 102/260 |
| 두 판본의 유보 | 258/260 | 260/260 |
| 실제 부적격 재현율 | 2/158 | 0/158 |
| 잘못된 부적격 | 0/102 | 0/102 |
| 잘못된 적격 | 0/260 | 0/260 |
| 확정한 조건의 재현율 | 0/102 | 0/102 |
| 완전 트리 일치 | 0/20 | 0/20 |
| 미출력 또는 예측 실행 오류 | 0 | 0 |
| 예측 실행 시간, 기준판에서 후보 순서 | 0.653초 → 1.680초 | 0.364초 → 1.044초 |

원래 채점기의 모든 집계 지표가 같았다. 조건 정밀도와 적격 재현율은 분모가 0이라 산출할 수 없다. 실행 시간에는 Python 프로세스 기동과 입출력이 포함되며 판본별로 한 번씩 측정했다. 두 작업 사이의 환경 차이까지 통제한 성능 시험은 추후 과제다. [기본 정책 점수](off.scores.json), [국소 증명 정책 점수](scoped_necessity.scores.json)

## 재현 방법

출처 계열을 다시 나눈 튜닝 v2에서만 실행했다. 원본 매니페스트의 `product`를 새 체크아웃의 지문으로 교체하고 `document_review`를 추가한 별도 사본을 만들었다. 원본과 입력, 프로필, 추출 규약, 점수 구현, 규약 초안의 지문을 확인했다. 기준판 채점으로 이미 알려진 개발용 튜닝 자료다. 후보 예측 두 개의 지문을 14시 26분 34초 KST에 고정한 다음 14시 27분 KST에 채점을 마쳤다. 독립 자료는 사용하지 않았다.

Python 3.14.7로 동결 후보의 깨끗한 저장소 루트에서 실행한다. `PACKET`은 승인된 튜닝 v2의 `packet` 디렉터리 절대 경로다. 첫 단계에서는 매니페스트, 프로필, 입력 및 그 상위 디렉터리의 계열 확인서만 읽는다. [원본 매니페스트와 인계 형식](https://github.com/TooLazycat/chiron-scholarship/tree/7f10ee62a5ddc52635d38d54d3d82a2caea0257d/benchmarks/scholarship/tuning-v2)

```sh
set -eu
test "$(git rev-parse HEAD)" = d06d859873cf4912199cb1de727e594f162d5616
test -z "$(git status --porcelain)"
OUT=$(mktemp -d)
MANIFEST="$OUT/manifest.json"
python3.14 - "$PACKET" "$MANIFEST" <<'PY'
import hashlib, json, sys
from pathlib import Path
sys.path.insert(0, "scripts")
from research_tuning import product_identity
packet = Path(sys.argv[1])
raw = (packet / "manifest.json").read_bytes()
assert hashlib.sha256(raw).hexdigest() == "93f1c160a3830c2f1ab28642fcdcb686af23d1691b07b82fd974abf1daf0c7ba"
m = json.loads(raw)
receipt = (packet.parent / "FAMILY-RECEIPT.md").read_bytes()
assert hashlib.sha256(receipt).hexdigest() == m["custodian_family_check"]["receipt_sha256"]
candidate = product_identity()
for key in ("scorer_sha256", "protocol_sha256"):
    assert candidate[key] == m["product"][key]
m["product"] = candidate
m["document_review"] = "chiron.document-review/1"
with Path(sys.argv[2]).open("x", encoding="utf-8") as out:
    out.write(json.dumps(m, ensure_ascii=False, indent=2) + "\n")
PY
MANIFEST_SHA=9ba75aeb467348fbf8646073a44af66ddd778167feee3fe95fcc0adc6c5d9c67
for policy in off scoped_necessity; do
  python3.14 scripts/research_tuning.py predict --partition tuning --policy "$policy" --manifest "$MANIFEST" --manifest-sha256 "$MANIFEST_SHA" --inputs "$PACKET/inputs.json" --profiles "$PACKET/profiles.json" --output "$OUT/$policy.predictions.json"
  shasum -a 256 "$OUT/$policy.predictions.json" > "$OUT/$policy.sha256"
done
```

두 지문을 등록 기록과 대조한 뒤 같은 셸에서 채점한다. `PACKET`의 `gold.json`은 승인된 튜닝 v2 전용 파일이다. 원본 정답, 프로필, 사례별 예측은 공개 저장소에 추가하지 않는다.

```sh
for policy in off scoped_necessity; do
  python3.14 scripts/research_tuning.py score --partition tuning --policy "$policy" --manifest "$MANIFEST" --manifest-sha256 "$MANIFEST_SHA" --inputs "$PACKET/inputs.json" --profiles "$PACKET/profiles.json" --predictions "$OUT/$policy.predictions.json" --predictions-sha256 "$(cut -d ' ' -f 1 "$OUT/$policy.sha256")" --gold "$PACKET/gold.json" --output "$OUT/$policy.scores.json"
done
```

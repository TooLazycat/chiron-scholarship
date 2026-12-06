# 통합 직후의 튜닝 v2 기준선

2026년 12월 6일 `db984f95c2f33920bd65be0cc243c65f5abba917`에서 기본 정책 `off`를 다시 실행했다. 팀원이 제공한 개발용 공고 20건과 공고별 합성 프로필 13개를 고정했다. 15시 16분 9초 KST에 [제품과 입력을 등록](registration.json)하고, 18초에 [두 예측의 SHA-256](frozen.json)을 기록한 뒤 28초에 채점을 마쳤다. [통합 직전 제품](https://github.com/jhchoi0309/Project-CHIRON/tree/cd41fb656b36c6058b94fc99c13a959a6ca04ac9)과 소스 트리, 실행기, 채점기 및 규약의 지문이 같았다. 채점 집계와 본문 탐색의 공고별 결과도 일치했다.

| 확인 항목 | 실측 |
| --- | ---: |
| 본문 검토 가능 / 대표 자격 행 인용 | 19/20, 17/20 |
| 자격 행 정밀도 | 131/142 (92.25%) |
| 자격 행을 반환한 19건의 공고별 정밀도 평균 | 89.67% |
| 허용 범위를 벗어난 선택 | 7건에서 11행 |
| 구조 검증을 마친 조건의 재현율 | 0/102 |
| 완전 트리 일치 | 0/20 |
| 판정 정답 / 공고별 정확도 평균 | 104/260, 40% |
| 추가 확인 / 미출력 | 258/260, 0/260 |
| 부적격 재현율 / 잘못된 부적격 / 잘못된 적격 | 2/158, 0/102, 0/260 |

구조 검증기가 확정한 조건이 없어 조건 정밀도를 산출할 수 없다. 실제 적격과 조건부 정답도 없어 해당 재현율을 산출할 수 없다. 자격 행은 별도 개발용 주석으로 평가했다. 제공받은 평문에는 재구성한 내용이 포함됐으며 14건에 누락 첨부가 표시됐다. 관측 시각은 자료의 날짜에 0시 KST를 적용했고 판정 시각은 12월 5일 23시 59분 KST다. 신규 모델 호출과 독립 자료 접근은 0회였다. [기본 정책의 전체 집계](off.scores.json), [본문 탐색과 판본 대조](summary.json)

## 재현

Python 3.14.7을 사용한다. 깨끗한 기준 커밋의 저장소 루트에서 `PACKET`을 승인된 튜닝 v2 전용 폴더로 지정한다. 원본 패킷과 예측은 저장소 밖에 둔다. 첫 단계에서 원본 매니페스트의 사본에 현재 제품 지문만 다시 등록하고 기존 검토 경로를 선택한다.

```sh
set -eu
: "${PACKET:?개발용 튜닝 v2의 packet 폴더를 지정하세요}"
HEAD_SHA=db984f95c2f33920bd65be0cc243c65f5abba917
test "$(git rev-parse HEAD)" = "$HEAD_SHA"
test -z "$(git status --porcelain)"
OUT=$(mktemp -d)
DIR=verification/generalization-1206/sections
MAN=3105023e7416002f5b8cc1170181f5e4f9d9cc8e1d31f007ffd2725534f56e97
REF=b37e69d736d03b97385a499a323ac88c61ff4be44ce2f1eac866e672640e4b2f
python - "$PACKET" "$OUT" <<'PY'
from pathlib import Path
import hashlib, json, sys
sys.path.insert(0, "scripts")
from research_tuning import product_identity
packet, out = map(Path, sys.argv[1:])
raw = (packet / "manifest.json").read_bytes()
assert hashlib.sha256(raw).hexdigest() == "93f1c160a3830c2f1ab28642fcdcb686af23d1691b07b82fd974abf1daf0c7ba"
m = json.loads(raw)
assert hashlib.sha256((packet.parent / "FAMILY-RECEIPT.md").read_bytes()).hexdigest() == m["custodian_family_check"]["receipt_sha256"]
m.update(product=product_identity(), document_review="chiron.document-review/1")
(out / "manifest.json").write_bytes((json.dumps(m, ensure_ascii=False, indent=2) + "\n").encode())
PY
set -- --partition tuning --policy off --manifest "$OUT/manifest.json" --manifest-sha256 "$MAN" --inputs "$PACKET/inputs.json" --profiles "$PACKET/profiles.json"
python scripts/research_tuning.py predict "$@" --output "$OUT/predictions.json"
python "$DIR/score_sections.py" predict --repo . --mode candidate --alignment contiguous --commit "$HEAD_SHA" --inputs "$PACKET/inputs.json" --output "$OUT/sections.json"
shasum -a 256 "$OUT/predictions.json" "$OUT/sections.json" > "$OUT/frozen.sha256"
cat "$OUT/frozen.sha256"
```

예측 지문을 대조한 뒤 같은 셸에서 승인된 튜닝 자료만 채점한다. 채점기가 지정한 두 예측 지문과 실제 파일을 다시 대조한다.

```sh
PRED=1c27960b9dd5807eb6c52cf047a6dbe7398da0092e21aaa4d35cafc4008e2b4a
SECTION=3db3111368917c532cac1a16553a1e3ba31ea09b26113f85c4d445afd91f08d8
python scripts/research_tuning.py score "$@" --predictions "$OUT/predictions.json" --predictions-sha256 "$PRED" --gold "$PACKET/gold.json" --output "$OUT/off.scores.json"
python "$DIR/score_sections.py" score --reference "$DIR/reference.json" --reference-sha256 "$REF" --predictions "$OUT/sections.json" --predictions-sha256 "$SECTION" --output "$OUT/sections-score.json"
shasum -a 256 "$OUT/off.scores.json" "$OUT/sections-score.json"
```

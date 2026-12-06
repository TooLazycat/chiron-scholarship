# 출처 계열을 다시 나눈 튜닝 v2 기준점

2026년 12월 6일, 깨끗한 `main` `00b2822cbf606b69bf26512d8897e0136d76e9c3`에서 공고 20건과 합성 프로필 13개를 조합해 두 정책을 실행했다. 팀원이 보고한 기본 정책 104/260과 국소 증명 정책 102/260을 재현했다. 이 20건은 개발 및 튜닝에 사용한다. 독립 자료 접근과 신규 모델 호출은 각각 0회였다. [원본 인계 설명](https://github.com/TooLazycat/chiron-scholarship/blob/7f10ee62a5ddc52635d38d54d3d82a2caea0257d/benchmarks/scholarship/tuning-v2/README.md)

## 자료의 이력과 한계

- 팀원 저장소의 `data/scholarship-tuning-v1`은 `302f66e`이다. 기존 보고에 따르면 당시 규칙 엔진은 260쌍을 전부 유보해 엄격 정답 95/260, 소속 대학 요건을 뺀 보조 정답 165/260이었다. 자격 문단을 찾지 못한 공고는 10/20, 목록 구조 때문에 모델 검토가 차단된 공고는 8/20이었다. 이 수치는 당시 기록이다. [튜닝 v1](https://github.com/TooLazycat/chiron-scholarship/blob/302f66e3c6a7805fd6bc32a62bf758bc28c0f5bb/benchmarks/scholarship/tuning-v1/README.md)
- `proposal/full-document-review-20261205`의 `7f10ee6`에서 받은 v2 매니페스트, 입력, 프로필과 계열 영수증은 `49c253e`의 Git 객체와 일치했다. v1과 v2에서 공고 ID, 공식 주소와 본문이 모두 일치한 공고는 11건이다. 20건의 프로필 매핑은 v1 합성 프로필 13개와 각각 같았다. 원본 자료는 팀원 저장소에서 인계받고, 이곳에는 집계와 지문을 남긴다. [파일별 커밋, Git 객체와 SHA-256](intake.json)
- 정답 보관자는 재단과 사업명, 전국 사업의 학기, 다른 학교에서 다시 공고한 경우까지 대조했다. 기존 9건을 교체하고 개발 10건, 과거 독립 20건, 신규 독립 100건 및 보관자 측 재현율 자료 14건과 계열 중복 0건을 보고했다. 이 결과는 보관자 확인에 근거한다. 서로 다른 이름으로 같은 재원을 쓰는 사업과 문서 유사도까지 독립적으로 확인할 수는 없었다. [출처 계열 확인서](https://github.com/TooLazycat/chiron-scholarship/blob/7f10ee62a5ddc52635d38d54d3d82a2caea0257d/benchmarks/scholarship/tuning-v2/FAMILY-RECEIPT.md)
- v2에는 출처 ID 19개, 서로 다른 평문 지문 20개, 등록 계열 20개가 있다. 날짜만 기록한 자료라 관측 시각은 2026년 12월 5일 00:00 KST로 대입했고 평가는 같은 날 23:59 KST로 고정했다. 상세 수집의 스캔 영수증은 0건이다. 첨부 누락 표시가 있는 공고는 14건이며, 첨부 미확보 20항목과 과거 첨부 목록 미기록 6항목을 포함한다. 이번 실행은 전달받은 평문을 사용했다.

## 실제 실행 결과

Python 3.14.7에서 등록된 두 정책의 예측 파일을 모두 만든 뒤 14시 15분 40초 KST에 두 지문을 고정했다. 이후 개발용 v2 전용 정답 파일을 수신해 원래 지문을 대조하고 채점했다. [사전 등록](preregistration.json), [예측 지문과 실행 시간](frozen-predictions.json), [기본 정책 점수](off.scores.json), [국소 증명 정책 점수](scoped_necessity.scores.json)

| 항목 | 기본 `off` | `scoped_necessity` |
| --- | ---: | ---: |
| 판정 정확도 | 104/260 | 102/260 |
| 공고별 정확도의 평균 | 40.0% | 39.23% |
| 유보 | 258/260 | 260/260 |
| 미출력 | 0/260 | 0/260 |
| 부적격 재현율 | 2/158 | 0/158 |
| 잘못된 부적격 | 0/102 | 0/102 |
| 잘못된 적격 | 0/260 | 0/260 |
| 구조 검증기가 확정한 조건의 재현율 | 0/102 | 0/102 |
| 완전 트리 일치 | 0/20 | 0/20 |
| 예측 프로세스 경과 시간, 한 번씩 측정 | 0.653초 | 0.364초 |

실제 정답은 부적격 158쌍과 추가 확인 102쌍이다. 모두 부적격으로 답하면 158/260을 맞히고 부적격 오판은 102/102가 된다. 모두 유보하면 102/260을 맞힌다. 적격이나 조건부 가능 정답이 없어 그 두 상태의 재현율을 측정할 수 없고, 이 채점기는 조건부 가능의 오판율을 별도로 산출하지 않는다.

두 정책 모두 구조 검증이 20건 전부에서 멈췄다. `FULL_PLAINTEXT_AND_TITLE_REQUIRED`가 19건, `INVALID_EVIDENCE`가 1건이었다. 별도의 경고에는 첨부 미확보와 문서 간 범위 미확인 각 14건, 근거 충돌 4건, 상세 공고 식별 실패 1건이 있었다. 경고는 같은 공고에서 겹친다. 구조 검증기가 반환한 조건이 없어 정밀도는 미산출이다. AND, OR, NOT이 들어간 공고에서 전체 트리 일치는 각각 0/20, 0/17, 0/15였다. 예외 연결을 따로 표시한 정답은 없었다. 이 측정은 엄격한 구조 검증 결과를 대상으로 하며, 후보 구절의 발견 여부는 별도 지표가 필요하다.

공고별로 13쌍을 묶어 복원 추출한 탐색적 95% 구간은 기본 정책 24.6~56.5%, 국소 증명 정책 23.5~55.8%였다. 공고 ID 오름차순으로 나열한 정답 일치 개수 20개에서 Python `random.Random(20261206).choices`로 20개씩 10,000번 뽑았다. 정책별로 난수열을 다시 시작했다. 합계의 오름차순 250번째와 9,750번째를 260으로 나눴다. 같은 합성 프로필이 반복되며 공고 20건은 의도적으로 선별했다. 실제 사용자 전체로 확대할 근거는 부족하다.

## 재현 절차

깨끗한 기준 커밋의 루트에서 실행한다. `PACKET`은 보관자가 개발용으로 제공한 `tuning-v2/packet`의 절대 경로로 지정한다. `FAMILY-RECEIPT.md`는 그 상위 폴더에 둔다. 원래 매니페스트와 입력, 프로필을 먼저 준비하고 정답 파일은 두 예측을 고정한 뒤에만 받는다. 아래 두 블록은 같은 셸에서 순서대로 실행한다.

```sh
set -eu
test "$(git rev-parse HEAD)" = 00b2822cbf606b69bf26512d8897e0136d76e9c3
test -z "$(git status --porcelain)"
OUT=$(mktemp -d)
MANIFEST="$PACKET/manifest.json"
MANIFEST_SHA=93f1c160a3830c2f1ab28642fcdcb686af23d1691b07b82fd974abf1daf0c7ba
test "$(shasum -a 256 "$PACKET/../FAMILY-RECEIPT.md" | cut -d ' ' -f 1)" = a516f58ba7d901ac3fc941705216002e6f8cbaa2114d558bbf482d3a8dfc9d8f
for policy in off scoped_necessity; do
  python3.14 scripts/research_tuning.py predict --partition tuning --policy "$policy" --manifest "$MANIFEST" --manifest-sha256 "$MANIFEST_SHA" --inputs "$PACKET/inputs.json" --profiles "$PACKET/profiles.json" --output "$OUT/$policy.predictions.json"
  shasum -a 256 "$OUT/$policy.predictions.json" > "$OUT/$policy.sha256"
done
```

예측 지문을 보관하고 승인된 튜닝 v2의 `gold.json`을 `PACKET`에 받은 뒤 시작한다. 채점기가 매니페스트에 등록한 지문을 검사한다. 예측 파일과 정답 파일은 공개 저장소에 추가하지 않는다.

```sh
for policy in off scoped_necessity; do
  python3.14 scripts/research_tuning.py score --partition tuning --policy "$policy" --manifest "$MANIFEST" --manifest-sha256 "$MANIFEST_SHA" --inputs "$PACKET/inputs.json" --profiles "$PACKET/profiles.json" --predictions "$OUT/$policy.predictions.json" --predictions-sha256 "$(cut -d ' ' -f 1 "$OUT/$policy.sha256")" --gold "$PACKET/gold.json" --output "$OUT/$policy.scores.json"
done
```

## 새 후보 등록

깨끗한 새 후보 체크아웃에서 원래 매니페스트를 별도 파일로 복사하며 `product`만 재계산한다. 비교 대상의 입력, 프로필, 시각, 추출 규약과 채점 기준은 유지한다. 원래 실행 파일이나 예측 지문에 새 버전 표식을 덧씌우지 않는다. 추출 규약 또는 채점기를 변경했으면 별도 연구로 등록한다. 아래 예시는 기존 규약과 채점기를 그대로 사용하는 경우다.

```sh
set -eu
test -z "$(git status --porcelain)"
OUT=$(mktemp -d)
MANIFEST="$OUT/candidate.json"
python3.14 - "$PACKET/manifest.json" "$MANIFEST" <<'PY'
import hashlib, json, sys
from pathlib import Path
sys.path.insert(0, "scripts")
from research_tuning import product_identity
raw = Path(sys.argv[1]).read_bytes()
assert hashlib.sha256(raw).hexdigest() == "93f1c160a3830c2f1ab28642fcdcb686af23d1691b07b82fd974abf1daf0c7ba"
m = json.loads(raw)
candidate = product_identity()
for key in ("scorer_sha256", "protocol_sha256"):
    assert candidate[key] == m["product"][key]
m["product"] = candidate
with Path(sys.argv[2]).open("x", encoding="utf-8") as out:
    out.write(json.dumps(m, ensure_ascii=False, indent=2) + "\n")
PY
MANIFEST_SHA=$(shasum -a 256 "$MANIFEST" | cut -d ' ' -f 1)
echo "$MANIFEST_SHA"
```

후보 커밋과 새 지문을 예측 전에 저장한 뒤 첫 블록의 예측 반복문과 두 번째 블록만 실행한다. 파일마다 새 출력 폴더를 사용해 기준점의 기록을 보존한다.

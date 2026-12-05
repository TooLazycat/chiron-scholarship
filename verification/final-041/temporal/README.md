# 종료일이 시작일보다 앞서는 공고

새 공식 공고의 제품 결과를 열기 전에 합성 공고로 오류를 재현했다. 기준 제품은 4월 18일에 접수를 시작해 4월 14일에 끝난다는 문장을 읽고, 4월 16일에 이미 마감됐다고 응답했다. 같은 날 오후 2시에 시작하고 오전 11시에 끝나는 예에서도 같은 문제가 발생했다.

후보는 두 날짜의 원문, 지문과 위치를 보존하고 같은 접수 범위 안에서 순서가 확실히 뒤집히면 두 필드에 `application_end_before_start`를 기록한다. 달력에는 확정 마감을 넣지 않는다. 취소 공지가 별도로 확인됐다면 날짜가 모순되어도 취소를 안내한다. 한쪽에 날짜만 있으면 한국 달력 날짜로만 비교하고, 양쪽에 시각과 시간대가 명시돼 있으면 절대시각으로 비교한다. 시각을 모르는 같은 날에는 순서가 잘못됐다고 단정하지 않는다.

| 합성 사례 | 기준 제품 | 후보 |
| --- | --- | --- |
| 시작 전날보다 앞선 마감 | 마감으로 단정 | 접수 상태 미확인 |
| 같은 날 뒤집힌 시각 | 마감으로 단정 | 접수 상태 미확인 |
| 정상 기간을 명시한 대조군 | 공식 기간 확인 | 공식 기간 확인 |
| 잘못된 날짜와 별도 취소 공지 | 취소와 함께 잘못된 공식 마감 반환 | 취소 확인, 일정용 마감 보류 |

네 합성 사례에서 기대한 마감 상태와 일정용 마감일을 모두 반환한 건수는 1/4건에서 4/4건으로 늘었다. 거꾸로 적힌 기간 때문에 마감이라고 답한 건수는 두 사례 중 2건에서 0건으로 줄었다. 정상 기간 대조군에는 유효한 기간 하나가 들어 있다. 정정 전후 판본의 반영, 근거 철회, 모집 차수 분리와 시차는 별도 회귀 시험 6건에서 확인했다. [변경 전 관측](before.json), [변경 후 관측](after.json), [회귀 시험](../../../tests/test_availability_revisions.py)

실제 공고에서 연장일을 찾아 쓸 수 있는지는 [영남대 정정 공고 보조 검사](../generalization/README.md)에서 따로 확인했다.

## 제품별 재현

[재현기](reproduce.py)는 지정한 Git 커밋에서 제품과 합성 공고 생성 함수만 꺼내 임시 폴더에서 실행한다. 기준 제품 `8080f3b`에서 얻은 JSON은 변경 전 기록과 바이트 단위로 일치했다. 기간 검사를 고친 `cfaaf6d`와 최종 후보 `e545442`에서 각각 얻은 JSON은 모두 변경 후 기록과 일치했다.

| 비교한 파일 | 재현한 제품 | SHA-256 |
| --- | --- | --- |
| `before.json` | `8080f3b` | `0f3abcf4033e3115148b1047849b2172df04f92c3fce7fa0ce187430d3273fb9` |
| `after.json` | `cfaaf6d`, `e545442` | `6631bc7d99811832539272757ba037244a70b25c3d112d281b914843a4f84de7` |

```sh
study=verification/final-041/temporal
results=$(mktemp -d)
python -I "$study/reproduce.py" --product 8080f3b > "$results/before.json"
python -I "$study/reproduce.py" --product e545442 > "$results/after.json"
cmp "$results/before.json" "$study/before.json" && cmp "$results/after.json" "$study/after.json"
PYTHONPATH=src python -m unittest tests.test_availability_revisions -q
```

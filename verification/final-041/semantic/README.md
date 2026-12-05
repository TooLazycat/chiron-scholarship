# 여러 자격 근거를 한 조건식으로 묶을 수 있는가

합성 공고 8건에서 기준 제품은 개별 구절의 뜻을 확인한 뒤, 관계가 확정되지 않은 3건까지 모두 충족해야 하는 조건식으로 묶었다. 후보는 세 건 모두 원문 구절의 판정을 유지하고 전체 조건식은 유보했다. 나머지 5건의 판정은 같았다. 8건은 결함을 재현하고 수정 범위를 살피기 위한 사례다. [기준 측정](before.json), [후보 측정](candidate.json)

| 합성 입력 | 기준 `87bf217` | 후보 `e545442` |
| --- | --- | --- |
| 재학생과 휴학생을 각각 신청 대상으로 적은 두 표제 | 두 조건을 모두 요구 | 두 구절을 확인하고 관계는 유보 |
| 두 표제 사이에 ‘또는’이 있는 공고 | ‘또는’을 누락하고 두 조건을 모두 요구 | ‘또는’을 원문 위치와 함께 보존하고 전체 조건식은 유보 |
| 본문의 재학 조건과 첨부의 국적 조건 | 두 조건을 모두 요구 | 각 문서의 원문을 확인하고 같은 지원 유형에 적용되는지는 유보 |
| 같은 본문에 적힌 지원 자격과 필수 조건 | 두 조건을 모두 요구 | 같음. 전체 요건의 완전성은 미확인 |
| ‘다음 중 하나’와 종료 경계가 있는 두 항목의 번호 목록 | 두 조건 중 하나, 전체 요건 확인 | 같음. 모델이 항목을 뒤집어서 제시해도 원문의 순서와 선택 구조를 복원 |
| 본문에 링크만 있는 첨부 | 첨부 확인까지 유보 | 같음 |
| 적용 대상이 불명확한 면담 예외 | 전체 조건식 유보 | 같음 |
| 재학생을 적은 구절에서 한국 국적을 제안 | 인용과 제안의 의미 불일치 | 같음 |

‘또는’ 한 줄을 확보해도 두 구절 이외의 대상이나 예외가 있는지는 아직 알 수 없다. 이번 변경은 인접한 두 표제에서 접속어를 따로 남긴다. 전체 조건을 확정하는 번호 목록에는 기존처럼 상위 문구, 각 항목, 목록의 끝을 식별할 근거가 필요하다. [제품 회귀 검사](../../../tests/test_hybrid_join_scope.py)

## 실제 공고의 채택 유보

개발 공고 10건에서 보완 요청을 발급한 5건의 요청 지문과 모델 최초 응답 지문이 일치했다. 후보에서 형식 검증 5/5, 런타임 검증 5/5, 의미 검증 채택 0/5였다. 7개 구절 중 4개는 제안의 의미를 원문에서 입증하지 못했고, 3개에는 모델이 해석을 제안하지 않았다. 규칙만 사용했을 때와 비교해 개인별 판정 70개와 공고별 근거 목록 10개가 모두 같았다. 재생 중 모델 호출은 0회였다. [기관별 구절, 예외, 대안과 첨부 부재 분석](../baseline/README.md), [최초 응답과 원래 채점 내역](../../readiness-041/hybrid/README.md)

## 재현

후보 저장소에서 기준의 제품 소스만 새 임시 폴더로 추출한다. 두 실행은 동일한 합성 입력과 제안을 사용한다. 각 결과에는 검증 모듈 두 개와 공고별 본문의 SHA-256이 있다.

```sh
scratch=$(mktemp -d)
git archive 87bf217 src/chiron | tar -x -C "$scratch"
python verification/final-041/semantic/probe.py --engine "$scratch" > "$scratch/before.json"
python verification/final-041/semantic/probe.py --engine . > "$scratch/candidate.json"
cmp verification/final-041/semantic/before.json "$scratch/before.json"
cmp verification/final-041/semantic/candidate.json "$scratch/candidate.json"
PYTHONPATH=src python -m unittest tests.test_hybrid_join_scope tests.test_hybrid_year_scope tests.test_hybrid_extraction tests.test_rc5_hybrid_policy
```

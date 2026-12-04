# 조건 해석과 모델 제안 검증

팀의 [PR 21 추출 프롬프트](https://github.com/jhchoi0309/Project-CHIRON/blob/5ca95c1/benchmarks/scholarship/real-notices/extraction-prompt.ko.md)와 [실제 소스 차이](https://github.com/jhchoi0309/Project-CHIRON/commit/58b4ca2)를 검토했다. 모델에 넘기는 자료는 최신 공고 한 건의 인용문으로 한정하고, 모델이 반환한 각 주장에는 같은 원문의 프로그램, 역할, 인용 위치, 과제 해시가 있어야 한다. 사용자 프로필은 이 단계에서 쓰지 않는다.

| 항목 | 팀 초안 | v0.4.0 실행 계약 |
| --- | --- | --- |
| 구간의 하한 | 일부 예시가 하한을 없애고 상한만 남김 | 적힌 두 끝을 모두 보존한다. 범위와 같은 척도, 기간, 단위를 가진 두 개의 닫힌 비교만 서로 바꿔 쓸 수 있다. |
| 성적 | 백분위 계열은 미지원, 복합 사례에 평점과 백분위가 함께 등장 | 원문이 평점, 백분위, 100점 만점 점수 중 무엇을 명시했는지 구분한다. 평점 만점이나 성적 산정 기간을 추정하지 않는다. |
| 신분과 자격 | 국적 또는 장애인이면 미지원으로 기록 | 명시된 국적 또는 장애 등록 사실을 조건으로 나타낼 수 있다. 국적을 국내 거주나 학교 소재지에서 추정하지 않는다. |
| 여러 줄 인용 | 추출 값이 합쳐진 인용 안에 나오면 순번을 부여 | 각 원문 줄을 같은 위치의 추출 값과 대조한다. 같은 역할과 프로그램이 각 줄에 명시되어야 한다. 위치는 저장 인용 안의 줄 번호다. 별도의 목록 구조 근거가 없다면 여러 줄의 결합 관계는 미확정이다. |
| 예외와 우대 | 역할을 원문과 같이 반환 | 우대는 필수 판정에 넣지 않는다. 제외는 한 번만 부정하고 면제 범위가 불명확하면 판정을 보류한다. |
| 모델 해석 | 근거를 옮겨 심사를 요청 | 인용문에 하한, 상한, 단위와 양 끝 포함 여부가 모두 적혀 있으면 독립 규칙으로 제안을 검증할 수 있다. 규칙이 의미를 확인하지 못한 주장은 이유만 남기고 자격 판정에 쓰지 않는다. |

합성 반례는 하한 누락, 학기 변경, 척도 혼동, 예외, 원문 개정, 다른 프로그램, 인용 순서 변경을 포함한다. 별도 시험에서는 단독 규칙이 처리하지 못하는 ‘하한 3구간, 상한 8구간 (양 끝 포함)’을 제안으로 주고 원문 심사가 두 끝을 확인하는 과정을 재현했다. 해당 문장의 조건을 검증하고 나서도 공고 전체의 완전성은 확인 필요로 남았다. 이 시험의 제안은 사람이 작성한 고정 입력이다. [계약 시험](../../../tests/test_condition_proposal_contract.py)

팀 개발 공고 10건의 입력 SHA-256은 `b32ce722acdc370ba00c85d37d854b9792e5b37540eb1ad10a02bcfda8105019`이다. 기록에 적은 코드로 실행했을 때 5건이 인용 해석을 요청했고 나머지는 구조 또는 추가 근거를 요구했다. 7개 합성 프로필과의 70쌍은 모두 `NEEDS_VERIFICATION`이었다. 실제 모델 호출은 0회다. 각 공고의 차단 이유와 코드 해시는 [실행 기록](hybrid-public-task-probe.json)에 있다. 모델 응답을 비교하는 실험은 이 측정과 따로 기록한다.

현재 작업 트리에서 아래 명령으로 계약을 확인할 수 있다. 공개 개발 입력만 사용하며 정답 파일은 필요하지 않다.

```sh
git show research/team21-snapshot:benchmarks/scholarship/real-notices/development.real.inputs.json > /tmp/chiron-public-input.json
PYTHONPATH=src python3 benchmarks/scholarship/evaluate.py predict --input /tmp/chiron-public-input.json --engine-root . --experiment-id source-bound-contract-040 --method rules --emit-tasks --output /tmp/chiron-public-prediction.json
PYTHONPATH=src python3 -m unittest tests.test_condition_proposal_contract tests.test_hybrid_extraction tests.test_hybrid_year_scope tests.test_rc5_hybrid_policy
```

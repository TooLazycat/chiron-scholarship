# 자격 근거의 판정 시각 재현

기준 커밋은 `00b2822cbf606b69bf26512d8897e0136d76e9c3`이고 트리는 `0a1d00340c044a898eeaa12ea3ac99cf67f90694`이다. 기존 합성 통제 두 파일과 실행기를 고정해 수정 전에 먼저 실행했다. 결과가 기존 `verification/scoped-eligibility/controls/results.json`과 바이트 단위로 일치했다. 원본 기대값과 과거 결과를 변경하지 않았다.

## 최종 보강판과 첫 구현의 차이

아래 전후 표와 파일별 지문은 최초 시간 수정 실험이다. [기준](before.json), [첫 구현](after.json), [보강판](final.json)을 따로 보존했다. 첫 구현 `d06d859`의 출력은 수정 실험과 바이트 단위로 같았다. 최종 `cd41fb6`의 SHA-256은 `f511381446224b246eaf637a2025ef598645c8d81de7f186cb8c0133f8106d05`다.

보강판도 기본 정책의 오탈락이 0/11이다. 두 실험 정책에서는 `known-required-and-unrelated-document`를 추가 확인으로 돌려 거절 성공이 각각 1/2에서 0/2가 됐다. 기존 실행기의 프로필에 `qualification_as_of`가 없다. 조회일로 그 값을 채우던 동작을 제거했다. 명시된 기준일이 있는 양성 테스트와 이 통제를 구분한다. 원본 기대값은 보존했다. [첫 패치의 환경과 지문](temporal.json)

## 고정 반례와 첫 구현의 결과

`unavailable-at-evaluation`은 2026년 11월 28일 15시 KST에 관측한 재학생 모집 공고다. 16시 판정에서는 18시에 저장된 휴학 기록을 볼 수 없다. 기존 기본 정책은 기록의 학기와 유효 기간을 확인했으나 저장 시각을 확인하지 않아 지원 불가로 판정했다. 수정 후 이 사례만 `INELIGIBLE`에서 `NEEDS_VERIFICATION`으로 바뀌었다. 원문 지문과 공고 버전은 모두 같았다.

| 정책 | 거절 금지 사례에서 잘못 거절한 수, 전후 | 증명으로 거절한 양성 통제, 전후 |
| --- | --- | --- |
| `off` | 1/11 → 0/11 | 0/2 → 0/2 |
| `publisher_proof` | 0/11 → 0/11 | 1/2 → 1/2 |
| `scoped_necessity` | 0/11 → 0/11 | 1/2 → 1/2 |

실험 정책은 계속 꺼져 있다. `scoped_necessity`에서 나온 한 건은 기존 `publisher_proof`의 증명이다. 새 범위 증명은 0건이다. 이 합성 통제에서는 실공고 정확도나 독립 평가 개선을 추정할 수 없다.

## 판정 경계와 한계

- 명시한 판정 시각과 같은 순간까지의 시간대가 있는 자격 기록만 채택한다. 관측 시각은 절대 시각으로 비교하고 적용일은 한국 시각으로 계산한다. 날짜만 지정한 준비 상태 조회는 기존대로 한국 시각 자정이 기준이다. 날짜로 자격 목록을 조회하는 기능은 기존 유효 기간 조회 방식을 유지한다.
- 소유자와 기록 ID가 같은 버전 중 그때 확인할 수 있는 최신 버전을 조회한다. 현재 권한과 연결 증거의 유효성을 먼저 지키며 철회, 미확인 또는 시각 불명인 버전을 넘어 과거 값을 복원하지 않는다. 입력으로 받은 단일 스냅숏에 이전 버전이 없다면 추정하지 않는다.
- 공고별 진행 정보에서 미래의 갱신은 제외한다. 진행 이력을 소급 복원하지 않는다. 저장 시각 정보가 없는 기존 단순 프로필과 외부에서 받은 진행 상태는 호출자가 제공한 스냅숏으로 취급한다. 공고 원문 전체의 과거 상태를 되돌리는 기능은 없다.
- 첫 회귀 검사 41건 중 장학금 수령 시나리오 한 건이 실패했다. 기기 현재 시각에 저장한 수령 기록을 과거의 고정 판정 시각에 사용하던 테스트였다. 선정과 실제 수령의 기록 시각을 명시하고 수령 전후를 각각 검증했다. 수정 후 아래 63건과 변경 파일의 Ruff 검사, 서식 검사를 통과했다.

## 재현 방법

저장소 루트에서 개발 의존성을 설치한 환경을 사용한다. 기준 커밋과 수정본에서 각각 첫 명령을 실행한다. 결과는 UTF-8과 LF 기준으로 비교한다.

```sh
python verification/scoped-eligibility/controls/run_controls.py > controls.json
PYTHONPATH=src python -m unittest tests.test_qualification_snapshot tests.test_qualification_records tests.test_qualification_readiness tests.test_research_rejection_proof tests.test_scoped_necessity tests.test_temporal_readiness tests.test_qualification_mcp tests.test_copilot_qualification_preparation tests.test_readiness_application_windows tests.test_scoped_section_requirements
```

기준 결과의 SHA-256은 `0c597df43d78cc7e4f1b183beb9340168381997b32e486c584a3533bab6d98dd`이고 수정 후 결과는 `b162ec5f00b68e2990f60d84a05af14533da63cdefca56d9239426f2dbc0b417`이다.

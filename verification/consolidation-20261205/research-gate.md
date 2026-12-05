# 연구 PR #34 통합 전 재검증

2026년 12월 5일, 원격 기준 `f9024f41f2d3757095b15e35915ecac9878c7112`과 연구 PR `ab2197ccaf51f7dea4bd27de775e87974cba8415`를 깨끗한 별도 체크아웃에서 비교했다. 연구 Git 트리는 `2d3acafc5b68c9b2b732324250a2f08d348c6870`이다.

| 검사 | 확인한 결과 |
| --- | --- |
| 기본 수집과 자격 응답 | 고정 개발 10공고 70쌍과 기존 합성 10공고 30쌍에서 소스별 기본 수집 스냅샷과 `eligibility`, `assess_readiness`의 전체 JSON 응답이 각각 동일했다. 입력과 정규 JSON SHA-256은 영수증에 있다. |
| 기본값 | 두 판정 진입점의 `rejection_policy`는 `off`, `extract_detail`의 `capture_necessity`는 `False`였다. |
| 전체 통합 게이트 | macOS 27.2.1 arm64, Python 3.14.7에서 891개 중 888개 통과. Linux 확장 속성 시험 1개와 Windows DACL 시험 2개는 OS 조건으로 생략했다. 실패와 예상 밖 생략 0개. Ruff, 문서 245개, 내부 링크 2,639개, 신규 Git 객체 82개 검사를 통과했다. |
| 연구 및 호환성 집중 회귀 | 39개 전부 통과했다. 스키마 이관과 실패 롤백, 동결 상태, 권한 유지와 회전과 철회, MCP stdio 및 HTTP 계정 분리 및 연구 반례를 포함한다. MCP SDK는 1.30.0이었다. |
| GitHub 호환성 | 같은 연구 head에서 Ubuntu 22.04, macOS 15, Windows 2025 세 작업이 성공했다. wheel 설치, 고정 v0.3.3 합성 데이터 이관, 권한 및 클라이언트 설정 확인, 합성 지원서 실행이 범위다. [GitHub 실행](https://github.com/jhchoi0309/Project-CHIRON/actions/runs/47512505477) |

기본 응답의 비교는 프로필, 원문 판본, 평가 시각을 동일하게 유지하고 공개 개발 입력과 기존 합성 입력만 읽었다. 추가 모델 호출과 독립 평가 실행은 0회였다. 전체 회귀의 실행 환경은 macOS였다.

## 재실행

프로젝트의 개발 의존성과 Ruff를 준비한다. 깨끗한 연구 head에서 실행한다. 게이트 영수증 경로는 체크아웃 밖의 새 파일을 지정한다.

```sh
python scripts/integration_gate.py check --base f9024f41f2d3757095b15e35915ecac9878c7112 --ruff ruff --receipt ../pr34-integration.json
```

인수인계 문서가 포함된 main의 저장소 루트에서 두 버전의 기본 응답을 다시 대조한다. `BASE_CHECKOUT`에 위 기준 커밋, `PR_CHECKOUT`에 연구 head의 깨끗한 체크아웃을 지정한다. `DEV_INPUT`은 고정된 공개 개발 입력 `development.real.inputs.json`이다. 파일 지문이 다르면 실행기가 종료한다.

```sh
python verification/consolidation-20261205/verify_default_parity.py --baseline "$BASE_CHECKOUT" --candidate "$PR_CHECKOUT" --development-input "$DEV_INPUT"
```

집중 시험 목록과 개별 운영체제의 실제 검사 범위는 [검증 영수증](research-gate.json)에 기록했다.

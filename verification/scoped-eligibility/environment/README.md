# 연구 제품의 회귀 및 호환성

연구 제품 `c1635ee0f12cc0b4561c873a9328d3c7073b3d89`의 깨끗한 체크아웃에서 39개 테스트가 모두 통과했다. 실패와 생략은 각각 0개였다. macOS 27.2.1 arm64, CPython 3.14.7, MCP SDK 1.30.0에서 임시 홈과 데이터 디렉터리를 쓰고, 실행 전후의 Git 커밋과 작업트리를 대조했다. 전체 Git 트리는 `74ba172f7ed4adad87d47c17c6fff0bdf61614fc`다.

| 확인 범위 | 통과 / 실행 |
| --- | ---: |
| 기존 `publisher_proof` 증명의 예외, 대안, 철회, 시점, 개정 | 12/12 |
| 국소 필수 조건의 반례와 이전 판정 경로 | 5/5 |
| 섹션 경계, 신청자 집단, 논리 관계와 예외 인용 | 8/8 |
| 합성 튜닝 입력의 분리, 지문과 중복 판본 검사 | 6/6 |
| 스키마 이전, 실패 시 롤백, 동결 상태와 기존 권한 보존 | 4/4 |
| 권한 회전과 철회, stdio 프로필 재연결, 두 SDK 클라이언트의 HTTP 비교 및 계정 분리 | 4/4 |

실제 공개 함수 `eligibility`와 `assess_readiness`는 모두 `rejection_policy="off"`로 시작했다. `extract_detail`의 `capture_necessity` 기본값은 `False`였다. 실행한 테스트 39개의 ID, 소스 지문, 생략 및 실패 목록을 영수증에 담았다. 영수증 SHA-256은 `c7778c9935620f818ee1febde6f9ba6272398407cf5c43e355db65d82c88dcea`다. [제품 고정 회귀 영수증](targeted-regression.json)

이 검사는 연구 제품의 변경 경로와 호환성을 확인한다. 게시된 v0.4.0 wheel을 사용한 DB 이전 및 복원 시험과 원본 포크의 환경 실패 비교는 이전 커밋에서 수행했다. [이전 검증 범위와 영수증](../../eligibility-generalization/environment/README.md)

동결 제품의 전체 회귀는 891개를 수집해 888개가 통과했다. macOS에서 실행할 수 없는 Linux 확장 속성 1개와 Windows 권한 2개를 생략했다. 실패와 예상 밖 생략은 0건이었다. [제품 전체 검사 기록](product-integration.json)

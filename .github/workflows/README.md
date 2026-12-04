# 비공개 검증 워크플로

| 워크플로 | 실행 조건과 기록 |
| --- | --- |
| `verify-022-once.yml` | 지정 rc1 검증 브랜치에서 워크플로 파일을 바꿀 때 실행되는 당시 설정입니다. [실행 기록](../../verification/run-46162002022.md) |
| `compatibility.yml` | 명시적으로 수동 실행할 때 세 운영체제의 설치와 MCP 프로토콜을 시험합니다. [입력과 결과](../../docs/platforms/ci.md) |
| `rc2-collection.yml` | `verify/v0.2.2rc2-collection`에 승인된 요청 파일을 추가할 때 Ubuntu 러너 1대에서 직접 수집을 시험합니다. [rc2 실행 범위](../../docs/RELEASE-0.2.2rc2.md) |

`main`의 일반 커밋과 PR 병합에는 위 세 워크플로의 자동 실행 조건이 없습니다. 추가 CI는 장비별 결과와 무료 사용량을 확인한 뒤 별도로 승인받습니다.

`bemyagent-image-check.yml`은 build.6 브랜치와 2026년 12월 4일 통합 브랜치에 푸시된 커밋으로 Linux 이미지를 시험한다. 공개 저장소의 표준 Ubuntu 러너에서 컨테이너의 루프백 주소로 도구를 호출한다.


`copilot-040.yml`은 지원서 소스 및 평가 경로가 바뀐 PR에서 Ubuntu, Windows와 macOS의 설치 wheel을 시험한다. 원래 공개판으로 만든 데이터를 이전한 뒤 기존 권한, 지원서 파일, 합성 Chromium 양식과 제출 전 정지를 대조한다. Linux의 확장 속성과 Windows의 접근 제어 목록은 각 운영체제에서 확인한다. [워크플로](copilot-040.yml), [후보별 검증 기록](../../verification/copilot-040/rc1-packaging/README.md)

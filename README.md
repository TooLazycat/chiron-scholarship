# PROJECT CHIRON

**v0.3.0rc6 개발 후보 | Document-grounded Semantic Reasoning & Hybrid Verification**

공개 설치 버전은 v0.3.0rc2입니다. rc6 개발 후보에서는 장학 공고의 ‘모두 충족’과 ‘하나 이상 충족’을 각 표제와 목록 항목에 연결해 자격을 대조합니다. 추가 공고나 빠진 첨부가 있으면 확인할 원문을 표시합니다. [rc6 개발과 검증](docs/RELEASE-0.3.0rc6.md) [공개 설치 방법](docs/AGENT-INSTALL.md)

Autonomous Career Intelligence System

CHIRON은 대학생이 장학금과 교내 근로, 공모전, 인턴 공고를 찾고 지원을 준비할 때 쓰는 개인용 AI 도구입니다. 검색 결과에서 공식 원문과 마지막 확인 시각을 볼 수 있습니다. 개인 모드를 승인하면 자신의 컴퓨터에 기록한 학적과 경험을 바탕으로 자격을 대조하고 지원서에 쓸 경험을 꺼낼 수 있습니다.

## 내 AI에 설치

파일과 터미널을 사용할 수 있는 AI 에이전트에 다음 메시지를 보내세요.

```text
https://github.com/jhchoi0309/Project-CHIRON

이 저장소의 CHIRON 스킬과 MCP를 설치하고 현재 사용 중인 AI에 연결해 줘.
```

이미 설치한 경우에는 같은 저장소 링크와 함께 “CHIRON을 최신 검증 버전으로 업데이트해 줘. 기존 개인 데이터를 보존하고 정상 작동 여부까지 확인해 줘.”라고 요청하세요. 에이전트는 기존 설치를 확인한 뒤 공식 릴리스를 선택합니다. 개발 후보를 검증할 때는 “rc6 개발 후보를 별도 환경에서 검증해 줘”라고 명시하세요. [버전 선택과 데이터 보존](docs/UPDATE-AND-UNINSTALL.md)

**English:** “Install the CHIRON skill and MCP from this repository. Configure it for my current AI client and verify that it works.” [English installation](docs/installation/EN.md)

에이전트는 설치할 버전과 현재 앱을 확인하고 그 앱에 필요한 설정을 보여 줍니다. 설치가 끝나면 한글로 장학 공고를 검색하고 같은 공고의 상세와 근거를 확인합니다. 앱에서 재시작이나 로컬 도구 사용 승인을 요청할 수 있습니다. 에이전트는 공식 GitHub Releases에서 해당 버전의 설치 ZIP을 받아 검증합니다. 오프라인에서는 별도로 받은 공개용 ZIP과 SHA-256으로 시작할 수 있습니다. 전체 공고 표본을 포함한 개발 검증 키트는 따로 관리합니다. [공식 다운로드](https://github.com/jhchoi0309/Project-CHIRON/releases/tag/v0.3.0rc2), [후보 배포 상태](docs/RELEASE-0.3.0rc2.md), [설치 절차](docs/AGENT-INSTALL.md)

| 사용 환경 | 연결 경로 |
| --- | --- |
| Codex, Claude Code, Gemini CLI | 에이전트가 해당 앱 하나에 로컬 MCP와 스킬을 등록합니다. Gemini CLI는 사용 계정의 지원 범위를 확인합니다. |
| Google Antigravity | Antigravity 앱, IDE 또는 CLI에 맞는 플러그인이나 로컬 MCP 설정을 선택합니다. 실제 앱 호출 결과는 별도 기록합니다. |
| ChatGPT Desktop 또는 Work, Claude Desktop | 지원되는 로컬 플러그인 또는 Claude Desktop 확장 파일을 엽니다. 로그인과 설치 승인은 해당 앱에서 진행합니다. |
| 웹과 모바일 대화 | 로컬 파일 실행 권한이 있는 에이전트나 지원되는 원격 연결이 필요합니다. |

Windows, macOS, Linux용 진입점을 제공합니다. 실기 검증 결과는 운영체제와 앱별로 확인하세요. [한국어 설치](docs/INSTALLATION.md), [앱별 조건](docs/NATIVE-AI-CONNECTION.md), [실기 검증표](docs/TESTING-MATRIX.md)

## 설치한 뒤 물어보기

- “CHIRON에서 장학 공고를 하나 찾아줘. 시험 예시인지 실제 공고인지 알려 주고, 실제 공고라면 공식 원문과 확인 시각도 보여줘.”
- “이 장학금의 필수 자격과 우대 조건을 구분하고, 근거가 빠진 조건을 알려줘.”
- 개인 모드를 승인한 뒤 “내가 확인한 경험으로 이 공고의 지원서에 쓸 소재를 정리해 줘.”

공개 배포본의 첫 검색은 ‘[합성 예시] 장학금 검색 연습’ 한 건으로 시험합니다. 예시 주소는 example.org이며 공식 출처, 실제 지원 자격과 지급액은 미확인입니다. 과거 관측 218건은 팀의 전체 검증 키트에 따로 보존합니다. 오늘도 신청할 수 있는지는 해당 공고의 모집 기간과 최근 원문 확인 상태를 함께 살펴야 합니다. Scholarship Mode에서는 장학금, 생활비 지원, 교내 근로의 자격과 근거를 대조합니다. [장학금 시연](docs/SCHOLARSHIP-MVP.md), [수집과 근거](docs/LIVE-COLLECTION.md)

## 내 기록은 어디에 남나요?

같은 운영체제 계정에서 허용한 앱들은 한 CHIRON Core와 한 데이터 폴더를 사용합니다. 공개 공고와 개인 기록은 별개의 SQLite 파일에 보관합니다. 프로필, 작업 상태와 인수인계는 JSON, Markdown과 JSONL로 내보낼 수 있습니다. 앱마다 개인 자료 읽기 또는 쓰기를 따로 허용합니다. 모델에 돌려준 정보에는 그 AI 서비스의 데이터 처리 정책이 적용됩니다. [저장소와 백업](docs/LOCAL-MEMORY.md), [보안](SECURITY.md)

## 개발과 검증

팀 검증 대상은 rc6 제품 커밋 `5f52167`입니다. Ryzen Windows 데스크톱, MSI PS63 Windows 노트북, Ubuntu VM에서 쓸 요청문과 명령을 장비별로 정리했습니다. 독립 평가 20건의 결과는 정답 담당자가 채점한 뒤 기록합니다. [장비별 실행 방법](docs/DEVICE-VERIFICATION.md), [팀 검증 인수인계](verification/rc6-validation/README.md)

2026년 12월 1일 v0.3.0rc2를 GitHub 사전 릴리스로 게시했습니다. MacBook Air M1에서 회귀 시험 377개 중 375개가 통과했고, 나머지 2개는 Windows와 Linux 전용입니다. 실제 앱 호출은 9개 조합 중 macOS의 Codex CLI 한 곳에서 확인했습니다. 모델의 자연어 도구 선택과 독립 장학금 20건 평가는 남아 있습니다. [rc2 검증 결과](verification/v030rc2/README.md), [이전 후보 기록](verification/v030rc1/README.md), [남은 검증](KNOWN_ISSUES.md)

핵심 엔진은 수집, 원문 근거, 자격 평가, 개인 메모리와 지원 준비를 담당합니다. 로컬 stdio와 선택형 HTTP 어댑터가 같은 기능을 호출합니다. 설치, 복구와 제거는 운영 코드에서 분리했습니다. [구조와 모듈 그림](ARCHITECTURE.md), [업데이트와 제거](docs/UPDATE-AND-UNINSTALL.md), [개발자 온보딩](ONBOARDING.md), [기여 안내](CONTRIBUTING.md), [로드맵](ROADMAP.md)

외부 구성요소와 공고 자료에는 각 출처의 이용 조건이 적용됩니다. 저장소에는 프로젝트 전체에 대한 공개 소프트웨어 라이선스가 명시돼 있지 않습니다. [권리와 재배포 범위](THIRD_PARTY_LICENSES.md)

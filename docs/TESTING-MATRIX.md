# 운영체제와 AI 클라이언트 검증

2026년 11월 28일에 v0.2.1rc1을 독립 체크아웃에서 재측정하고 v0.2.2rc1의 실제 배포 형식으로 교차 업데이트했습니다. macOS arm64에서 설치와 MCP 통신을 확인했고 실제 Codex CLI의 16개 시나리오가 통과했습니다. 필수 3개 운영체제 중 설치·프로토콜을 확인한 곳은 각각 1곳, 9개 클라이언트 조합 중 실제 클라이언트를 확인한 곳은 1곳입니다. 제품별 모델의 자연어 도구 선택을 확인한 조합은 0개입니다. [기준 실측](../benchmarks/operational/baseline_021_022.json), [9개 환경과 실행 가능성](../benchmarks/operational/platform_022.json), [v0.2.1 출하 당시 행렬](../benchmarks/compatibility/matrix.json)

| 단계 | 통과에 필요한 관측 |
| --- | --- |
| L1 | 대상 운영체제·CPU의 실제 Python에서 CHIRON core를 설치하고 실행 |
| L2 | 같은 대상의 MCP 서버 프로세스에서 초기화, 도구 목록 및 실제 호출 성공 |
| L3 | 해당 제품 클라이언트가 설치된 CHIRON을 등록하고 실제 도구 호출 및 결과를 처리 |
| L4 | 해당 제품의 실제 AI 모델이 자연어 요청에서 적절한 CHIRON 도구를 선택하고 결과를 활용 |

| ID | 클라이언트 | 운영체제·CPU | L1 | L2 | L3 | L4 |
| --- | --- | --- | --- | --- | --- | --- |
| C01 | Codex | Windows 11 x64 | BLOCKED | BLOCKED | BLOCKED | BLOCKED |
| C02 | Codex | macOS arm64 | PASSED | PASSED | PASSED | 미측정 |
| C03 | Codex | Ubuntu x64 | BLOCKED | BLOCKED | BLOCKED | BLOCKED |
| C04 | Claude Code | Windows 11 x64 | BLOCKED | BLOCKED | BLOCKED | BLOCKED |
| C05 | Claude Code | macOS arm64 | PASSED | PASSED | BLOCKED | BLOCKED |
| C06 | Claude Code | Ubuntu x64 | BLOCKED | BLOCKED | BLOCKED | BLOCKED |
| C07 | Gemini CLI | Windows 11 x64 | BLOCKED | BLOCKED | BLOCKED | BLOCKED |
| C08 | Gemini CLI | macOS arm64 | PASSED | PASSED | BLOCKED | BLOCKED |
| C09 | Gemini CLI | Ubuntu x64 | BLOCKED | BLOCKED | BLOCKED | BLOCKED |

macOS 27.2.1 arm64에서 CPython 3.12.16, 3.14.7, 3.15.2를 각각 검사했습니다. 같은 호스트의 L1·L2 결과는 Mac 세 행이 공유합니다. 실제 Codex CLI 0.171.0은 Python 3.14.7과 로컬 app-server로 호출했고 모델 요청은 0회였습니다. Python 3.13은 PATH, python.org 프레임워크, Homebrew, pyenv, uv, asdf 및 mise에서 실행 파일을 찾지 못해 미검증입니다. Claude Code와 Gemini CLI도 표준 경로에서 찾지 못했습니다.

Windows 11 및 Ubuntu 게스트를 실행할 로컬 관리자·VM 설치 흔적은 검사한 경로에서 발견되지 않았습니다. 원격 CI는 별도 승인 대상이며 이번 점검에서 실행한 작업은 0건입니다. Windows Server와 WSL의 결과는 Windows 11 x64 실기 분모와 별도로 기록합니다. [환경별 관측과 제한](../benchmarks/operational/platform_022.json), [CI 운영](platforms/ci.md)

## 동결 소스 회귀

측정한 엔진 커밋은 `b6da57d4cad12519fb00adf38c0b16a8ab3d3bbd`입니다. CPython 3.12.16, 3.14.7, 3.15.2 각각에서 후보 305개를 실행해 core 272개 통과·33개 스킵, 전체 SDK 303개 통과·2개 스킵이었습니다. SDK에서 건너뛴 두 시험은 Windows와 Linux 권한 전용입니다. 같은 세 SDK에서 이전 248개 테스트 원본을 후보 구현에 적용해 각각 246개 통과·2개 스킵을 확인했습니다. 9회 실행의 실패는 0개였습니다. 기준 공고 218건에 `freshness`가 추가됐고 기존 근거 376개와 변경 이력 221개는 일치했습니다. [독립 검증 원자료](../benchmarks/operational/candidate_022.json), [재실행 절차](../benchmarks/operational/BASELINE.md)

## C02의 16개 시나리오

| 번호 | 실행한 절차와 통과 조건 |
| --- | --- |
| 01–02 | 새 임시 계정 폴더, 데이터 폴더, 런타임에서 공식 해시를 검사한 MCP 의존성 전체를 오프라인으로 설치. 설치된 Python에서 SDK와 선택 파서 로딩 |
| 03–06 | 실제 Codex에 stdio 등록, 서버 프로세스 실행, 프로토콜 초기화와 공개 도구 7개 검색 및 호출 |
| 07–09 | 한국어 장학 검색, 상세와 원문 근거 대조, 218개 ID 및 URL 전체 페이지 대조. 저장된 robots 차단 사례가 조회 실패로 보존됨 |
| 10–12 | 별도로 허용한 개인 연결에서 합성 프로필 등록, 경험 확인, 공고 추천과 사실 근거를 갖는 자기소개서 초안 저장 |
| 13 | 실제 Codex 프로세스를 재시작하고 같은 계정에서 초안 및 메모리 재조회 |
| 14 | 동일 wheel 재설치. 활성 세대와 CHIRON 등록이 1개이고 기존 설정과 프로필이 동일 |
| 15 | 기존 배포 wheel 0.2.1rc1을 설치한 뒤 0.2.2rc1 ZIP으로 업데이트. 각 시점의 패키지 30개를 비교해 certifi 2026.7.22에서 2026.11.20으로 변경된 것을 확인. 공개 ID·URL 218쌍, 클라이언트 실행 경로, 합성 프로필 유지 |
| 16 | CHIRON 해제 후 기존 타 서버 설정이 바이트 단위로 동일. 공고 218개와 합성 프로필 보존 |

Codex app-server의 실제 도구 호출 API로 도구를 지정했습니다. 모델이 자연어에서 스스로 이 도구를 선택하는 동작, 로그인 대화와 UI 승인은 미검증입니다. 전체 과정을 임시 계정으로 수행했고 모델 호출 비용은 0입니다. [0.2.1→0.2.2 설치 전주기](../benchmarks/operational/codex_update_022/installed-lifecycle.json), [실제 클라이언트 호출](../benchmarks/operational/codex_update_022/client-registration.json), [기존 버전 기준과 4개 이관 경로](../benchmarks/operational/baseline_021_022.json)

## 같은 Mac에서 측정한 설치 버전별 응답 시간

두 버전을 각각 설치하고 같은 표본 218건을 사용했습니다. 초기화는 자식 프로세스 5개의 시작부터 MCP 응답까지입니다. 검색과 개인 추천은 이미 초기화한 실제 stdio 세션에서 각 25회 호출했습니다. 추천은 동일한 합성 프로필에 3개 결과를 반환합니다.

| 측정값 | v0.2.1rc1 재측정 | v0.2.2rc1 |
| --- | ---: | ---: |
| 초기화 중앙 / p95 (ms) | 285.081 / 344.448 | 282.088 / 298.422 |
| 한국어 검색 중앙 / p95 (ms) | 8.395 / 10.448 | 8.360 / 9.044 |
| 개인 추천 중앙 / p95 (ms) | 31.896 / 33.290 | 32.739 / 35.414 |
| 자식 프로세스 최대 RSS (바이트) | 73,957,376 | 74,039,296 |

지난 릴리스 당시의 초기화·검색 중앙값은 각각 450.239ms와 13.089ms였습니다. 같은 호스트 재측정 간에도 숫자가 달라져, 버전 간 비교에는 연속해서 실행한 위 두 열을 사용합니다. [원시 측정과 범위](../benchmarks/operational/performance_022.json)

## 추가 제품

| 제품 | 판정 | 확인된 범위 |
| --- | --- | --- |
| OpenAI portable 및 Codex marketplace | PARTIAL | 공식 스키마, 로컬 목록 및 번들 프로세스의 7개 도구. 사용자 앱 설치 UI는 미검증 |
| Claude Desktop | PARTIAL | Mac에 설치된 앱 4.29.0 확인. MCPB 0.3 규격, 압축과 런처 동작 검사. 실제 앱 안의 설치 및 호출은 미검증 |
| ChatGPT 웹 및 원격 MCP | BLOCKED | v0.2.2의 Streamable HTTP와 권한은 로컬에서 검사. 외부 HTTPS 엔드포인트에서 실제 워크스페이스 등록 및 도구 호출은 미검증 |
| Gemini 웹 Connected Apps | UNSUPPORTED | 기준일 공식 도움말의 미국 개인 계정 등 이용 조건 기준으로 한국 사용 시나리오는 지원 범위 밖 |
| 카카오 빌더 | BLOCKED | 공식 일정상 빌더 공개 전. 운영 엔드포인트 인증 및 도구 호출을 시험하지 못함 |

지원 형식, 운영자 문서 및 확인한 공식 자료는 [플랫폼별 연결](PLATFORM-COMPATIBILITY.md)에 있습니다.

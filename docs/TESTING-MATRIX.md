# 운영체제와 AI 클라이언트 검증

## v0.4.0의 서류 및 브라우저 검사

공개 후 macOS arm64 CPython 3.14.7에서 새 합성 계정과 v0.3.3 계정으로 검증했다. 생성한 PDF·DOCX 8개와 재개 결과를 확인했고, 기존 DB를 이관한 뒤 읽기·쓰기·철회 상태를 대조했다. [다운로드본 신규 설치](../verification/copilot-040/public-release/fresh-installed-application.json), [v0.3.3 업데이트](../verification/copilot-040/public-release/upgrade-from-v033.json)

출시 전에는 운영체제별로 빈 개인 DB와 v0.3.3 합성 계정에서 시작한다. PDF와 DOCX의 한국어 문장을 다시 읽고 네트워크를 끈 브라우저에서 같은 값을 확인한다. 브라우저가 기동하지 못하면 서류 생성 성공과 입력 시험 실패를 구분한다. 실사이트 쓰기, 사업자 샌드박스, 모의 양식의 결과는 각각 별도 범위다. [실행과 결과](../verification/copilot-040/README.md), [공식 ATS 자료](ATS-COMPATIBILITY.md)

## v0.3.3 공개 알파

macOS arm64와 CPython 3.14.7에서 개발 커밋 `0310085`의 공개 패키지를 오프라인으로 설치했다. 합성 공고 한 건을 확인했고, 로컬 빌더의 공개 연산 7개를 호출했다. Windows DACL 및 Linux 확장 속성 시험, 해당 장비의 설치와 실제 AI 클라이언트 호출은 별도 결과가 필요하다. [제품별 설치 기록](../verification/033/recovery/checkpoint-0310085/package.json), [배포 태그와 설치 안내](RELEASE-0.3.3.md)

## v0.3.1 Public Alpha

장비의 실제 OS 설치는 L1, MCP SDK를 이용한 소켓과 stdio 호출은 L2, 네이티브 클라이언트의 직접 호출은 L3, 모델의 자연어 도구 선택은 L4로 기록한다. Windows 두 대와 Ubuntu VM의 공통 검증 절차를 준비했다. 인수받은 장비에서 생성한 JSON만 해당 장비의 현재 결과에 넣는다. [장비별 명령](DEVICE-VERIFICATION.md)

MacBook Air M1에서 고정 제품 `13a8d81`의 QA wheel을 새로 설치했다. 회귀 554개 중 552개 통과, 다른 OS 전용 2개 생략, 보관 공고 ID·URL 218/218쌍 보존, REST 3/3, stdio와 Streamable HTTP 공개 도구 각각 7/7을 확인했다. 서울대 등록 게시판은 robots 파일의 도메인 조회에서 `DNS_ERROR`가 발생했다. 목록과 상세를 확보하지 못해 직접 수집 건수는 0건이며 장비 종합 상태는 `PARTIAL`이다. [Mac 실측](../verification/v031/mac-device.json), [장비별 대기 상태](../verification/v031/device-matrix.json), [전송 키트 지문](../verification/v031/device-kit.json)

## rc6 고정 소스의 장비별 상태

제품 `5f52167`의 M1 실측은 회귀 538개 통과, 다른 OS 전용 2개 생략, 공고 ID와 URL 218/218쌍 보존, REST 3/3, stdio와 Streamable HTTP 각각 7/7이다. Codex에서 직접 RPC를 호출한 L3는 통과했다. 네이티브 모델의 자연어 선택 L4, Ryzen과 PS63 Windows, PS63의 Ubuntu VM은 대기 중이다. [Mac 실측](../verification/v030rc6/mac-device.json), [rc6 장비별 요청과 명령](DEVICE-VERIFICATION.md)

## rc4 고정 소스의 장비별 결과

MacBook Air M1에서 설치, REST 3개 경로, stdio와 Streamable HTTP 각각 7개 공개 도구, Codex CLI 실제 호출을 다시 확인했다. Windows 데스크톱, MSI PS63 및 Ubuntu VM은 실행 대기다. Antigravity의 도구 열람과 Work 터미널 중계는 9개 네이티브 조합 밖에 기록한다. [네이티브 매트릭스](../verification/rc4-quality/native-matrix.json), [실장비 다시 실행하기](DEVICE-VERIFICATION.md)

## rc4에서 나누어 측정한 경로

Mac에서 별도 Work 모델이 합성 한국어 질문을 받고 공개 MCP 도구를 선택했습니다. 로컬 stdio를 전달한 터미널 경로이며 네이티브 등록 조합은 별도 집계합니다. [채팅 검증](NATURAL-LANGUAGE-EVALUATION.md), [실장비 결과](../verification/v030rc4/README.md)

v0.3.0rc3 제품 커밋 `4d47b02`의 MacBook Air M1에서 공개 공고 218개를 복원하고 Codex CLI 0.171.0이 공개 도구 7개를 모두 호출했습니다. 실제 클라이언트 호출(L3)은 1/9, 자연어 모델 검증(L4)은 0/9입니다. Mac의 Claude Code와 Gemini CLI는 실행 파일을 찾지 못했습니다. Windows와 Ubuntu 결과는 아직 없습니다. [rc3 9개 조합](../verification/v030rc3/client-matrix.json), [Mac 장비 결과](../verification/v030rc3/mac-device.json), [Codex 영수증](../verification/v030rc3/codex.json)

추가 제품인 Antigravity CLI 1.4.12는 비어 있는 Mac 임시 프로필에서 서버를 등록하고 재시작한 뒤 실제 stdio로 도구 7개를 열람했습니다. 로그인 화면까지 진행했고 도구 호출 영수증은 0건입니다. 설정 조회, 도구 열람, 실제 호출을 구분해 기록했습니다. [Antigravity 측정](../verification/v030rc3/antigravity-registration.json)

v0.3.0rc2의 새 설치와 SDK 결과는 [rc2 검증](RELEASE-0.3.0rc2.md)에 있습니다. v0.3.0rc1에서는 M1의 L1과 L2, 실제 Codex L3 1/9, 모델 L4 0/9를 기록했습니다. [rc1 9개 조합](../verification/v030rc1/client-matrix.json), [앱별 연결 범위](NATIVE-AI-CONNECTION.md)

## v0.2.2rc2의 고정 장비 결과

2026년 11월 29일 KST에 검증 키트의 `0c9a6a1`을 MacBook Air M1의 새 경로에 설치했습니다. 필수 실기 운영체제 3개 중 설치와 프로토콜을 모두 확인한 곳은 Mac 1곳입니다. 실제 클라이언트 호출 L3는 1/9, 모델의 자연어 도구 선택 L4는 0/9입니다. [장비 보고서](../verification/rc2/device-comparison.json), [클라이언트 보고서](../verification/rc2/client-matrix.json)

| 단계 | 통과에 필요한 관측 |
| --- | --- |
| L1 | 대상 운영체제, CPU의 실제 Python에서 CHIRON core를 설치하고 실행 |
| L2 | 같은 대상의 MCP 서버 프로세스에서 초기화, 도구 목록 및 실제 호출 성공 |
| L3 | 해당 제품 클라이언트가 설치된 CHIRON을 등록하고 실제 도구 호출 및 결과를 처리 |
| L4 | 해당 제품의 실제 AI 모델이 자연어 요청에서 적절한 CHIRON 도구를 선택하고 결과를 활용 |

| ID | 클라이언트 | 운영체제, CPU | L1 | L2 | L3 | L4 |
| --- | --- | --- | --- | --- | --- | --- |
| C01 | Codex | Windows 11 x64 | NOT_TESTED | NOT_TESTED | NOT_TESTED | NOT_TESTED |
| C02 | Codex | macOS arm64 | PASSED | PASSED | PASSED | NOT_TESTED |
| C03 | Codex | Ubuntu x64 | NOT_TESTED | NOT_TESTED | NOT_TESTED | NOT_TESTED |
| C04 | Claude Code | Windows 11 x64 | NOT_TESTED | NOT_TESTED | NOT_TESTED | NOT_TESTED |
| C05 | Claude Code | macOS arm64 | PASSED | PASSED | BLOCKED | NOT_TESTED |
| C06 | Claude Code | Ubuntu x64 | NOT_TESTED | NOT_TESTED | NOT_TESTED | NOT_TESTED |
| C07 | Gemini CLI | Windows 11 x64 | NOT_TESTED | NOT_TESTED | NOT_TESTED | NOT_TESTED |
| C08 | Gemini CLI | macOS arm64 | PASSED | PASSED | BLOCKED | NOT_TESTED |
| C09 | Gemini CLI | Ubuntu x64 | NOT_TESTED | NOT_TESTED | NOT_TESTED | NOT_TESTED |

Mac 세 행은 macOS 27.2.1 arm64, CPython 3.14.7, MCP SDK 1.30.0의 설치와 프로토콜 결과를 함께 사용합니다. Codex CLI 0.171.0의 app-server가 공개 도구 7종을 총 20회 호출했습니다. Claude Code와 Gemini CLI는 M1의 PATH에서 실행 파일을 찾지 못했습니다. [장비별 설치](DEVICE-VERIFICATION.md), [L3와 L4 재현](CLIENT-VERIFICATION.md)

Windows 11과 Ubuntu 행은 Ryzen 데스크톱, MSI의 Windows 및 Ubuntu VM에서 생성한 결과를 기다립니다. 앞선 rc1 비공개 CI의 Ubuntu 24.04, macOS 15, Windows Server 2025에는 설치와 소켓 결과가 있습니다. [rc1 CI 원본](../verification/run-46162002022.md), [CI 운영](platforms/ci.md)

## v0.2.2rc1 동결 소스 회귀

이전 후보에서는 macOS 27.2.1 arm64에 CPython 3.12.16, 3.14.7, 3.15.2를 설치해 각각 검사했습니다. 당시 Python 3.13은 PATH, python.org 프레임워크, Homebrew, pyenv, uv, asdf 및 mise에서 실행 파일을 찾지 못했습니다. [기준 실측](../benchmarks/operational/baseline_021_022.json), [이전 환경과 실행 가능성](../benchmarks/operational/platform_022.json), [v0.2.1 행렬](../benchmarks/compatibility/matrix.json)

측정한 엔진 커밋은 `b6da57d4cad12519fb00adf38c0b16a8ab3d3bbd`입니다. CPython 3.12.16, 3.14.7, 3.15.2 각각에서 후보 305개를 실행해 core 272개 통과, 33개 스킵, 전체 SDK 303개 통과, 2개 스킵이었습니다. SDK에서 건너뛴 두 시험은 Windows와 Linux 권한 전용입니다. 같은 세 SDK에서 이전 248개 테스트 원본을 후보 구현에 적용해 각각 246개 통과, 2개 스킵을 확인했습니다. 9회 실행의 실패는 0개였습니다. 기준 공고 218건에 `freshness`가 추가됐고 기존 근거 376개와 변경 이력 221개는 일치했습니다. [독립 검증 원자료](../benchmarks/operational/candidate_022.json), [재실행 절차](../benchmarks/operational/BASELINE.md)

## rc1의 C02 업데이트 시나리오 16개

| 번호 | 실행한 절차와 통과 조건 |
| --- | --- |
| 01~02 | 새 임시 계정 폴더, 데이터 폴더, 런타임에서 공식 해시를 검사한 MCP 의존성 전체를 오프라인으로 설치. 설치된 Python에서 SDK와 선택 파서 로딩 |
| 03~06 | 실제 Codex에 stdio 등록, 서버 프로세스 실행, 프로토콜 초기화와 공개 도구 7개 검색 및 호출 |
| 07~09 | 한국어 장학 검색, 상세와 원문 근거 대조, 218개 ID 및 URL 전체 페이지 대조. 저장된 robots 차단 사례가 조회 실패로 보존됨 |
| 10~12 | 별도로 허용한 개인 연결에서 합성 프로필 등록, 경험 확인, 공고 추천과 사실 근거를 갖는 자기소개서 초안 저장 |
| 13 | 실제 Codex 프로세스를 재시작하고 같은 계정에서 초안 및 메모리 재조회 |
| 14 | 동일 wheel 재설치. 활성 세대와 CHIRON 등록이 1개이고 기존 설정과 프로필이 동일 |
| 15 | 기존 배포 wheel 0.2.1rc1을 설치한 뒤 0.2.2rc1 ZIP으로 업데이트. 각 시점의 패키지 30개를 비교해 certifi 2026.7.22에서 2026.11.20으로 변경된 것을 확인. 공개 ID, URL 218쌍, 클라이언트 실행 경로, 합성 프로필 유지 |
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

지난 릴리스 당시의 초기화, 검색 중앙값은 각각 450.239ms와 13.089ms였습니다. 같은 호스트 재측정 간에도 숫자가 달라져, 버전 간 비교에는 연속해서 실행한 위 두 열을 사용합니다. [원시 측정과 범위](../benchmarks/operational/performance_022.json)

## 추가 제품의 기존 확인 범위

| 제품 | 판정 | 확인된 범위 |
| --- | --- | --- |
| OpenAI portable 및 Codex marketplace | PARTIAL | 공식 스키마, 로컬 목록 및 번들 프로세스의 7개 도구. 사용자 앱 설치 UI는 미검증 |
| Claude Desktop | PARTIAL | Mac에 설치된 앱 4.29.0 확인. MCPB 0.3 규격, 압축과 런처 동작 검사. 실제 앱 안의 설치 및 호출은 미검증 |
| ChatGPT 웹 및 원격 MCP | BLOCKED | v0.2.2의 Streamable HTTP와 권한은 로컬에서 검사. 외부 HTTPS 엔드포인트에서 실제 워크스페이스 등록 및 도구 호출은 미검증 |
| Gemini 웹 Connected Apps | UNSUPPORTED | 기준일 공식 도움말의 미국 개인 계정 등 이용 조건 기준으로 한국 사용 시나리오는 지원 범위 밖 |
| 카카오 빌더 | BLOCKED | 공식 일정상 빌더 공개 전. 운영 엔드포인트 인증 및 도구 호출을 시험하지 못함 |

지원 형식, 운영자 문서 및 확인한 공식 자료는 [플랫폼별 연결](PLATFORM-COMPATIBILITY.md)에 있습니다.

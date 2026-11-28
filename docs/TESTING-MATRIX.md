# 9개 클라이언트 환경의 검증 결과

2026년 11월 28일 기준 **실제 클라이언트 호출은 1/9, 운영체제 실기 설치와 MCP 프로토콜은 각각 1/3**입니다. Mac의 세 행은 동일 OS의 설치 및 프로토콜 실험을 공유합니다. 시험 호스트는 Apple M1, macOS 27.2.1입니다. 기본 코어는 CPython 3.12.16, 3.14.7, 3.15.2에서, 완전한 오프라인 MCP 프로필은 동일한 세 인터프리터에서 확인했습니다. 네이티브 Codex 실행은 3.14.7, Codex CLI 0.171.0입니다.

| ID | 클라이언트 | 운영체제, CPU | L1 코어 | L2 MCP | L3 실제 클라이언트 | 검색 / 추천 / 재시작 / 업데이트와 제거 | 판정 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| C01 | Codex | Windows 11 x64 | BLOCKED | BLOCKED | BLOCKED | 실행 차단 | BLOCKED |
| C02 | Codex | macOS arm64 | PASSED | PASSED | PASSED | 전부 PASSED | PASSED |
| C03 | Codex | Ubuntu x64 | BLOCKED | BLOCKED | BLOCKED | 실행 차단 | BLOCKED |
| C04 | Claude Code | Windows 11 x64 | BLOCKED | BLOCKED | BLOCKED | 실행 차단 | BLOCKED |
| C05 | Claude Code | macOS arm64 | PASSED | PASSED | BLOCKED | 실행 차단 | PARTIAL |
| C06 | Claude Code | Ubuntu x64 | BLOCKED | BLOCKED | BLOCKED | 실행 차단 | BLOCKED |
| C07 | Gemini CLI | Windows 11 x64 | BLOCKED | BLOCKED | BLOCKED | 실행 차단 | BLOCKED |
| C08 | Gemini CLI | macOS arm64 | PASSED | PASSED | BLOCKED | 실행 차단 | PARTIAL |
| C09 | Gemini CLI | Ubuntu x64 | BLOCKED | BLOCKED | BLOCKED | 실행 차단 | BLOCKED |

Windows 11 네이티브 머신과 Ubuntu 머신에는 접근하지 못했습니다. 해당 행의 OS 세부 버전, Python과 클라이언트 버전은 미측정입니다. Mac에는 Claude Code와 Gemini CLI 실행 파일이 없었습니다. 두 플랫폼 형식의 패키지 런처를 시작해 공고를 조회한 결과는 별도로 기록했습니다. GitHub Actions 정의의 Windows Server는 Windows 11의 실기 실적에 포함할 수 없습니다. WSL2, Windows ARM64, Intel Mac, Linux ARM64도 미검증입니다. [기계 판독표](../benchmarks/compatibility/matrix.json), [CI 실행과 산출물](platforms/ci.md)

## C02의 16개 시나리오

| 번호 | 실행한 절차와 통과 조건 |
| --- | --- |
| 01–02 | 새 임시 계정 폴더, 데이터 폴더, 런타임에서 공식 해시를 검사한 MCP 의존성 전체를 오프라인으로 설치. 설치된 Python에서 SDK와 선택 파서 로딩 |
| 03–06 | 실제 Codex에 stdio 등록, 서버 프로세스 실행, 프로토콜 초기화와 공개 도구 7개 검색 및 호출 |
| 07–09 | 한국어 장학 검색, 상세와 원문 근거 대조, 218개 ID 및 URL 전체 페이지 대조. 저장된 robots 차단 사례가 조회 실패로 보존됨 |
| 10–12 | 별도로 허용한 개인 연결에서 합성 프로필 등록, 경험 확인, 공고 추천과 사실 근거를 갖는 자기소개서 초안 저장 |
| 13 | 실제 Codex 프로세스를 재시작하고 같은 계정에서 초안 및 메모리 재조회 |
| 14 | 동일 wheel 재설치. 활성 세대와 CHIRON 등록이 1개이고 기존 설정과 프로필이 동일 |
| 15 | 서로 다른 SHA의 실제 RC wheel 사이에서 업데이트. 클라이언트 실행 경로, 공개 ID와 URL 218쌍, 합성 프로필을 유지. v0.1 데이터 업그레이드도 별도 확인 |
| 16 | CHIRON 해제 후 기존 타 서버 설정이 바이트 단위로 동일. 공고 218개와 합성 프로필 보존 |

Codex app-server의 실제 도구 호출 API로 도구를 지정했습니다. 모델이 자연어에서 스스로 이 도구를 선택하는 동작, 로그인 대화와 UI 승인은 미검증입니다. 전체 과정을 임시 계정으로 수행했고 모델 호출 비용은 0입니다. [설치 전주기](../benchmarks/compatibility/installed-lifecycle.json), [클라이언트 RPC](../benchmarks/compatibility/client-registration.json), [구형 데이터 마이그레이션](../benchmarks/compatibility/legacy_upgrade.json)

## 추가 제품

| 제품 | 판정 | 확인된 범위 |
| --- | --- | --- |
| OpenAI portable 및 Codex marketplace | PARTIAL | 공식 스키마, 로컬 목록 및 번들 프로세스의 7개 도구. 사용자 앱 설치 UI는 미검증 |
| Claude Desktop | PARTIAL | Mac에 설치된 앱 4.29.0 확인. MCPB 0.3 규격, 압축과 런처 동작 검사. 실제 앱 안의 설치 및 호출은 미검증 |
| ChatGPT 웹 및 원격 MCP | BLOCKED | 워크스페이스의 원격 도구 승인, 인증, 제출 승인된 엔드포인트가 없음 |
| Gemini 웹 Connected Apps | UNSUPPORTED | 기준일 공식 도움말의 미국 개인 계정 등 이용 조건 기준으로 한국 사용 시나리오는 지원 범위 밖 |
| 카카오 빌더 | BLOCKED | 공식 일정상 빌더 공개 전. 운영 엔드포인트 인증 및 도구 호출을 시험하지 못함 |

지원 형식, 운영자 문서 및 확인한 공식 자료는 [플랫폼별 연결](PLATFORM-COMPATIBILITY.md)에 있습니다.

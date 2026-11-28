# PROJECT CHIRON v0.2.2rc1 개발 및 검증 보고서

아래 내용은 rc1의 최초 개발 및 로컬 검증을 기록합니다. 이후 비공개 CI의 세 운영체제 설치와 소켓 결과는 [실행 46162002022](../verification/run-46162002022.md)에, 현재 후보의 수집 수정과 M1 실측은 [rc2 보고서](RELEASE-0.2.2rc2.md)에 있습니다.

**Remote MCP & Operational Readiness | 2026년 11월 28일 KST | 팀 테스트용 릴리스 후보**

공고 검색, 근거 조회와 변경 이력을 하나의 엔진에서 stdio와 Streamable HTTP로 제공한다. 공고 218건의 기존 계약을 보존하고 별도로 가져올 수 있는 모집 공고 134건을 추가했다. Mac의 실제 Codex와 프로세스 내부 HTTP까지 검증했다. 정식 출시에는 자체 HTTPS 수집, 실제 HTTP 소켓, 운영 인증과 추가 클라이언트 검증이 남아 있다.

## Release Summary

| 식별 및 사용 | 결과 |
| --- | --- |
| 이전 버전 | `v0.2.1rc1`, 로컬 `1540673b00f0582e6dbb913e3a0755a72d8d836e`. 원본을 별도 체크아웃해 동일 조건에서 재시험 |
| 주요 커밋 | `13cfded`에서 대학 표본을 고정하고 `06e63b5`에서 HTTP, 권한, 복구와 운영 도구를 구현했다. `c9548e4`는 창업기숙사 공고의 분류 수정, `564d2b1`은 깨끗한 체크아웃에 누락된 관측 자료의 복구다. 최종 실행 코드는 `b6da57d`에서 macOS TLS 신뢰 설정까지 검증했다. |
| 배포 | Python `0.2.2rc1`, 플러그인 `0.2.2-rc.1`. ZIP에 전체 소스, 범용 wheel, 플러그인 5종, Mac arm64용 오프라인 설치 키트 3종과 검증 자료가 들어 있다. 최종 소스의 전체 커밋과 파일 해시는 ZIP의 `RELEASE-MANIFEST.json`에 있다. |
| 설치 | 압축 해제 후 `project-chiron`에서 Apple Silicon과 CPython 3.14로 `python3.14 scripts/install.py install --client codex --offline --yes`, 이어서 `python3.14 scripts/install.py doctor`. 다른 OS 및 클라이언트별 명령은 [한국어 설치 안내](INSTALLATION.md)와 [English installation](installation/EN.md)에 있다. |

배포 파일을 다시 만들려면 고정한 setuptools를 설치한 빌드용 Python에서 `python scripts/build_distribution.py --revision <커밋> --output <새 디렉터리>`를 실행한다. Mac 설치 키트까지 재현할 때는 각 `--wheelhouse macos-arm64-cp312=<키트 경로>`를 3.12, 3.14, 3.15 대상으로 한 번씩 더한다. `python scripts/verify_release.py <ZIP> --sha256 <전달받은 해시>`로 전체 파일과 구성원을 확인한다. 이번 빌드의 공식 의존성 기록은 [SBOM](../configs/release-sbom.cdx.json)에 있다.

## Roadmap Status

전체 제품 입장에서는 공고 수집의 범위 및 근거 검증, 수집기 복구, MCP 연동, 운영 시험을 함께 진행했다. 개인 메모리, 자격 비교, 키워드 추천, 확인된 경험에서 템플릿 초안을 만드는 기존 기능을 유지한다. 공고가 1,000건을 초과하면 관련도가 높은 후보를 먼저 선별한다. 저빈도 공고가 누락되던 경우는 합성 공고 1,001건으로 확인했다. 실제 추천 품질 향상과 구직자의 시간 절감량은 미측정이다. [전체 로드맵](../ROADMAP.md), [모듈 및 의존 관계](../ARCHITECTURE.md)

| 이번 버전 단계 | 완료 판정에 필요한 결과 | 현재 판정 |
| --- | --- | --- |
| 0 기준 재검증 | 원 커밋, 전체 테스트, DB 원본과 이전 패키지 재현 | PASSED. 3개 Python ABI, 이전 wheel, ZIP 독립 재빌드 2회, 공개 DB 2회 복원 |
| 1 실제 환경 | 검증된 TLS, 목록, 상세, 첨부, SQLite, MCP까지 연결 | BLOCKED. DNS 조회 및 loopback 포트 수신 제한 |
| 2 원격 전송 | 실제 HTTP 소켓에서 초기화와 같은 공고 조회 | PARTIAL. 내부 ASGI에서 7개 공개 도구와 재접속 확인 |
| 3 인증 | 요청별 권한 및 실제 외부 인증 제공자 검증 | PARTIAL. 합성 계정 격리 통과. 실서비스 등록, 로그인 미검증 |
| 4 수집 | 모집형 원문 100건 이상, 실시간 엔진과 독립 학교에 대한 성능 확인 | PARTIAL. 외부 관측 134건. 독립 대학의 실시간 결과 미확인 |
| 5 플랫폼 | 3개 운영체제, 9개 네이티브 클라이언트 | PARTIAL. macOS 1/3, 실제 Codex 1/9 |
| 6 자연어 | 실제 모델이 질문 A~G에 도구를 선택하고 근거를 인용 | NOT_TESTED(필수 클라이언트). 지정 호출 7/7. 별도 기기 모델은 7회 생성 실패 |
| 7 운영 | 동시 요청, 장애 후 일관성, 24시간 연속 실행 | PARTIAL. 180초 부하 및 동시 트랜잭션 강제 중단 후 복구 확인 |
| 8 배포 | 고정 버전 빌드, 새 경로 설치, 문서와 실측 대조 | 팀 테스트 패키지. 정식 운영은 위 네트워크, 인증, 플랫폼 조건 충족 후 판단 |

## Compatibility Matrix

L1은 실제 OS의 Core 설치, L2는 해당 OS의 MCP 프로토콜, L3는 제품의 실제 도구 호출, L4는 제품의 모델이 자연어에서 도구를 선택해 답변까지 작성한 경우다. 공동 호스트의 L1, L2를 제품별 실기 설치 수에 중복 집계하지 않았다.

| ID | 환경 | L1 | L2 | L3 | L4 |
| --- | --- | --- | --- | --- | --- |
| C01 | Windows 11 x64 / Codex | BLOCKED | BLOCKED | BLOCKED | BLOCKED |
| C02 | macOS 27.2.1 arm64 / Codex 0.171.0 | PASSED | PASSED | PASSED | NOT_TESTED |
| C03 | Ubuntu x64 / Codex | BLOCKED | BLOCKED | BLOCKED | BLOCKED |
| C04 | Windows 11 x64 / Claude Code | BLOCKED | BLOCKED | BLOCKED | BLOCKED |
| C05 | macOS arm64 / Claude Code | PASSED | PASSED | BLOCKED | BLOCKED |
| C06 | Ubuntu x64 / Claude Code | BLOCKED | BLOCKED | BLOCKED | BLOCKED |
| C07 | Windows 11 x64 / Gemini CLI | BLOCKED | BLOCKED | BLOCKED | BLOCKED |
| C08 | macOS arm64 / Gemini CLI | PASSED | PASSED | BLOCKED | BLOCKED |
| C09 | Ubuntu x64 / Gemini CLI | BLOCKED | BLOCKED | BLOCKED | BLOCKED |

세 Mac 환경은 같은 기기다. Python 3.12.16, 3.14.7, 3.15.2를 시험했고 3.13은 이 기기에 없었다. Windows 11 및 Ubuntu 머신이나 승인된 원격 러너는 확보되지 않았다. Claude Code와 Gemini CLI가 설치된 실기, ChatGPT 웹 연결, Claude Desktop 앱 내부 호출과 카카오 빌더는 미검증이다. [16단계와 제품별 근거](TESTING-MATRIX.md), [플랫폼 사양](PLATFORM-COMPATIBILITY.md), [공모전 일정과 동결](BUILDER.md)

## Remote MCP

공개 HTTP 서버는 기본 `127.0.0.1`에서 실행되며 준비된 공개 SQLite를 읽기 전용으로 연다. 보호 리소스 정책을 명시적으로 주입할 때 개인 경로를 등록한다. 등록된 클라이언트, 요청 토큰, 연결한 로컬 계정의 동의 범위가 모두 맞아야 한다. 운영자 권한은 로컬 명령으로 분리했다. 기존 REST는 별도 진입점이다. [설계 결정](decisions/0004-remote-mcp.md), [전송 및 크기, 시간 한도](REMOTE-MCP.md), [인증 계약](AUTHENTICATION.md)

공식 SDK 1.30.0으로 협상한 프로토콜은 `2025-11-25`다. ASGI에서 서로 다른 두 클라이언트로 초기화, 도구 검색, 공개 도구 7개 호출, 한국어 검색과 재접속 후 같은 ID를 확인했다. 서버 소켓과 기존 REST는 이 Mac에서 둘 다 `bind` 단계 `EPERM`이었다. 공인 TLS, 원격 OAuth 제공자의 PKCE, 갱신, 폐기, 실제 원격 클라이언트 연결은 BLOCKED다. [HTTP 실행 기록](../benchmarks/operational/remote_asgi_022.json), [TCP 시도](../benchmarks/operational/remote_tcp_022.json), [REST와 공식 HTTPS 시도](../benchmarks/operational/live_022.json)

## Collection Results

| 지표 | v0.2.1rc1에서 재현한 기준 | v0.2.2rc1에서 확인한 범위 |
| --- | --- | --- |
| 기본 공고 및 식별 | 218개 ID, 대표 URL, 값이 있는 필드 근거 376개, 버전 이력 221건 | 원 데이터와 기존 필드 유지. 새 `freshness`에 저장된 관측 여부, 최근 출처 성공, 실패, 미확인 필드 표시 |
| 신규 모집 표본 | 기본 표본에서 마감 근거 10건, 부분 자격 근거 3건 | 21개 정보원의 모집 공고 134건 추가 가능. 공식 상세 본문을 받은 외부 MCP 132건, 공식 웹 원문 2건. 추가 시 352건, 재실행 추가 0건. 새 표본의 마감 근거 78건, 부분 자격 73건, 현재 모집 상태를 검증한 공고 0건 |
| 마감일 | 과거 고정 자료에서 제공된 날짜 20/20 정확, 제공률 20/25 | 12개 정보원의 별도 고정 표본에서 판독 가능한 확정 마감 6건. 제공 날짜 3/3 정확, 제공률 3/6, 원문 정밀도까지 일치 1/3(전체 1/6). 조건부 1건의 고정 마감 오판 0건 |
| 원문 근거 | 과거 공식 목록, 상세 직접 대조 학교 22곳, 공고 112건 | 원문을 다시 열 수 있었던 7건에서 기록한 근거 14/14 일치. 12건 중 본문 판독 불충분 3건, 기관 대상 1건, 상세 조회 실패 1건도 분모에 기록 |
| 신규 대학 | 기존 등록부 161개교, 이전 신규 표본 규칙 2/4, 보완에 쓴 자료 재현 27/27 | 미사용 대학 10개교를 코드 변경 전에 선정. 기준 엔진은 10곳 모두 DNS 실패, 후보는 같은 실패를 재생. 학교 교체 0개. 별도 웹 관측으로 공지 확인 9곳, 개별 상세 제목 일치 6곳. 독립 수집기 성공률, 공고 재현율 산출 불가 |
| 수집기 장애 | 같은 합성 장애 시험에서 기대 동작 3/12 | 12/12. 공개된 후속 페이지, 서로 다른 공고, 상세 필드 재확인, 재검증 실패 시 예약 중지. 같은 과거 자료 6개교 중 5개교 검증 결과는 두 버전에서 동일. 실제 장애 복구율은 미측정 |

내장 수집기는 허용된 공개 HTML, JSON, RSS에서 링크와 본문을 파싱한다. 이번 후보에서 서울대 공식 페이지의 robots 조회가 DNS 단계에서 실패해 목록, 상세, 첨부, 신규 SQLite 저장 및 MCP 조회의 연결을 확인할 수 없었다. 같은 결과를 얻은 과거 자료나 외부 서비스의 원문 관측은 출처별로 표시했다. [공고 필드와 원문 위치](LIVE-COLLECTION.md), [신규 대학과 장애 표본](collector-evaluation-022.md)

## Benchmark Results

동일한 Apple Silicon Mac에서 새 가상환경을 사용했다. ABI마다 테스트 수를 따로 세며 같은 검사를 세 번 더해 회귀 수로 표시하지 않는다.

| 시험 | 각 Python에서의 결과 |
| --- | --- |
| 기존 커밋의 코어 / SDK 포함 | 248개 중 234 통과, 14 생략 / 246 통과, 2 생략, 실패 0 |
| 후보 코드에 기존 248개 그대로 실행, SDK 포함 | 246 통과, 2개 OS 전용 검사 생략, 실패 0 |
| 후보 전체 코어 / SDK 포함 | 305개 중 272 통과, 33 생략 / 303 통과, 2개 OS 전용 검사 생략, 실패 0 |

218개 공고와 SDK 1.30.0에서 stdio 초기화 5회, 공개 한국어 검색 25회, 합성 계정 추천 25회를 사용한다. 예전 출하 당시 초기화 p50은 450.239ms, 검색 p50은 13.089ms였다. 새 후보의 ASGI 내부 초기화 p50/p95는 6.930/20.604ms(5회), 공개 검색은 34.995/57.128ms(25회)였다. ASGI 값에는 프로세스 생성이나 TCP, TLS 비용이 들어 있지 않다. [버전별 재현 조건](../benchmarks/operational/BASELINE.md), [동일 자료의 HTTP 실측](../benchmarks/operational/http_latency_022.json)

| 같은 Mac에서 두 설치본을 연속 측정 | v0.2.1rc1 p50 / p95 | v0.2.2rc1 p50 / p95 |
| --- | ---: | ---: |
| 실제 stdio 프로세스 생성부터 초기화까지 | 285.081 / 344.448ms | 282.088 / 298.422ms |
| 한국어 공개 검색 | 8.395 / 10.448ms | 8.360 / 9.044ms |
| 합성 계정 추천 | 31.896 / 33.290ms | 32.739 / 35.414ms |
| 자식 프로세스 최대 RSS | 73,957,376바이트 | 74,039,296바이트 |

이 표는 한 대의 Mac과 218건에서 측정한 값으로, 부하에 따른 운영 용량을 나타내지 않는다. [동일 조건에서의 이전 버전과 후보 측정](../benchmarks/operational/performance_022.json)

180.0095초 동안 서로 다른 DB 연결에서 공개 조회 1,144회, 수집 쓰기 1,144회, 개인 조회 1,146회, 개인 변경 1,143회를 실행했다. 합계 4,577회 중 오류는 0건이다. 강제 종료와 새 프로세스 확인까지 266.628ms 걸렸고 공용, 개인 DB의 커밋과 무결성을 보존했다. 주 프로세스 최대 RSS는 32.27 MiB, CPU는 논리 코어 하나 기준 4.90%였다. 단일 24시간 시험은 NOT_TESTED이며 동일 스크립트의 `--hours 24`로 실행한다. [운영 결과](OPERATIONS.md)

## Security Results

- 원격 개인 접근은 요청 토큰 서명, 발급자, 대상, 만료, 클라이언트, scope와 해당 계정의 동의를 확인한다. 합성 A/B의 동시 요청, C의 제한된 범위, 운영자 권한 분리, 동의 철회, 요청 한도를 검증했다. 이 시험에서 타인 데이터 노출 0건이다. 운영 IdP의 로그인, 키 교체와 인터넷 경계는 별도 검증 대상이다. [인증 테스트](../tests/test_remote_auth.py), [배포 전제](DEPLOYMENT.md)
- 공개 조회에서 개인 DB가 생성되지 않았다. `CHIRON_FREEZE`의 쓰기 제한, 로컬 권한, 공개, 개인 DB 백업, 재설치와 동시성 검사를 포함한다. Windows DACL과 원격 TLS 운영 부하의 실기 검증은 남아 있다. [보안 정책](../SECURITY.md), [운영 및 복구 명령](OPERATIONS.md)
- 이 Mac의 CPython 3.14.7에는 OpenSSL 기본 CA 파일과 디렉터리가 모두 없었다. 내장 HTTPS는 이 조건에서 운영체제 번들로 신뢰 루트 123개를 읽고 인증서, 호스트명 검증을 유지했다. 운영자가 지정한 인증서 파일, 디렉터리와 지연 로딩하는 신뢰 디렉터리는 우선한다. 변경 후 서울대 게시판을 다시 시도한 결과는 DNS 단계 실패다. [TLS 환경 검사](../benchmarks/operational/tls_environment_022.json), [직접 재시도](../benchmarks/operational/live_tls_022.json)
- 동일한 수집기 TLS 설정과 임시 합성 인증서로 메모리 내 TLS 1.3 협상에 성공했다. 호스트명이 다른 인증서와 신뢰하지 않는 발급자는 각각 검증 오류로 종료됐다. 이 실험의 네트워크 소켓은 0개다. [TLS 협상 결과](../benchmarks/operational/tls_handshake_022.json)
- Mac 세 ABI에 필요한 의존성 30개, 고유 wheel 36개의 해시와 라이선스를 확인했다. 이전 키트에 영향을 주는 `PYSEC-2026-4320`에 따라 certifi 2026.7.22를 공식 2026.11.20 wheel로 교체했다. 고정된 PyPA 데이터베이스에서 관련 공지 134건을 검토했고 새 버전에 적용되는 공지는 0건이다. [범위, DB 커밋, 출처](../DEPENDENCIES.md), [SBOM](../configs/release-sbom.cdx.json)

## Release Decision

| 상태 | 기능 |
| --- | --- |
| IMPLEMENTED | Streamable HTTP, 요청별 권한, 상태 조회, 백업, 유실 검출, 출처 최신성 표시와 선택형 모집 자료 |
| PASSED | macOS stdio와 내부 ASGI의 공개 7개 도구, 기존 ID와 이력 보존, 합성 사용자 격리, 선택형 자료 재설치, 180초 부하와 강제 종료 후 DB 복구 |
| PARTIAL | 섬세한 마감시각과 자격 추출, 대학 범용 수집기, 3개 OS 배포와 운영 인증 |
| FAILED | 별도로 시도한 Apple 기기 내 모델의 실제 생성 7회. 도구 선택 전 오류 `-1` |
| BLOCKED | CHIRON 자체 직접 HTTPS와 실제 HTTP, REST 소켓, 외부 IdP 및 승인된 공개 엔드포인트, Windows, Ubuntu 실기 |
| NOT_TESTED | 필수 9조합의 자연어 응답, 24시간 연속 시험, 실제 구직자 대상 추천 적합성과 시간 절감 |
| UNSUPPORTED | 이 후보에서 재개형 SSE 구독과 다중 인스턴스에 걸친 한도 공유. 외부 제품의 지역, 계정별 조건은 플랫폼 문서 참조 |

팀의 로컬 평가에는 `0.2.2rc1`을 사용한다. 실사용자 개인 데이터를 취급하는 외부 서비스와 공모전 제출본은 운영 검증과 승인을 마친 뒤 결정한다. 원격 푸시, CI 실행, 과금 모델 호출, 외부 배포와 공모전 제출은 이번 배포 기록에 포함되지 않는다.

## Next Development

1. 허용된 네트워크에서 TLS, robots, 실제 게시물과 첨부, SQLite 저장, MCP 조회, 실제 HTTP 소켓을 순서대로 확인한다. 사전에 고정한 대학 10곳의 실패, 빈 목록, 미시도 사유를 모두 보존한다.
2. 독립 표본에서 놓친 고정 마감 3건과 시간 정밀도가 낮았던 2건의 표현을 분석한다. 개선 결과는 별도로 정한 새 모집 공고에서 다시 측정하고 공식 질문, 필수 자격, 제출서류 근거를 확충한다.
3. 승인된 IdP와 합성 계정에서 PKCE, 철회와 키 교체까지 검증한다. Windows 11과 Ubuntu 실기, 실제 Claude Code, Gemini CLI와 자연어 시나리오 A~G, 24시간 동시 읽기, 쓰기 시험을 완료한 뒤 정식 버전을 판단한다. [남은 문제](../KNOWN_ISSUES.md)

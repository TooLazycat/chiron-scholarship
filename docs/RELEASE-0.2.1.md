# PROJECT CHIRON v0.2.1rc1 검증 보고서

아래 수치는 v0.2.1rc1 당시 기록입니다. 현재 사용자가 설치할 버전과 최신 실기 결과는 [설치 안내](INSTALLATION.md)와 [검증표](TESTING-MATRIX.md)에서 확인하세요.

**Universal MCP Integration & Distribution | 2026년 11월 28일 | 팀 테스트용 릴리스 후보**

Apple Silicon Mac에서는 하나의 CHIRON Core와 MCP 서버를 세 Python 버전에 오프라인 설치했습니다. 실제 Codex CLI에서 필수 시나리오 16개를 통과했습니다. 필수 운영체제의 실기 설치는 1/3, 실제 클라이언트 종단 검증은 1/9입니다. 이 결과로 배포 버전을 `0.2.1rc1`로 정했습니다.

## Release Summary

| 항목 | 결과 |
| --- | --- |
| 기준 | 로컬 태그 `v0.2.0rc1`의 Git 커밋 `81c70a1cfc8ae2b2a8ad9fa2d9a92e8ac6934d38`을 독립 작업 폴더에서 재실행 |
| 구현 | `dddf71e`에서 공통 설치기, 공개 조회, 클라이언트 패키지와 PDF 판독기 추가. `5c2eec9e571f2861f44281b6013afea36449649c`에서 기존 DB 수리, 레거시 MCP 연결과 세 가지 Mac ABI 동봉을 검증 |
| 배포 식별 | Python 및 wheel 버전 `0.2.1rc1`, 플러그인 SemVer `0.2.1-rc.1`. 문서와 실험 기록까지 포함한 소스 커밋은 ZIP 안의 `RELEASE-MANIFEST.json`에 기록 |
| wheel | 185,168바이트. SHA-256 `60cf0276b304d37e1a0515eee29caf887ba65ba01b11418c481b898f8349966f` |
| 설치 | ZIP을 풀고 Apple Silicon Mac에서는 예를 들어 `python3.14 scripts/install.py install --client codex --offline --yes`. 설치 판단은 `python3.14 scripts/install.py doctor`와 해당 클라이언트에서 실제 호출로 확인 |

## Roadmap Status

전체 로드맵의 데이터 모델, 저장, 개인화, 지원 준비와 수집기 검증 기반을 유지하면서 Phase 7의 MCP 연결과 Phase 8~9의 배포 검증 및 온보딩을 진행했습니다. 이번 릴리스의 Phase 1~4는 구현 및 Mac 실기를 확인했고, Phase 5의 직접 수집과 Phase 6의 다른 운영체제 및 클라이언트는 부분 완료입니다. Phase 7~8의 Mac 수명주기, 보안 회귀 및 재현 패키지를 준비했습니다. 전국 대학 확장, 독립 평가, 실제 빌더 연동은 진행 중입니다. [전체 로드맵](../ROADMAP.md), [변경 이력](../CHANGELOG.md)

## Compatibility Matrix

| 대상 | 코어 설치 / MCP 프로토콜 | 실제 클라이언트 |
| --- | --- | --- |
| macOS 27.2.1 arm64, CPython 3.12.16, 3.14.7, 3.15.2 | 세 인터프리터에 SDK 1.30.0, pypdf 7.2.0과 맞는 네이티브 wheel 설치. 한국어 검색과 공개 도구 7개 및 stdio 재접속 성공 | Codex CLI 0.171.0 + Python 3.14.7 통과. Claude Code와 Gemini CLI는 해당 프로그램이 없어 BLOCKED |
| Windows 11 x64, Ubuntu x64 | 실기 접근이 없어 BLOCKED | 세 클라이언트 모두 BLOCKED |

Codex app-server의 실제 RPC를 통해 검색, 상세, 출처 상태, 근거, 개인 추천과 지원서 초안을 호출했습니다. 모델의 자연어 도구 선택이나 유료 모델 응답은 시험하지 않았습니다. Claude Desktop MCPB를 포함한 플러그인 5종의 런처는 Mac에서 실제 SDK로 검사했습니다. Claude Desktop UI, 일반 ChatGPT, Gemini 웹 및 카카오의 실계정 연결은 별도 항목입니다. [필수 9개 조합과 16개 절차](TESTING-MATRIX.md), [호환성 정책과 공식 사양](PLATFORM-COMPATIBILITY.md)

## Test Results

| 실행 환경 | 실행 | 통과 | 실패 | 건너뜀 |
| --- | ---: | ---: | ---: | ---: |
| 기존 0.2.0rc1 기본 환경 | 175 | 172 | 0 | 3 |
| 기존 0.2.0rc1 MCP SDK 포함 | 175 | 175 | 0 | 0 |
| 0.2.1rc1 기본 환경, Python 3.12 / 3.14 / 3.15 각각 | 248 | 234 | 0 | 14 |
| 0.2.1rc1 MCP와 PDF 포함, 같은 세 버전 각각 | 248 | 246 | 0 | 2 |

새 버전은 각 환경에서 같은 248개 사례를 실행했습니다. 기본 환경의 생략 이유는 선택 의존성과 운영체제입니다. SDK를 갖춘 Mac에 남은 2개는 Windows DACL과 Linux 확장 속성 시험입니다. 실험 시작과 종료의 코드 지문을 비교했고, 3개 ABI 모두 독립 검증 항목 9개를 통과했습니다. Ruff 검사와 포매팅 검사도 통과했습니다. [이전 버전](../benchmarks/compatibility/baseline_v020rc1.json), [3.12](../benchmarks/compatibility/candidate_macos_312.json), [3.14](../benchmarks/compatibility/candidate_macos_314.json), [3.15](../benchmarks/compatibility/candidate_macos_315.json)

| Mac 실측 항목 | 결과 |
| --- | --- |
| C02 설치부터 제거까지 | 단일 순차 실험 81.003초. 첫 RC wheel 오프라인 설치 30.422초, 같은 wheel 재설치 6.721초, 최종 wheel로 업데이트 24.409초 |
| 설치된 최종 MCP 서버의 프로세스 시작부터 초기화 | 5개 프로세스 중앙값 450.239ms, p95 470.206ms |
| 초기화 뒤 218건에서 ‘장학’ 3건 검색 | 25회 중앙값 13.089ms, p95 14.454ms |
| 서버 자식 프로세스 최대 RSS | 74,022,912바이트, 약 70.6MiB |
| 모델 및 유료 API | 검증 중 호출 0회 |

이 수치는 한 Mac에서 얻은 값입니다. 신규 설치, 전체 프로그램 재시작, 이미 열린 서버의 질의 시간을 각각 측정했습니다. [실험 절차와 시간](../benchmarks/compatibility/installed-lifecycle.json), [프로토콜 측정](../benchmarks/compatibility/latency.json)

## Collection Benchmark

- CHIRON 내장 수집기는 공식 게시판의 HTTPS 응답을 읽어 HTML에서 링크와 본문을 파싱합니다. 공고 검색은 저장소를 조회합니다. 외부 원문 대조와 표본 재생을 엔진의 실시간 수집 성공에 더하지 않습니다. [수집 코드 경로](modules/collection-engine.md)
- 공개 관측 218건을 복원했고 ID와 대표 URL 218쌍이 모두 기준과 일치했습니다. 필드 보강으로 마감 근거가 있는 공고는 7건에서 10건, 지원 자격의 부분 근거가 있는 공고는 0건에서 3건이 됐습니다. 기존 369개 필드의 값과 근거를 유지했습니다. 새 표본 DB에 적용하며 기존 사용자 DB는 자동으로 덮어쓰지 않습니다. [필드별 근거](../benchmarks/compatibility/sample_fields_021.json)
- 앞서 선정한 4개 대학에 대한 규칙 검증은 1/4에서 2/4, 확보한 목록의 재현은 17/27에서 27/27로 개선됐습니다. 보완 후 같은 자료로 다시 시험한 값입니다. 고정 마감 25건 중 20건을 제공했고, 제공한 날짜는 20/20 정확했습니다. [수집 실험](../benchmarks/compatibility/collection_021.json)
- 기존 운영 수집 MCP로 인하대 전기전자공학부 및 한국지능정보사회진흥원 공고 1건씩의 목록과 상세를 프로그램으로 읽어, 빈 CHIRON DB에 반영하고 MCP로 근거를 확인했습니다. 내장 HTTPS로 시도한 서울대 게시판은 robots.txt DNS 오류에서 중단됐고, 실제 REST 수신은 loopback bind 권한 오류로 미검증입니다. [기존 MCP의 실제 응답](../benchmarks/compatibility/connected_sources.json), [직접 HTTPS 및 REST 단계](../benchmarks/compatibility/direct_probe.json)
- 후보 161개교 중 공개 웹 목록과 상세를 대조한 곳은 22개교, 해당 공고는 112건입니다. 전국 100개 대학에 대한 내장 직접 수집과 미사용 학교의 신규 평가가 남아 있습니다.

## Security & Reliability

기본 연결은 공개 읽기 전용입니다. 개인 기능에는 승인한 별도 연결과 토큰 파일을 사용합니다. 공개 조회 시 개인 DB 생성, 합성 계정 간 교차 노출, 확인되지 않은 경험의 초안 포함 여부를 시험했습니다. 세 오프라인 키트의 공식 wheel 30개씩을 해시와 ABI로 확인했습니다. 실사용자 프로필, 개인 DB, 비밀키와 공식 첨부 원문은 릴리스에 넣지 않았습니다.

이전 v0.1 합성 DB를 네 경로로 업데이트했습니다. 공개 스키마가 1에서 6으로 변경된 후 공고 2개 ID와 URL, 개인 계정 2개, 프로필 2개, 경험 1개가 보존됐습니다. 개인 DB 전체 바이트 해시도 전후가 일치했습니다. 동일 wheel 재설치의 중복 등록은 0건이었고, 제거 후 기존 Codex 설정이 바이트 단위로 동일했습니다. Windows ACL, 타 OS에서의 실제 동시 실행, 전체 의존성 보안 권고 자동 감사는 미검증입니다. [이전 버전 이관](../benchmarks/compatibility/legacy_upgrade.json), [오프라인 설치 3종](../benchmarks/compatibility/embedded_install.json), [보안 정책](../SECURITY.md)

## Distribution

공통 ZIP에는 전체 소스, 표본, `dist/`의 범용 wheel, `dist/plugins/`의 OpenAI portable, Codex marketplace, Claude Code, Claude Desktop MCPB, Gemini CLI 등 5개 패키지와 Mac용 오프라인 키트가 들어 있습니다. Windows PowerShell은 `py -3 scripts/install.py install --client codex --yes`, macOS와 Linux는 `sh install.sh install --client codex --yes`를 사용합니다. Claude Code는 `--client claude`, Gemini CLI는 `--client gemini`를 지정합니다. Windows 및 Linux의 MCP 설치에는 패키지 네트워크 또는 대상 OS에 맞게 준비한 키트가 필요합니다. 시스템 전역 설치와 공용 서버 배포는 필요하지 않습니다. [한국어 설치](INSTALLATION.md), [English installation](installation/EN.md), [업데이트 및 제거](UPDATE-AND-UNINSTALL.md)

## Next Release

1. Windows 11 x64 및 Ubuntu x64 머신에서 실제 설치와 권한, 프로세스 종료, 한국어 경로, 동시 쓰기를 검증합니다. 이어서 각 OS의 실제 Codex, Claude Code, Gemini CLI에서 16단계를 실행합니다. macOS의 남은 두 클라이언트와 Python 3.13도 검증 대상입니다.
2. 정상적인 외부 네트워크와 loopback을 허용한 호스트에서 HTTPS, robots, 목록, 상세, 첨부, SQLite, MCP 조회, REST 소켓을 연결한 시험을 실행합니다. 새로운 학교를 선정한 뒤 결과를 측정합니다. GitHub Actions의 수동 워크플로는 작성됐고 원격 실행은 별도 승인이 필요합니다. [CI 운영](platforms/ci.md)
3. 공개 예정인 카카오 빌더 가이드에서 전송 및 인증을 확인하고 공개 조회 도구부터 연결합니다. 외부 공개와 공모전 제출 전에는 자료 이용 조건과 코드 동결 일정을 확인합니다. [공모전 규정](BUILDER.md), [미해결 항목](../KNOWN_ISSUES.md)

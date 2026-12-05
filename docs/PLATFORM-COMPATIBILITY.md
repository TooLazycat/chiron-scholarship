# 플랫폼별 연결 범위

## v0.4.0 공개 알파

설치 ZIP은 macOS arm64 CPython 3.14용 공개 MCP 오프라인 의존성을 포함한다. 지원 서류 생성에는 Python 3.12 이상, 출력용 의존성과 한글 글꼴이 필요하다. 운영체제별 제품 시험과 실제 클라이언트 호출은 각 실행 기록에서 확인한다. [설치 옵션](RELEASE-0.4.0.md), [제품별 네이티브 시험](../verification/copilot-040/final-release/native-2d0d301.json)

## v0.3.3 공개 알파와 이전 검증

이전 공개판을 재현할 때에는 `v0.3.3`을 명시한다. Apple Silicon과 CPython 3.14에서 개발 빌드의 오프라인 설치를 확인했다. v0.3.3의 Windows와 Ubuntu 네이티브 설치는 별도 실기가 필요하다. [대상 환경과 검증 범위](RELEASE-0.3.3.md) 이전 결과는 제품 커밋별로 보관한다. rc6의 기준은 `5f52167`이다. macOS arm64용 잠금 파일과 의존성은 Windows x64와 Ubuntu x64에 각각 맞는 파일로 교체한다. 장비 결과는 네이티브 설치, MCP 통신, 실제 클라이언트 호출, 모델의 자연어 선택 단계별로 기록한다. [장비별 명령](DEVICE-VERIFICATION.md), [제품별 관측표](TESTING-MATRIX.md)

## v0.3.0 로컬 연결

설치 방식과 제품 호출 기록은 각각 [v0.3.0rc2 설치](INSTALLATION.md)와 [후보 검증](RELEASE-0.3.0rc2.md)에 있습니다. Codex, Claude Code, Gemini CLI 9개 조합의 분모는 유지합니다. Claude Desktop, ChatGPT Desktop과 Work, Antigravity App, CLI와 IDE 결과는 별도로 기록합니다.

2026년 12월 1일 기준 ChatGPT와 Codex, Claude Desktop과 웹, Gemini CLI와 Antigravity의 공식 연결 경로를 갱신했습니다. 로컬 개인 사용은 클라이언트별 키와 하나의 데이터 폴더를 사용합니다. 승인된 시제품 연결과 실제 계정의 자연어 사용 증거는 별도로 기록합니다. [앱 연결 절차](NATIVE-AI-CONNECTION.md), [개인 권한](LOCAL-MEMORY.md)

## v0.2.2rc2 실기

M1에서 Codex CLI 0.171.0이 실제 공개 MCP 도구를 호출했습니다. 같은 장비의 Claude Code와 Gemini CLI는 실행 파일을 찾지 못했고, Windows와 Ubuntu 클라이언트 및 실제 자연어 모델은 시험을 기다립니다. 현재의 9개 조합은 [실기 검증표](TESTING-MATRIX.md)에 있습니다.

## v0.2.2rc1 플랫폼 조사

2026년 11월 28일 공개 사양을 다시 확인했습니다. OpenAI의 로컬 마켓플레이스, Claude Code의 `.mcp.json`, Claude Desktop의 확장 설치, Gemini CLI의 확장 manifest는 아래 표에 명시한 연결 방식입니다. ChatGPT 웹의 원격 연결이나 터널, Gemini 웹의 계정, 지역 자격은 로컬 등록과 별도로 확인해야 합니다. [OpenAI 패키징](https://developers.openai.com/plugins/build/plugins), [ChatGPT 웹](https://developers.openai.com/plugins/deploy/connect-chatgpt), [Claude manifest](https://code.claude.com/docs/en/plugins/manifest-reference), [Gemini 확장](https://geminicli.com/docs/extensions/reference/)

| 환경 | 실제 측정 | 자연어 도구 선택(L4) |
| --- | --- | --- |
| Codex CLI 0.171.0, macOS | 기존 릴리스와 이번 후보에서 실제 app-server가 공개, 개인 MCP 도구를 호출했습니다. 0.2.1rc1→0.2.2rc1 업데이트 시나리오 16개 통과. [실기 기록](../benchmarks/operational/codex_update_022/installed-lifecycle.json) | 이 평가에서는 모델 계정 세션을 호출하지 않아 미측정 |
| Claude Code 및 Gemini CLI | 패키지 manifest와 stdio 서버를 검증했습니다. 이 Mac의 PATH에는 해당 CLI가 없었습니다. | 네이티브 모델 세션 미측정 |
| Apple Foundation Models, macOS 27.2.1 arm64 | 온디바이스 `SystemLanguageModel.default`가 `available`을 반환했습니다. 합성 질문 A~G로 실제 생성을 각각 요청했습니다. | 7건 모두 응답 생성 전 `FoundationModels.LanguageModelError` 코드 `-1`. 도구를 선택한 모델 턴 0건, 품질 미측정 |

Apple의 기기 내 모델과 CHIRON MCP의 로컬 평가를 연결하는 경로는 독립된 시험용 클라이언트입니다. 공급업체 앱별 자연어 사용성은 실제 앱의 대화를 별도로 측정해야 합니다. [Apple 공식 모델 설명](https://developer.apple.com/documentation/foundationmodels/systemlanguagemodel), [질문과 판정 방법](NATURAL-LANGUAGE-EVALUATION.md)

**2026년 11월 28일 한국시간 기준**입니다. 이 RC는 같은 컴퓨터에 설치한 CHIRON MCP 런타임과 공개 공고 DB를 로컬 표준 입출력으로 연결합니다. macOS에서 배포본 다섯 개를 각각 풀어 실제 MCP SDK로 초기화하고, 각 배포본이 같은 표본 공고를 읽는 것을 확인했습니다. 각 제품에 로그인해 대화한 결과와 운영체제별 실기 검증은 별도 열에 표시합니다.

| 클라이언트 | 공식 지원 경로 | CHIRON에서 확인한 결과 |
| --- | --- | --- |
| OpenAI Agent Plugins | 루트 `plugin.json`, `mcp.json`, stdio와 `${PLUGIN_ROOT}`. 로컬 실행 패키지는 데스크톱용으로 분류됩니다. [포맷](https://developers.openai.com/plugins/build/plugins) [로컬 실행](https://developers.openai.com/plugins/deploy/desktop-only) | 이 패키지의 두 JSON 파일을 공식 Agent Plugins 1.0.0 JSON Schema로 검증. 패키지에서 시작한 프로세스에서 공개 도구 7개 확인 |
| ChatGPT Desktop 및 Codex | 프로젝트의 `.agents/plugins/marketplace.json`과 `.codex-plugin/plugin.json` 호환 형식. ChatGPT Desktop은 macOS와 Windows를 지원하며 Ubuntu, Debian, Fedora의 x64 및 ARM64용 Linux 프리뷰도 제공합니다. [로컬 마켓플레이스](https://developers.openai.com/plugins/build/plugins) [Linux 프리뷰](https://learn.chatgpt.com/docs/linux/linux-app) | Codex CLI 0.171.0에서 압축 해제한 마켓플레이스를 1회성 설정으로 조회해 `chiron@chiron-local`의 버전 `0.2.1-rc.1`, 미설치 및 비활성 상태를 확인. 패키지 런처의 SDK 검색 성공. 설치 대화창과 UI 도구 호출은 미검증 |
| ChatGPT 웹 | 계정 및 조직 정책에 맞는 사용자 지정 MCP를 연결할 수 있습니다. 개발 테스트에는 도달 가능한 HTTPS endpoint 또는 OpenAI Secure MCP Tunnel을 사용합니다. 터널 클라이언트가 표준 입출력 서버에 연결할 수도 있습니다. [연결 절차](https://developers.openai.com/plugins/deploy/connect-chatgpt) [터널](https://developers.openai.com/api/docs/guides/secure-mcp-tunnels) | 로컬 번들에는 터널, 공개 MCP 주소 및 웹 인증이 설정되어 있지 않습니다. 웹 연결 미검증 |
| Claude Code | 플러그인 manifest는 `.claude-plugin/plugin.json`, 로컬 서버 선언은 `.mcp.json`. 마켓플레이스는 로컬 폴더를 소스로 등록할 수 있습니다. [Manifest](https://code.claude.com/docs/en/plugins/manifest-reference) [마켓플레이스](https://code.claude.com/docs/en/plugins/create-marketplace) | 마켓플레이스 경로를 따라 패키지 안에서 실행하고 같은 공고를 조회. Claude Code 자체 로그인 세션은 미검증 |
| Claude Desktop | 설정의 개발자 확장에서 `.mcpb`를 선택해 설치할 수 있습니다. Node 런타임이 내장되어 있습니다. Linux 앱은 Ubuntu와 Debian의 x64 및 arm64용 베타입니다. [확장 설치](https://support.claude.com/en/articles/10949351-getting-started-with-local-mcp-servers-on-claude-desktop) [앱 지원 범위](https://claude.com/download) | MCPB 0.3의 `manifest.json`, 시작 파일, ZIP 무결성 및 stdio 호출 확인. 서명, Desktop UI의 설치 수락 및 Linux 베타에서의 실행은 미검증 |
| Claude 웹 | 웹 커넥터는 원격 MCP에 연결합니다. [Claude 커넥터 구분](https://support.claude.com/en/articles/11725091-when-to-use-desktop-and-web-connectors) | 원격 등록 및 웹 도구 호출 미검증 |
| Gemini CLI | `gemini-extension.json`, `${extensionPath}`, 로컬 확장 설치 경로를 제공합니다. CLI 문서의 운영체제 예시는 macOS 15 이상, Windows 11 24H2 이상과 Ubuntu 20.04 이상이며 Node.js 20 이상을 요구합니다. [확장](https://geminicli.com/docs/extensions/reference/) [설치 요건](https://geminicli.com/docs/get-started/installation/) | 확장 규칙대로 해석한 시작 명령에서 MCP 검색 성공. Gemini CLI 로그인 또는 모델 호출은 미검증 |
| Gemini 웹 및 모바일 | Google 공식 도움말의 조건은 미국 내 만 18세 이상, 개인 Google 계정, 기록 켜짐, 영어 사용입니다. 웹의 Connected Apps에서 표준 MCP 서버 URL을 등록해야 웹과 모바일에서 사용할 수 있습니다. [공식 연결 안내](https://support.google.com/gemini/answer/17209137) | 한국 내 제공은 공식 안내 범위 밖입니다. Gemini 웹 서버 URL, 인증 및 모델 대화 미검증 |

## 프로토콜과 설치 표준

| 항목 | 2026년 11월 28일 적용 범위 |
| --- | --- |
| MCP 버전 | 공식 현행 명세는 2026-07-28입니다. 이 RC는 기존 서버와의 호환을 위해 Python SDK 1.30.0을 고정했습니다. 실제 초기화에서 합의한 버전은 2025-11-25입니다. 최신 명세의 전체 기능은 미검증입니다. [공식 버전 정책](https://modelcontextprotocol.io/specification/versioning), [SDK](https://github.com/modelcontextprotocol/python-sdk) |
| Codex MCP | 사용자 또는 신뢰한 프로젝트에서 로컬 stdio 서버를 연결할 수 있습니다. 공식 CLI 등록과 임시 클라이언트 설정을 실제로 검사했습니다. 조직의 허용 목록 및 사용자 승인은 해당 워크스페이스에서 확인합니다. [공식 MCP 설정](https://developers.openai.com/codex/mcp/), [실제 등록 범위](platforms/client-registration.md) |
| ChatGPT와 Apps SDK | OpenAI의 기존 Apps SDK 문서는 현재 플러그인 개발 문서로 연결됩니다. CHIRON은 공식 portable manifest 및 로컬 런처를 제공합니다. 웹용 원격 호스트, 터널과 조직 개발자 모드의 실계정 승인은 미검증입니다. [공식 개발 문서](https://developers.openai.com/apps-sdk/), [공식 데스크톱 범위](https://developers.openai.com/codex/app/) |
| Agent Skills | 공통 공개 조회 안내를 `SKILL.md`로 제공합니다. 이 텍스트는 플러그인 안의 실행 파일이나 서버 권한을 변경하지 않습니다. [규격](https://agentskills.io/specification) |
| Python wheel | CHIRON 자체는 `py3-none-any`입니다. MCP 전이 의존성의 네이티브 wheel은 OS, CPU 및 Python ABI마다 검증합니다. [PyPA 규격](https://packaging.python.org/en/latest/specifications/binary-distribution-format/), [버전과 원본 목록](../DEPENDENCIES.md) |

## Google 계정 조건

Google은 **2026년 6월 18일**부터 Gemini CLI에서 무료 개인 계정, Google AI Pro와 Google AI Ultra의 개인 로그인 요청 처리를 중단하고 Antigravity CLI로의 이전을 안내했습니다. 당시 공식 공지에서 API 키 인증과 Gemini Code Assist 기업 라이선스를 별도로 다뤘습니다. 기존 Standard와 Enterprise 계약에는 2026년 11월 10일 갱신된 별도 종료 일정이 적용됩니다. 인증 방식과 계약을 확인한 뒤 해당 클라이언트를 선택해야 합니다. 이 RC에서 Antigravity 자동 이전 호환성이나 유료 API 사용은 검증하지 않았습니다. [개인 계정 정책](https://developers.google.com/gemini-code-assist/docs/deprecations/code-assist-individuals) [CLI 팀 공지](https://github.com/google-gemini/gemini-cli/discussions/28017) [기업 플랜 일정](https://docs.cloud.google.com/gemini/docs/codeassist/sunset)

## 공모전

Be My Agent 공식 안내에서 카카오 빌더 공개 예정일은 **12월 4일**, 작품 제출 마감은 **12월 11일 15시 KST**입니다. 기획서 PDF, 시연 영상 링크 및 빌더에서 발급한 운영 엔드포인트를 제출하고 심사위원이 이를 실행합니다. 제출 자료는 마감 이후 수정할 수 없고, 제출한 에이전트는 결과 발표일인 **12월 21일**까지 수정 제한이 있습니다. 11월 28일 현재 이 릴리스에서 카카오 빌더의 실제 외부 전송, 인증, 심사용 접근 권한 및 실행을 확인하지 못했습니다. 로컬 패키지에는 심사용 운영 엔드포인트가 없습니다. [공식 공고 및 심사 규정](https://aifactory.space/ko/competitions/9323)

## 시험 범위

`jsonschema` 4.26.0으로 배포본 안의 JSON을 검사했습니다. OpenAI Plugin과 MCP에는 공식 1.0.0 스키마(Draft 2020-12), Claude Desktop에는 MCPB 0.3 공식 스키마(Draft 7, Git blob `64471c546cafcc17ce30432540d5887750ee5f83`)를 사용했습니다. 세 파일 모두 오류 0건입니다. Claude Code와 Gemini CLI는 공식 확장 명세에 명시된 파일 경로와 공통 런처를 계약 테스트로 검사했습니다. 클라이언트별 설치 UI 및 서명 검증은 별도입니다. [Plugin 스키마](https://agent-plugins.org/schemas/1.0.0/plugin.schema.json) [MCP 스키마](https://agent-plugins.org/schemas/1.0.0/mcp.schema.json) [MCPB 0.3 스키마](https://github.com/modelcontextprotocol/mcpb/blob/main/schemas/mcpb-manifest-v0.3.schema.json)

프로토콜 검사는 macOS arm64, Node.js 24.22.1, Python 3.14.7, MCP Python SDK 1.30.0에서 실행했습니다. 임시 런타임에 표준 위치와 다른 합성 공고 DB 경로를 기록했고, 앱에 `CHIRON_DATA_DIR`을 전달하지 않은 상태로 다섯 진입점에서 공개 도구 일곱 개와 동일한 공고 ID를 확인했습니다. 개인 DB는 생성되지 않았습니다. 별도 시험에서 경로 불일치, 손상된 설치 기록 및 공개 DB 누락 시 다른 DB 생성 없이 멈추는지 확인했습니다. Windows와 Linux의 런타임 경로 조합은 고정 입력으로 검사했습니다. [배포 형식과 재현 명령](PLUGIN-DEVELOPMENT.md)

같은 macOS에서 설치 관리자가 CPython 3.14 및 3.15용 오프라인 패키지로 만든 런타임도 검사했습니다. 각 런타임의 사용자 지정 데이터 디렉터리를 런처가 설치 기록에서 찾아, 5개 배포본 모두 공개 공고 218건과 같은 `장학` 검색 결과 ID를 반환했습니다. 10개 연결을 읽기 전용 동결 모드로 실행했습니다.

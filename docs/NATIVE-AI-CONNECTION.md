# AI 앱에서 CHIRON 연결하기

2026년 12월 2일 KST에 OpenAI, Anthropic, Google의 공식 설치 및 지원 문서를 대조했습니다. 우선 설치 관리자에서 CHIRON MCP 런타임을 설치하고 `chiron-core doctor --json --probe`로 응답을 확인하세요. 배포 ZIP의 `dist/plugins/` 아래에 같은 런처를 쓰는 클라이언트 패키지 6종과 설치 스킬 ZIP 1종이 있습니다. 일반 공개 플러그인에는 공고 검색과 근거 조회 권한을 부여합니다. 개인 기록을 공유하려면 [클라이언트 키를 각각 등록](LOCAL-MEMORY.md)합니다. [설치 관리자](INSTALLATION.md)

0.4.0 후보의 개인 stdio 연결에서는 등록한 포트폴리오를 바탕으로 공식 공고 URL 한 건에서 시작할 수 있다. 설치한 문서별 편집 지침을 사용하려면 지원 준비 권한에 더해 윤문을 허용하고 공유 범위를 지정한다. [포트폴리오 등록부터 로컬 검토까지](OWNER-APPLICATION-PILOT.md)

## 공개 알파에서 연결할 위치

| 사용할 앱 | v0.3.3 연결 경로 |
|---|---|
| Codex, ChatGPT 데스크톱의 로컬 실행 환경 | Codex 사용자 MCP 등록 또는 저장소 마켓플레이스. ChatGPT는 플러그인을 설치한 뒤 로컬 대화에서 선택한다. |
| Claude Desktop, Claude Code | Desktop에는 MCPB를 설치한다. Code에는 Claude 플러그인 또는 stdio MCP를 등록한다. |
| Antigravity와 Gemini CLI | Antigravity는 전용 플러그인의 로컬 서버를 활성화한다. Gemini CLI는 확장의 `mcpServers`를 사용하며 계정에 적용되는 인증 정책을 확인해야 한다. |
| 일반 웹 또는 모바일 앱 | 해당 공급업체가 허용한 계정, 지역, 원격 MCP 연결이 필요하다. 공개 알파가 제공하는 기본 경로는 사용자 컴퓨터에서의 실행이다. |

아래 공급업체별 안내에는 공식 문서와 설정 절차가 있다. 실제 RPC와 모델의 자연어 도구 선택은 [실제 클라이언트 검증](CLIENT-VERIFICATION.md)에서 구분한다.

MacBook Air M1에서 v0.3.1을 시험한 결과, Codex CLI는 공개 도구 7개를 모두 호출했고 Antigravity CLI는 플러그인 규격과 설치, 재시작 후 등록을 확인했습니다. v0.3.3 개발 커밋에서는 로컬 MCP의 공개 연산 7개를 확인했습니다. v0.3.3에서 각 앱이 재시작한 뒤 모델이 도구를 고르는 단계는 별도 실기가 필요합니다. [v0.3.3 설치 기록](../verification/033/recovery/checkpoint-0310085/package.json), [v0.3.1 Codex 원본](../verification/v031/codex.json), [당시 Antigravity 및 앱 식별 기록](../verification/v031/alternative-clients.json)

## rc4에서 다시 확인한 앱

2026년 12월 1일 MacBook Air M1에서 제품 커밋 `1069369`를 사용했다. Codex CLI 0.171.0이 공개 도구 7개를 직접 호출했고, 218개 공고의 ID와 URL을 대조했다. 실제 모델이 장학금 질문을 받고 도구를 선택한 네이티브 앱은 이번 실행에서 0개다. [CLI 9칸 결과](../verification/rc4-quality/native-matrix.json) · [앱별 관측 기록](../verification/rc4-quality/native-availability.json)

| 제품 | 이번 실행에서 확인한 범위 | 자연어 시험에 필요한 조건 |
| --- | --- | --- |
| Codex CLI 0.171.0 | Mac L3 통과. Codex 로그인 상태를 확인했으나 포함 사용량 조회가 실패했다 | 추가 과금 없이 쓸 수 있는 전용 테스트 인증 |
| ChatGPT Desktop 26.1120.50957 | 현재 Work 대화에서 쓸 수 있는 도구 목록에 CHIRON이 없었다 | 로컬 테스트 스레드에 CHIRON 플러그인을 연결 |
| Claude Desktop 6.28899.6 | 새 채팅의 플러그인 메뉴에서 CHIRON을 검색했으나 결과가 없었다. 로컬 MCP 설정에도 등록되지 않았다 | 테스트용 OS 계정 또는 기기에서 인증 후 공개 MCPB 설치 |
| Claude Code, Gemini CLI | 이 세션의 실행 경로에서 두 CLI를 찾지 못했다 | 검증 기기에 해당 CLI와 승인된 인증 준비 |
| Antigravity CLI 1.4.12 | 임시 프로필에 등록한 서버가 공개 도구 7개를 제공했다. 로그인 화면까지 실제 도구 호출은 0건이었다 | 테스트 프로필 로그인 후 장학금 검색과 원문 조회 실행 |

Claude Desktop의 공식 안내는 해당 사용자의 설정에서 확장을 설치하는 방법을 제공한다. 기존 계정에 로그인한 상태로 사용할 별도 Desktop 테스트 프로필은 확인하지 못했다. `CLAUDE_CONFIG_DIR`은 Claude Code의 환경변수다. 기존 Work 터미널 중계에서 모델이 도구를 고른 1건은 해당 실행 경로의 기록으로 보존한다. [Desktop 확장](https://support.claude.com/en/articles/10949351-getting-started-with-local-mcp-servers-on-claude-desktop) · [Code 설정](https://code.claude.com/docs/en/settings) · [기존 모델 검증](../verification/v030rc4/README.md)

## ChatGPT와 Codex

ChatGPT 데스크톱에서 로컬로 실행할 수 있는 계정과 세션이라면 `chiron-codex-marketplace-*.zip`을 푼 프로젝트를 엽니다. 그 루트의 `.agents/plugins/marketplace.json`에 `chiron`이 있습니다. 앱의 플러그인 화면에서 이 로컬 마켓플레이스 항목을 설치한 뒤 로컬 스레드에서 CHIRON으로 공고 검색을 요청합니다. Codex에서는 공식 MCP 등록으로 같은 로컬 서버를 연결할 수 있습니다. 플러그인의 공개 디렉터리 제출은 승인된 파트너에게만 열려 있습니다. [로컬 마켓플레이스](https://developers.openai.com/plugins/build/plugins), [데스크톱 전용 플러그인](https://developers.openai.com/plugins/deploy/desktop-only), [Codex MCP](https://developers.openai.com/codex/mcp/)

Mac의 Codex CLI 0.171.0에서는 로컬 마켓플레이스 패키지를 새 임시 프로필에 설치했습니다. 실제 Codex 프로세스에서 공개 도구 7개를 찾고 장학 공고를 검색한 뒤 같은 공고 ID의 상세와 원문 근거를 확인했습니다. 이 시험에서는 모델 대화를 시작하지 않았습니다.

ChatGPT 웹에서 사용자 지정 MCP를 사용할 수 있는 계정은 **Plugins → Add custom MCP server**를 엽니다. 승인된 HTTPS의 `/mcp` 주소 또는 해당 워크스페이스에서 권한이 부여된 Secure MCP Tunnel을 선택합니다. 테스트 플러그인 설치를 마쳤으면 새 대화에서 `@CHIRON`을 선택합니다. 포트와 Host, Origin, 도구 범위는 [원격 MCP](REMOTE-MCP.md)의 공개 정책을 따릅니다. 이번 검증에는 터널과 원격 주소가 필요 없는 로컬 서버를 사용했습니다. [사용자 지정 MCP 설명](https://developers.openai.com/plugins/build/app-quickstart), [Secure MCP Tunnel](https://developers.openai.com/api/docs/guides/secure-mcp-tunnels)

## Claude Desktop과 Claude 웹

Claude Desktop 설정의 **Desktop app → Extensions → Manage → Advanced settings → Install Extension**에서 배포 ZIP의 `chiron-claude-desktop-*.mcpb`를 열고 앱을 다시 시작합니다. MCPB는 공개 MCP 서버를 등록합니다. 설치 스킬 파일은 별도 ZIP에 들어 있으며 Desktop 확장 설치 결과만으로 스킬 등록을 확인할 수 없습니다. 공개 검색을 확인한 뒤 개인 모드가 필요하면 `local-client-config claude-desktop`이 출력한 JSON의 서버 하나를 Desktop의 개발자 MCP 설정에 추가합니다. Claude Code에서는 기존 플러그인과 `claude mcp`를 사용할 수 있습니다. [Desktop 확장 설치](https://support.claude.com/en/articles/10949351-getting-started-with-local-mcp-servers-on-claude-desktop), [Claude Code MCP](https://code.claude.com/docs/en/mcp)

Claude 웹의 **Customize → Connectors → Add custom connector**는 Anthropic에서 접근 가능한 승인된 원격 MCP를 사용합니다. 공개 도구부터 확인하세요. 로컬 사용자 단위의 키를 웹 커넥터 인증에 재사용하지 않습니다. [원격 커넥터](https://support.claude.com/en/articles/11175166-about-custom-connectors-using-remote-mcp), [Desktop과 웹 연결 구분](https://support.claude.com/en/articles/11725091-when-to-use-desktop-and-web-connectors)

## Gemini와 Google Antigravity

Gemini CLI의 확장은 `chiron-gemini-*.zip`을 푼 디렉터리를 `gemini extensions install "폴더"`로 지정합니다. Google은 2026년 6월 18일부터 Gemini Code Assist 개인용, Google AI Pro와 Ultra 사용자의 Gemini CLI에서 기존 Google 로그인 방식의 요청 처리를 종료했습니다. 사용할 수 있는 인증 경로는 제품과 계정 유형을 확인하세요. [Gemini 확장](https://geminicli.com/docs/extensions/reference/), [Google 개인 계정 정책](https://developers.google.com/gemini-code-assist/docs/deprecations/code-assist-individuals)

Antigravity 플러그인을 연결할 때는 런타임만 설치하고 `chiron-antigravity-*.zip`을 별도 폴더에 풉니다. 그 폴더에서 `agy plugin validate --strict .`, `agy plugin install .`, `agy plugin list` 순서로 확인하세요. 설정 스킬과 검색 스킬, 공개 stdio 서버가 함께 등록됩니다. App에서는 **Customizations → Installed → MCP Servers**에서 서버를 확인합니다. [Antigravity 플러그인](https://antigravity.google/docs/build-plugins/)

직접 등록 경로를 선택한 경우 Antigravity IDE의 **MCP Servers → Manage MCP Servers → View raw config**에서 `mcpServers` 아래에 CHIRON을 추가합니다. Antigravity CLI에서는 `/mcp`에서 상태를 확인합니다. 공식 파일 위치는 전역 `~/.gemini/config/mcp_config.json` 또는 프로젝트 `.agents/mcp_config.json`입니다. 로컬은 `command`와 `args`, 원격은 `serverUrl`을 사용합니다. [Antigravity MCP](https://antigravity.google/docs/mcp)

MacBook Air M1에서 Antigravity CLI 1.4.12로 전용 ZIP을 검사하고 임시 사용자 경로에 설치했습니다. 플러그인 목록에서 스킬 2개와 서버 1개를 확인하고 제거 후 빈 목록까지 확인했습니다. 이 시험에서는 Antigravity가 도구를 호출하는 단계와 자연어 대화를 검증하지 못했습니다.

Gemini 웹과 모바일의 맞춤 Connected Apps는 미국 내 만 18세 이상, 개인 Google 계정, 기록 설정과 영어 사용 조건의 공식 문서가 있습니다. 한국 계정의 웹과 모바일 연결은 해당 문서의 지원 범위 밖에 있습니다. [Gemini Connected Apps](https://support.google.com/gemini/answer/17209137)

## 합성 데이터로 확인할 요청

| 대화 입력 | 확인할 도구와 반환값 |
| --- | --- |
| 현재 지원할 수 있는 장학금을 찾아줘 | `search_opportunities`의 `mode: scholarship`, 마지막 관측과 모집 여부의 확인 상태 |
| 이번 주 마감되는 대학생 공모전을 알려줘 | `search_opportunities`의 분류와 `closing_by`, 날짜나 시간의 정밀도 |
| 학적과 성적을 반영해 지원사업을 추천해줘 | `find_scholarships`의 적격, 확인 필요, 제외, 대출 목록 |
| 지원 자격을 공식 원문과 대조해줘 | `check_opportunity_eligibility`와 `get_opportunity_evidence`의 규칙, 인용과 미확인 정보 |
| 서류와 신청 준비 절차를 정리해줘 | `get_application_context`의 문항, 서류, 일정과 확인한 경험 |

실제 앱을 검증할 때는 도구 이름, 인자, 응답의 원문 URL과 최종 응답이 맞는지 기록합니다. 같은 테스트를 SDK나 RPC에서 통과한 기록은 대화에서 모델이 도구를 고른 기록과 별도로 둡니다. [검증표](TESTING-MATRIX.md), [합성 시연](SCHOLARSHIP-MVP.md)

## 현재 클라이언트에서 기업별 지원 서류 요청

로컬 지원 준비 권한이 있는 클라이언트에서 “이 공고에 지원할 수 있게 내 포트폴리오로 서류를 준비해 줘”라고 요청하고 공고를 함께 제공한다. 개인 연결에 등록된 `prepare_application_packet`이 작업 ID, 자격 상태, 로컬 파일과 검토 화면을 돌려준다. 중단 후 작업 ID만 주면 이어갈 수 있다. 윤문 권한이 있는 세션에서는 사용자가 지정한 구절을 `request_application_writing`으로 가져오고 `review_application_writing`으로 제안을 검사한다. 소유자가 검증된 수정을 적용하면 새 판본이 생긴다. [개인 권한 설정](LOCAL-MEMORY.md#지원-준비-권한)

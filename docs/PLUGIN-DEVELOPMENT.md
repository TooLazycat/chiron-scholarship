# 로컬 클라이언트 플러그인

먼저 CHIRON 설치 관리자로 MCP 프로필을 설치한 다음 클라이언트용 패키지를 연결합니다. Codex, Claude, Gemini는 같은 관리 런타임에 기록된 공개 공고 DB에서 공고 ID와 원문 근거를 읽습니다. 앱마다 플러그인 또는 직접 MCP 등록 중 한 가지 연결 방법을 선택하세요. 사용자별 등록과 조직 계정 권한은 각 앱에서 관리합니다.

## 배포본 선택

배포본은 공개 설치 ZIP의 `dist/plugins/`에 들어 있습니다. 파일명은 프로젝트 버전을, manifest는 SemVer를 사용합니다. v0.4.0 클라이언트 패키지 7개는 공개 릴리스에서도 각각 받을 수 있습니다. 제품 커밋에서 검증한 설치 스킬로 v0.4.0을 받을 때에는 `--tag v0.4.0`을 명시하세요. [패키지와 SHA256SUMS](https://github.com/jhchoi0309/Project-CHIRON/releases/tag/v0.4.0) GitHub가 공개 성숙도를 Pre-release로 구분합니다. [실제 클라이언트 검증 범위](TESTING-MATRIX.md)

| 대상 | 파일 형식 | 사용 방법 |
| --- | --- | --- |
| OpenAI portable | `chiron-openai-<version>.zip` | 루트에 `plugin.json`과 `mcp.json`이 있는 패키지입니다. 지원 클라이언트의 로컬 플러그인 절차에서 사용합니다. |
| Codex 로컬 마켓플레이스 | `chiron-codex-marketplace-<version>.zip` | 숨김 파일까지 풀고 그 폴더 안에서 `codex plugin marketplace add .` 후 `codex plugin add chiron@chiron-local`. 로컬 마켓플레이스 이름은 `chiron-local`, 플러그인 이름은 `chiron`입니다. |
| Claude Code | `chiron-claude-code-<version>.zip` | 숨김 파일까지 풀고 그 폴더에서 `claude plugin marketplace add .` 후 `claude plugin install chiron@chiron-local`. |
| Claude Desktop | `chiron-claude-desktop-<version>.mcpb` | 파일을 그대로 둔 채 Settings → Desktop app → Extensions의 Manage → Advanced settings → Install Extension에서 선택합니다. 사용자 지정 확장 허용 여부는 관리 정책에 따릅니다. |
| Gemini CLI | `chiron-gemini-<version>.zip` | 압축을 푼 폴더를 `gemini extensions install /absolute/path/to/extension`의 인수로 지정합니다. 계정별 서비스 조건은 [호환성 표](PLATFORM-COMPATIBILITY.md)를 확인하세요. |
| Antigravity App, CLI, IDE | `chiron-antigravity-<version>.zip` | 압축을 푼 폴더 안에서 `agy plugin validate --strict .`와 `agy plugin install .`을 실행합니다. |
| 설치 스킬 | `chiron-installer-skill-<version>.zip` | 설치 절차가 들어 있는 `chiron-install/SKILL.md`를 제공합니다. MCP 프로세스는 별도 런타임에서 시작합니다. |

코드 저장소의 루트도 Codex와 Claude Code용 로컬 마켓플레이스이므로 해당 소스에서 직접 등록할 수 있습니다. 패키지 파일을 추가했을 때는 클라이언트를 다시 열어 도구를 확인합니다. Claude Desktop은 내장 Node 런타임을 사용합니다. 다른 클라이언트에서 `node`를 찾지 못하면 관리자가 제공하는 네이티브 Python stdio 경로를 사용하거나 해당 클라이언트에 Node.js 실행 경로를 제공하세요. 로컬 확장 사용에 따른 CHIRON 측 API 요금은 없습니다. 호스트 앱의 모델 요금이나 계정 자격은 해당 업체 정책을 따릅니다.

## 같은 DB를 찾는 방법

| 환경 | 기본 관리 런타임의 Python 실행 파일 |
| --- | --- |
| macOS | `~/Library/Application Support/CHIRON-runtime/venv/bin/python` |
| Linux | `${XDG_DATA_HOME:-~/.local/share}/chiron-runtime/venv/bin/python` |
| Windows | `%LOCALAPPDATA%\CHIRON-runtime\venv\Scripts\python.exe` |

기본 위치 외에 런타임을 설치했으면 앱에 `CHIRON_RUNTIME_PREFIX`를 절대 경로로 전달합니다. 런처는 그 경로의 `owner.json`이 기록한 소유자와 접두 경로를 확인하고, `current.json`에 저장된 절대 `data_dir`에서 기존 `public.sqlite3`를 엽니다. 설치 시 `--data-dir`로 선택한 폴더도 GUI에 환경변수를 추가하지 않고 사용할 수 있습니다. Windows 네이티브 앱과 WSL은 각각의 OS 런타임과 데이터 위치를 사용합니다. Windows 복구 브랜치의 런처는 8.3 짧은 이름과 원래 이름이 같은 폴더를 가리키면 설치 때 기록한 경로와 일치하는 것으로 처리합니다.

앱에 `CHIRON_DATA_DIR`이 이미 지정돼 있으면 관리자가 기록한 경로와 일치해야 합니다. 불일치, 손상된 설치 기록, 공개 DB 누락은 시작 오류로 표시됩니다. 이때 앱의 환경변수와 설치 관리자의 `status` 출력을 확인하세요. 독립된 두 DB를 사용할 때는 설치 접두 경로를 각각 구성할 수 있습니다.

공통 런처가 호출하는 고정 인수는 `-I -m chiron mcp --collection`입니다. 셸, 자동 설치, 원격 서버 및 로그인 토큰을 사용하지 않습니다. 플러그인은 중간 셸을 거치지 않고 실행 파일과 인수를 구분해 전달합니다. 개인 메모리 기능은 별도 전용 설정의 승인을 받은 사용자만 사용합니다. 공용 플러그인은 토큰이나 토큰 파일 경로를 자식 프로세스에 전달하지 않습니다.

`Install the CHIRON MCP runtime first`가 표시되면 SDK를 포함해 설치한 관리 런타임이 위 경로에 있는지 확인하세요. 도구 목록을 받았지만 이전 공고가 보이지 않을 때는 다른 클라이언트와 데이터 경로가 같은지, 표본이나 실제 공고가 그 DB에 적재됐는지 확인합니다. 기본 활성 도구는 `search_opportunities`, `get_opportunity`, `get_coverage`, `list_sources`, `get_source_status`, `get_opportunity_evidence`, `get_opportunity_history`입니다.

## 빌드 및 검증

```sh
python scripts/build_plugins.py --root . --output dist/plugins
python -m unittest tests.test_client_plugins -v
```

빌더는 저장소가 지정한 manifest와 스킬, Node 기본 모듈만 사용하는 런처를 선택해 ZIP과 MCPB를 만듭니다. 결과 JSON의 SHA-256으로 각 파일을 비교할 수 있습니다. 파일 순서, 권한, ZIP 메타데이터 시각을 고정합니다. 동일한 입력에서 같은 결과가 나오는지 두 경로에 다시 빌드해 검사합니다. 공고 원문, 운영 개인 DB, 계정 파일, 사설 키는 산출물 파일 목록에 들어가지 않습니다.

| 파일 | 담당하는 동작 |
| --- | --- |
| `plugins/chiron/server/launch.cjs` | 관리자 소유권 및 DB 경로 대조, 공개 환경변수 전달, stdio와 프로세스 종료 처리 |
| `plugins/chiron/plugin.json`, `mcp.json` | OpenAI portable identity, stdio 도구 구성 |
| `plugins/chiron/.codex-plugin/plugin.json`, `codex-mcp.json` | Codex 호환 manifest 및 전용 MCP 설정 |
| `plugins/chiron/.claude-plugin/plugin.json`, `.mcp.json` | Claude Code 플러그인과 Claude 전용 경로 변수 |
| `plugins/chiron/manifest.json` | Claude Desktop MCPB 0.3 manifest와 Node 진입점 |
| `plugins/chiron/gemini-extension.json`, `GEMINI.md` | Gemini CLI 진입점과 공개 공고 조회 안내 |
| `scripts/build_plugins.py`, `tests/test_client_plugins.py` | 패키지 구성, 버전 및 로컬 경로 검증, 재현 빌드, 경계별 SDK 프로토콜 시험 |
| `plugins/chiron/.antigravity-plugin/plugin.json`, `mcp_config.json` | 전용 ZIP에는 루트 manifest를 두고 `${PLUGIN_ROOT}`로 같은 런처를 지정합니다. |
| `plugins/chiron/skills/chiron-install/SKILL.md`, `scripts/install_skill.py` | 설치 안내 원본 한 개를 클라이언트 패키지와 단독 스킬 ZIP에 담습니다. 관리형 MCP로 연결할 때는 이 스크립트가 선택한 클라이언트에 설치 스킬과 공고 검색 스킬을 함께 등록합니다. |

설치 스킬과 공고 검색 스킬은 OpenAI portable, Codex, Claude Code, Gemini CLI, Antigravity 패키지에 모두 들어 있습니다. OpenAI 패키지의 `onboardingSkill`은 설치 스킬을 가리킵니다. Claude Desktop 확장은 MCPB 규격의 서버와 런처만 담습니다. 플러그인을 이미 적용한 앱에는 별도의 관리형 MCP 설정이 필요하지 않습니다. [공식 OpenAI 규격](https://developers.openai.com/plugins/build/plugins), [Claude Code 구성](https://code.claude.com/docs/en/plugins), [Gemini CLI 확장](https://geminicli.com/docs/extensions/reference/), [Antigravity 패키지](https://antigravity.google/docs/build-plugins/)

공개 도구가 바뀌면 MCP 서버의 공개 도구 계약과 스킬 안내를 함께 수정합니다. 배포 명세나 OS 경로가 바뀌면 각 패키지의 경로 변수를 그대로 유지한 채 공통 런처를 점검합니다. 프로젝트 버전을 올릴 때 정적 manifest의 SemVer도 함께 갱신합니다. 예를 들어 `0.2.1rc1`은 `0.2.1-rc.1`입니다. 이 검증에는 MCP SDK가 설치된 Python과 Node.js가 필요합니다. 기본 Python만 있는 환경에서는 패키지 검사를 수행하고 선택 의존성에 해당하는 테스트를 건너뜁니다.

## 연결 해제

Codex와 Claude Code는 각각 `codex plugin remove chiron@chiron-local`, `claude plugin uninstall chiron@chiron-local`로 확장을 제거할 수 있습니다. Gemini CLI는 `gemini extensions uninstall chiron`, Antigravity는 `agy plugin uninstall chiron`, Claude Desktop은 Extensions의 관리 화면을 사용합니다. 마켓플레이스 등록도 해제할 경우 앱의 marketplace remove 명령에 `chiron-local`을 지정합니다. CHIRON의 데이터와 관리 런타임은 별도 수명주기로 관리합니다.

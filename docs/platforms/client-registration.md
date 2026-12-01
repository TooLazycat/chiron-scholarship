# Codex, Claude Code, Gemini CLI에 CHIRON 연결

실행 명령과 인증 방식은 아래 절차를 따릅니다. 공개 알파와 이전 후보의 직접 호출 기록은 [장비별 클라이언트 검증](../CLIENT-VERIFICATION.md)에서 확인합니다. 새 설치는 [에이전트 설치](../AGENT-INSTALL.md), 공급업체별 플러그인과 Antigravity는 [앱 연결](../NATIVE-AI-CONNECTION.md)을 따릅니다. 다른 운영체제와 클라이언트는 [실기 판정과 JSON 생성](../CLIENT-VERIFICATION.md)을 사용합니다.

CHIRON을 MCP 선택 의존성까지 설치한 Python을 사용합니다. 아래 명령의 `python`은 그 환경의 실행 파일입니다. `register`는 `chiron-mcp`라는 공개 stdio 서버를 등록합니다. 서버에는 공고 검색, 상세, 근거, 이력과 출처 조회를 위한 도구 7개가 있습니다. 설치 관리자가 등록한 항목은 해당 관리자의 업데이트, 제거 명령으로 관리하세요. 같은 설치 접두 경로에 기록한 소유권과 복구 상태를 재사용합니다.

## 한 프로젝트에서 처음 연결하기

원하는 프로젝트 폴더에서 다음 명령을 순서대로 실행합니다. `codex` 자리에 `claude` 또는 `gemini`도 사용할 수 있습니다. `--data-dir`에는 CHIRON 공개 샘플이나 자신의 공개 DB가 들어 있는 폴더의 절대 경로를 지정합니다. macOS, Linux의 예시 경로는 Windows에서 `C:\Users\me\chiron-data` 같은 경로로 바꿉니다.

```sh
python -I -m chiron.client_config plan codex --data-dir "/absolute/path/chiron-data"
python -I -m chiron.client_config register codex --data-dir "/absolute/path/chiron-data"
python -I -m chiron.client_config probe codex
```

`plan`은 `entry.command`, `entry.args`, 선택한 설정 파일, 같은 이름의 항목과의 충돌을 보여 줍니다. `probe`는 설정을 읽어 `absent`, `managed`, `present_unmanaged`, `conflict`, `recovery_pending` 중 하나를 반환합니다. `client_available`은 현재 `PATH`에서 CLI를 찾은 결과입니다. 실제 서버 접속은 클라이언트에서 확인합니다. Codex, Claude, Gemini 데스크톱 앱의 설치 여부는 각각의 CLI 설치 여부와 별개입니다.

| 클라이언트 | `--scope project` 기본 | 명시적 개인 설정 범위 | 클라이언트에서 확인 |
| --- | --- | --- | --- |
| `codex` | 프로젝트의 `.codex/config.toml` | `--scope user`에서 `$CODEX_HOME/config.toml` 또는 `~/.codex/config.toml` | 프로젝트를 신뢰한 뒤 그곳에서 Codex를 다시 열고 `/mcp`를 실행합니다. 사용자 범위는 `codex mcp get chiron-mcp --json`으로도 확인합니다. |
| `claude` | 프로젝트 루트의 `.mcp.json` | `--scope user`는 `~/.claude.json`, `--scope local`은 같은 파일의 해당 프로젝트 경로 아래 | `claude mcp get chiron-mcp`. 대화형 세션에서 프로젝트 MCP의 최초 연결 승인을 검토합니다. |
| `gemini` | 프로젝트의 `.gemini/settings.json` | `--scope user`에서 `~/.gemini/settings.json` | 신뢰하는 프로젝트에서 `gemini mcp list`를 실행합니다. |

공식 클라이언트의 범위, 표시 방법, 권한 정책은 각 문서에서 확인할 수 있습니다. [OpenAI MCP](https://developers.openai.com/codex/mcp/), [Anthropic MCP](https://code.claude.com/docs/en/mcp), [Gemini CLI MCP](https://geminicli.com/docs/tools/mcp-server/)

`--data-dir`을 생략한 새 등록은 CHIRON CLI와 같은 경로를 사용합니다. `CHIRON_DATA_DIR`가 설정돼 있으면 그 값을 우선합니다. macOS 기본값은 `~/Library/Application Support/CHIRON`, Windows는 `%LOCALAPPDATA%\CHIRON`, Linux는 `$XDG_DATA_HOME/chiron` 또는 `~/.local/share/chiron`입니다. `plan`에서 실제로 선택된 절대 경로를 확인할 수 있습니다. 이미 소유한 항목은 실행 파일과 DB 경로를 유지합니다. 새 경로를 직접 선택하려면 먼저 기존 등록을 해제합니다.

공용 등록 값은 절대 경로의 Python과 인수 배열 `-I -m chiron --data-dir <절대 경로> mcp --collection`입니다. `--python`으로 설치된 다른 Python을 지정할 수 있습니다. 가상환경 실행 파일의 경로와 공백을 보존합니다. `-I`는 현재 프로젝트의 같은 이름 패키지와 `PYTHONPATH`를 Python 모듈 검색에서 제외합니다. 초기 후보의 `-m` 등록은 계속 조회, 해제, 복구할 수 있습니다. `plan`의 `isolation_upgrade_available`가 참이면 `register`를 다시 실행하여 기존 DB 경로에서 `-I`를 활성화합니다. `restore`는 직전 실행 방식까지 복구합니다. 비밀값, 개인 옵션, 신뢰 자동 승인을 설정에 넣지 않습니다. 공식 CLI 명령을 직접 사용할 경우 `plan`이 제공하는 `native_add_argv`와 `native_remove_argv`가 인수별 값을 보여 줍니다. Codex의 자체 `mcp add`는 사용자 범위를 수정하므로 프로젝트 범위에는 이 명령을 제공하지 않습니다. 자체 CLI로 추가한 항목은 자체 CLI로 제거하세요. `same_entry_scopes`는 현재 프로젝트에 함께 적용되는 동일 서버 범위를 표시합니다. CHIRON 플러그인, 확장은 별도 이름 `chiron`으로 도구를 제공합니다. 이미 플러그인이 연결된 경우 단독 등록을 추가하면 같은 도구가 두 이름으로 나타날 수 있습니다.

## 등록 해제와 복구

```sh
python -I -m chiron.client_config unregister codex
python -I -m chiron.client_config restore codex
```

`unregister`는 해당 설치가 만든 항목 하나를 제거합니다. `restore`는 같은 설정 파일, 범위에서 마지막으로 변경된 `register` 또는 `unregister`를 한 번 되돌립니다. 동일한 요청을 재시도해도 중복 항목이 생기지 않습니다. 프로젝트, 홈, 백업 위치를 명시한 설치는 복구에도 동일한 인수를 사용합니다.

| 상황 | 결과 및 처리 |
| --- | --- |
| 동일한 값의 외부 등록 발견 | `present_unmanaged`. 기존 등록의 소유권을 보존합니다. |
| 현재 범위나 다른 적용 범위에 다른 `chiron-mcp`가 있음 | `CONFIG_CONFLICT` 또는 `SCOPE_CONFLICT`. `plan`으로 해당 범위를 확인하고 소유 클라이언트에서 충돌을 정리합니다. |
| 원본의 소유권, 접근 제어 메타데이터 복사 실패 | `ACCESS_METADATA`. 기존 파일을 보존하며 해당 클라이언트 자체 등록 경로를 사용할 수 있습니다. |
| 등록 뒤 사용자가 CHIRON 명령, 인수를 수정함 | `CONFIG_CONFLICT`. 변경된 항목을 보존합니다. 운영자가 내용을 확인한 뒤 기존 값으로 되돌리거나 수동 관리합니다. |
| 다른 클라이언트나 편집기가 설정을 동시에 저장함 | `CONFIG_CHANGED` 또는 `RECOVERY_CONFLICT`. 편집을 마치고 설정을 확인한 뒤 재시도합니다. CHIRON 작업끼리는 로컬 잠금을 공유합니다. |
| 중복 JSON 키, 잘못된 UTF-8, 지원하지 않는 구문이나 인라인 TOML 테이블 | `INVALID_CONFIG`. 해당 클라이언트의 공식 명령으로 설정을 관리할 수 있습니다. |
| 설정 파일 또는 바로 위 디렉터리가 심볼릭 링크 | `UNSAFE_CONFIG`. 실제 대상 파일을 확인하고 클라이언트의 등록 방법을 사용합니다. |

백업 위치는 기본 `~/.chiron/client-state`이며 `--state-dir`로 지정할 수 있습니다. 작업 전후 해시와 CHIRON의 공개 등록 항목만 기록합니다. 다른 서버의 구성이나 기존 비밀정보는 백업에 복사하지 않습니다. 사용자가 바꾼 다른 항목, JSON 공백, 줄바꿈, TOML 주석과 기존 파일 권한을 보존합니다. 도중에 중단된 작업은 다음 변경 요청에서 전후 해시를 확인해 복구합니다. CHIRON이 새로 만든 설정 파일은 미변경 시 마지막 제거에서 정리합니다. JSON은 UTF-8 표준 JSON을 지원합니다. macOS는 기본 소유권, 모드와 ACL, 확장 속성을 복사하고 Linux는 POSIX ACL을 포함한 확장 속성을 복사합니다. Windows는 임시 파일의 접근 권한을 먼저 적용한 뒤 원본 DACL을 보존하는 `ReplaceFileW`로 교체합니다. macOS에서는 명시적 ACL의 등록, 제거 보존을 실제 검증했습니다. Linux와 Windows 전용 검증은 해당 OS에서 실행하는 테스트에 포함됩니다. [Apple copyfile](https://developer.apple.com/library/archive/documentation/System/Conceptual/ManPages_iPhoneOS/man3/copyfile.3.html), [Microsoft ReplaceFileW](https://learn.microsoft.com/en-us/windows/win32/api/winbase/nf-winbase-replacefilew)

`--project-dir`은 읽거나 수정할 프로젝트 루트입니다. `--home`은 격리된 사용자 홈을 명시하며 실제 프로필의 홈 재지정 환경변수를 사용하지 않습니다. `CLAUDE_CONFIG_DIR`로 클라이언트 전용 경로를 바꾼 환경에서 사용자, 로컬 범위를 조작할 때에는 Claude 자체 명령을 사용할 수 있습니다. 관리형 정책과 다른 프로젝트에서 가져온 설정의 효과는 해당 클라이언트에서 확인합니다. `unverified_scopes`는 읽을 수 없었던 인접 범위를 표시합니다.

## 실제 클라이언트 검증

공개 구성 기본값과 별도로, 임시 합성 계정과 권한 `0600`의 전용 토큰 파일을 만들어 개인 모드도 검증했습니다. Codex의 별도 네이티브 등록에 `--personal --collection`과 `CHIRON_TOKEN_FILE`의 파일 경로를 명시했습니다. 이 선택은 테스트 프로필에만 적용합니다. 토큰 값은 설정, 인수, 결과 파일에 포함되지 않습니다. 독립된 Codex app-server를 다시 실행해 프로필, 경험, 근거 초안이 유지되는지 확인합니다. 실제 사용자 자료, 모델 호출 또는 제출이 필요한 단계는 이 시험에 포함되지 않습니다.

```sh
python -m unittest tests.test_client_config -v
python benchmarks/compatibility/probe_codex.py --server-python "/absolute/path/to/installed/python" --output codex-evidence.json
```

`--server-python`을 생략하면 시험을 실행하는 Python에 설치된 MCP SDK와 현재 체크아웃을 임시 환경에서 사용합니다. Codex CLI 0.171.0과 MCP SDK 1.30.0에서 공개 7개 및 개인 추가 6개 도구를 실제로 호출했습니다. 공개 샘플 218개 ID, URL의 해시를 대조하고, 차단된 출처의 검색 결과가 0건이어도 `BLOCKED`가 유지되는지 확인합니다. Claude Code와 Gemini CLI는 설정 등록, 재시도, 제거, 복구를 임시 파일에서 시험했습니다. 이 macOS 환경의 `PATH`에서는 두 CLI 실행 파일을 찾지 못해 네이티브 호출을 검증하지 못했습니다. [관측 결과](../../benchmarks/compatibility/client-registration.json), [재현 스크립트](../../benchmarks/compatibility/probe_codex.py), [OpenAI app-server 프로토콜](https://developers.openai.com/codex/app-server/)

### 설치부터 제거까지 같은 계정으로 재현

`release_scenario.py`는 비어 있는 임시 홈과 설치 경로에서 시작합니다. 동일 wheel 재설치, 다른 빌드의 wheel 또는 ZIP으로 업데이트, 공개 공고 218건과 합성 프로필 보존, 기존 Codex 설정 복구까지 한 흐름으로 검사합니다. 실행 중 준비한 개인 계정은 임시 데이터 폴더에만 저장합니다. 측정에 사용한 두 빌드는 버전 문자열이 같은 `0.2.1rc1`이고 wheel 해시가 다릅니다. 소스, 잠금 파일 해시와 단계별 소요 시간은 결과에 있습니다. [설치 수명주기 결과](../../benchmarks/compatibility/installed-lifecycle.json), [응답 시간](../../benchmarks/compatibility/latency.json)

대상 장비의 Python ABI와 호환되는 완전한 오프라인 wheelhouse를 준비합니다. `--initial-source`와 `--updated-source`에 비교할 두 빌드를 지정하고 `--initial-sha256`, `--updated-sha256`, `--lock-sha256`에 각각 받은 검증값을 입력합니다. ZIP을 검증할 때 `--updated-sha256`은 ZIP 자체의 값입니다. 지원 대상 장비에서 `--bundled-update-kit`을 더하면 업데이트에 사용한 의존성이 ZIP 내부에서 확인, 추출된 동일한 잠금 해시의 번들인지 검사합니다. `--installer`로 압축을 푼 릴리스에 있는 `scripts/install.py`를 선택할 수 있습니다. `--output-dir`에는 새 측정 결과 3개를 기록할 폴더를 지정합니다. [전체 실행 옵션](../../benchmarks/compatibility/release_scenario.py)

```sh
python3.14 benchmarks/compatibility/release_scenario.py --help
```

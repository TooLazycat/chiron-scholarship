# 같은 로컬 기록으로 작업 이어가기

## 개발판의 자격 기록 권한

직무교육과 장학 수령 이력은 소유자의 개인 데이터 폴더에 저장한다. 새 기능을 시험할 때는 기존 개인 DB를 백업하고 개발 소스의 마이그레이션을 실행한다. 일반 읽기 또는 쓰기 권한을 이미 준 클라이언트에도 자격 자료를 맡길지는 따로 선택한다. [기존 데이터 이전과 권한 선택](QUALIFICATION-READINESS.md#처음-사용할-때)

## 기업별 지원 자료

추가 자격 자료는 로컬 소유자가 필요한 항목을 선택해 저장한다. 국적과 장애 등록 여부는 각 항목의 사용에 따로 동의해야 자격 판정에 반영된다. 등록 학기와 이수 학기, 자격증의 취득·만료일과 근로 가능 기간을 별개로 기록한다. 날짜나 등급 기준을 모르면 해당 조건은 미확인으로 남는다. 일반 프로필 응답은 등록한 필드와 동의 범위를 요약하고 일반 내보내기에서 민감값을 제외한다. 전체 개인 데이터베이스 백업에는 저장된 값이 들어간다. [항목과 검증 규칙](../src/chiron/eligibility_context.py), [클라이언트·내보내기 경계 시험](../tests/test_extended_eligibility_040.py)

v0.4.0은 공통 포트폴리오의 자료, 원문 위치와 확인 상태를 개인 데이터에 연결한다. 기업별 출력은 원본과 분리한다. 지원 자료를 백업할 때는 SQLite뿐 아니라 생성한 제출 파일까지 보관한다. 실제 이력서, 경력 증빙과 지원 상태를 공개 저장소나 공모전 서버에 올리지 않는다. [등록, 검토와 재개](APPLICATION-COPILOT.md)

같은 OS 사용자로 실행한 클라이언트는 한 CHIRON 런타임과 한 데이터 폴더에 연결합니다. 공개 설치를 마친 뒤 개인 기억을 읽거나 갱신할 클라이언트만 따로 등록하세요. 서비스 가입 절차는 없으며 로컬 소유자 키로 권한을 설정합니다.

| OS | 기본 데이터 폴더 |
| --- | --- |
| macOS | `~/Library/Application Support/CHIRON` |
| Windows | `%LOCALAPPDATA%\CHIRON` |
| Linux | `$XDG_DATA_HOME/chiron` 또는 `~/.local/share/chiron` |

설치할 때 `--data-dir`로 다른 위치를 골랐다면 이후에도 같은 절대 경로를 사용합니다. 런타임 폴더와 데이터를 분리하고, 클라이언트 설정에서 `--data-dir`가 같고 토큰 파일만 다른지 확인하세요.

## 클라이언트에 권한 주기

wheel을 가상환경에 설치했다면 그 환경의 `chiron-core`로 실행합니다. 설치 관리자로 설치했다면 설치 결과 JSON의 `python`을 사용해 각 줄의 `chiron-core`를 `"/설치 경로/venv/bin/python" -I -m chiron`으로 바꿉니다. 이 런처는 업데이트 뒤에도 같은 경로를 사용합니다. 아래는 macOS 기본 경로 예시이며, Linux에서는 첫 줄을 `data="${XDG_DATA_HOME:-$HOME/.local/share}/chiron"`으로 바꿉니다.

```sh
data="$HOME/Library/Application Support/CHIRON"
chiron-core --data-dir "$data" local-init
export CHIRON_TOKEN_FILE="$data/local-owner.token"
chiron-core --data-dir "$data" local-client-grant codex read_write --token-file "$data/codex.token"
chiron-core --data-dir "$data" local-client-grant claude-desktop read_write --token-file "$data/claude-desktop.token"
chiron-core --data-dir "$data" local-client-grant antigravity read_only --token-file "$data/antigravity.token"
chiron-core --data-dir "$data" local-client-config codex --token-file "$data/codex.token"
```

Windows PowerShell에서 설치 관리자의 런처를 쓰려면 `& "$ChironPython" -I -m chiron`으로 시작합니다. `$ChironPython`에는 설치 결과 JSON의 `python` 경로를 지정합니다.

```powershell
$data = Join-Path $env:LOCALAPPDATA 'CHIRON'
chiron-core --data-dir "$data" local-init
$env:CHIRON_TOKEN_FILE = Join-Path $data 'local-owner.token'
$clientToken = Join-Path $data 'codex.token'
chiron-core --data-dir "$data" local-client-grant codex read_write --token-file "$clientToken"
chiron-core --data-dir "$data" local-client-config codex --token-file "$clientToken"
```

`local-client-config`에서 Codex의 `toml` 또는 다른 앱의 `config`를 받아 설정에 CHIRON 항목만 추가합니다. 지원하는 이름은 `codex`, `claude`, `claude-desktop`, `gemini`, `antigravity`입니다. 설정에는 토큰 파일의 경로만 필요합니다. 이미 rc2에서 만든 개인 계정은 그때 발급한 소유자 키를 사용합니다. 저장 폴더가 이전 스키마라면 먼저 아래의 이관 절차를 사용하세요. [앱별 등록 경로](NATIVE-AI-CONNECTION.md)

| 모드 | 권한 |
| --- | --- |
| 기본, 공개 stdio | 공고, 원문, 조회 범위, 출처 상태 |
| `read_only` | 연결한 소유자의 승인된 개인 도구 조회 |
| `read_write` | 위 조회와 문서 확인, 프로필, 작업 현황, 지원 기록의 갱신 |
| 소유자 | 로컬 CLI의 권한 발급과 해지, 내보내기, 확인한 파일의 반영 |

권한을 걷을 때 `chiron-core --data-dir "$data" local-client-revoke antigravity`를 실행합니다. 새 키를 두려면 새 파일명을 골라 같은 클라이언트 이름으로 다시 발급합니다. 해지나 교체는 실행 중인 MCP 세션의 이후 호출에도 적용됩니다. 실제 지원, 초안 전송, 외부 일정 등록은 연결된 클라이언트에서 따로 확인합니다.

## 기록과 버전

| 데이터 | 기준 원본 | 사용자가 열어볼 파일 |
| --- | --- | --- |
| 공개 공고, 중복 확인과 수집 이력 | `public.sqlite3` | 공고 내보내기 또는 분리한 SQLite 백업 |
| 개인 프로필, 근거가 있는 경험, 지원 상태와 전형 일정 | `private.sqlite3` | `memory/PROFILE.json`, `memory/CAREER.md`, `memory/EXPERIENCES.md`, `applications/TRACKER.json` |
| 확인한 이력서와 자기소개서에서 남긴 인용 | `private.sqlite3` | `applications/RESUME.md`, `applications/PERSONAL_STATEMENT.md` |
| 진행 작업과 인수인계 | `private.sqlite3` | `state/STATE.json`, `state/HANDOFF.md`, `state/events.jsonl` |

Daily Briefing과 Dot 사이에서 쓰는 인수인계 방식처럼, 다음 대화는 `get_work_state`에서 현재 작업과 버전을 읽고 필요한 때 `include_handoff: true`로 이어갈 내용을 가져옵니다. 새 상태는 `save_work_state`로 기록합니다. `task`, `status`, `handoff`, `related_ids`를 받고 새 작업의 `expected_version`은 0입니다. 다른 클라이언트가 먼저 저장했으면 `VERSION_CONFLICT`가 돌아옵니다. 새 상태를 읽고 사용자에게 확인한 뒤 합칩니다. 프로필, 기존 경험, 지원 상태와 일정도 범위가 지정된 클라이언트에서 버전을 대조합니다.

`local-export`는 같은 데이터 폴더의 `local-exports/`에 매번 별도의 묶음을 만듭니다. 마지막에 기록하는 `manifest.json`에서 파일 크기와 SHA-256을 대조할 수 있습니다. 프로필 사본에는 성적과 학자금 지원구간이 포함되지 않습니다. 독립된 두 원본이 생기는 것을 막기 위해 기본 쓰기는 SQLite 트랜잭션에서 처리합니다. 사용자가 직접 검토한 사본은 소유자가 버전을 지정해 반영할 수 있습니다.

```sh
chiron-core --data-dir "$data" local-export
chiron-core local-verify "내보낸 폴더"
chiron-core --data-dir "$data" local-apply-profile "내보낸 폴더/memory/PROFILE.json" --confirm
chiron-core --data-dir "$data" local-apply-state "내보낸 폴더" --confirm
```

JSON과 Markdown의 작업 상태를 함께 반영할 때 `STATE.json`의 `state.version`을 처음 내보낸 값으로 둡니다. 편집한 파일은 기존 지문과 다르다고 표시됩니다. 충돌이 생기면 새 묶음을 만든 뒤 두 파일을 비교합니다. 적용 도구는 프로필과 작업 상태의 입력을 검증합니다. 나머지 파일은 사용자 열람과 이전 자료로 씁니다. [휴대용 메모리 JSON Schema](modules/local-memory.schema.json)

## 백업, 복원과 이전

이전 rc2 기록의 소유자가 업그레이드를 선택하면 이전 버전의 개인 클라이언트를 종료한 뒤 `chiron-core --data-dir "$data" local-migrate "새 백업 폴더"`를 실행합니다. 설치 관리자는 복사본으로 마이그레이션을 예행하고 공개 데이터를 준비합니다. 기존 개인 DB의 스키마를 바꾸는 명령은 `local-migrate`입니다.

```sh
chiron-core --data-dir "$data" ops-backup "새 백업 폴더" --include-personal
chiron-core local-verify-backup "받은 백업 폴더"
chiron-core local-restore-backup "받은 백업 폴더" "새 데이터 폴더"
```

전달하는 대상이 다른 기기라면 공개와 개인 파일의 포함 범위를 확인합니다. SQLite 백업은 DB마다 일관된 복사본을 만들고 파일 지문, 스키마, 무결성을 검사합니다. 기존 목적지는 덮어쓰지 않습니다. 복원한 개인 DB를 열려면 기존 소유자 키가 필요하므로 별도의 안전한 경로로 옮기고 기기별 클라이언트 키를 다시 발급하세요. 소유자와 클라이언트의 토큰 파일은 SQLite 백업에 들어가지 않습니다.

Google Drive, OneDrive, iCloud는 사용자가 선택한 내보내기 또는 완료된 백업을 옮길 때 사용할 수 있습니다. 클라이언트 연결은 동기화 폴더 밖의 로컬 데이터에 두세요. SQLite 파일과 저널을 사용하는 중에는 폴더 전체를 동기화하지 않습니다. OS 계정의 파일 접근 권한과 AI 공급자의 데이터 처리 정책은 각각 적용됩니다. [SQLite 백업](https://sqlite.org/backup.html), [보안 경계](../SECURITY.md)

## 지원 준비 권한

개인 stdio 연결을 설정한 소유자는 등록된 클라이언트마다 지원 준비 기능을 선택할 수 있다. 아래 명령은 같은 데이터 폴더를 쓰는 소유자 CLI에서 실행한다. `codex`에는 실제 등록한 클라이언트 이름을 넣는다.

```sh
chiron-core --data-dir "$data" local-copilot-access codex prepare
```

`prepare`는 포트폴리오를 기기 안에서 비교하고 로컬 검토 화면과 파일 위치를 제공한다. `writing`은 여기에 현재 모델에 공유하기로 한 구절의 조회와 윤문 제안 검토를 더한다. 문서 유형과 문항을 지정할 수 있다. 소유자는 `local-copilot-access codex off`로 언제든 철회할 수 있다. 기존 클라이언트의 키를 교체하거나 폐기해도 지원 준비 권한이 사라진다. 기존 읽기 및 쓰기 권한만으로는 이 도구들이 표시되지 않는다. 개인 DB의 스키마 7로 이전하면 기존 권한과 자료가 유지되고 새 권한은 비어 있다. [지원 준비](APPLICATION-COPILOT.md), [권한 회귀 시험](../tests/test_copilot_client_scope.py)

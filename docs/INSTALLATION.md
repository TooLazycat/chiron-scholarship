# CHIRON 설치

v0.2.2rc2는 로컬 stdio를 기본으로 설치합니다. MCP 환경에서 `chiron-remote-mcp`와 `chiron-remote-grant`도 사용할 수 있습니다. M1에서는 새 설치와 공개 DB의 HTTP 조회를 확인했습니다. [로컬 HTTP 사용법](REMOTE-MCP.md), [장비별 실측](TESTING-MATRIX.md)

Python 3.12 이상과 사용자 쓰기 권한이 있는 로컬 디스크가 필요합니다. 일반 설치는 CHIRON 전용 가상환경에 MCP SDK와 PDF 파서를 설치하고, 공개 공고 스냅샷으로 시작합니다. AI 클라이언트에 등록하려면 해당 클라이언트를 명령에 지정합니다. 등록된 MCP 서버 이름은 `chiron-mcp`입니다.

## 빠른 시작

공식 배포 ZIP의 SHA-256을 배포자가 별도로 제공한 값과 비교한 뒤 압축을 풉니다. 프로젝트 디렉터리에서 아래 명령을 실행합니다. Windows에서 PowerShell 프로필이 로컬 스크립트 실행을 제한하는 경우 Python 경로를 사용할 수 있습니다.

| 환경 | 설치 | 확인 |
| --- | --- | --- |
| macOS, Linux | `sh ./install.sh install` | `sh ./install.sh doctor` |
| Windows PowerShell | `.\install.ps1 install` | `.\install.ps1 doctor` |
| Windows Python Launcher | `py -3 scripts/install.py install` | `py -3 scripts/install.py doctor` |
| 특정 Python | `python3.14 scripts/install.py install` | `python3.14 scripts/install.py doctor` |

`install.sh`와 `install.ps1`에서 사용할 Python은 `CHIRON_INSTALL_PYTHON`에 인터프리터의 절대 경로를 지정해 고를 수 있습니다. 같은 설치의 유지보수는 최초 설치에 사용한 Python 주, 부 버전과 아키텍처로 실행합니다.

결과의 `python`은 버전을 바꿔도 유지되는 실행 경로입니다. `doctor`가 `ok: true`를 반환하면 선택한 데이터 디렉터리의 DB를 열고 MCP 클라이언트가 실제 stdio 서버에 연결한 것입니다. `diagnostic.probe.called_tools`에 호출한 공개 도구 목록이 있습니다. 코어 프로필의 진단은 공개 DB와 런타임 무결성을 검사합니다.

## 저장 위치와 자료 보존

| 운영체제 | 사용자 자료 | 관리되는 실행 환경 |
| --- | --- | --- |
| macOS | `~/Library/Application Support/CHIRON` | `~/Library/Application Support/CHIRON-runtime` |
| Windows | `%LOCALAPPDATA%\CHIRON` | `%LOCALAPPDATA%\CHIRON-runtime` |
| Linux | `$XDG_DATA_HOME/chiron` | `$XDG_DATA_HOME/chiron-runtime` |

Linux에서 절대 경로인 `XDG_DATA_HOME`이 비어 있으면 `~/.local/share`를 사용합니다. `--prefix`로 실행 환경을, `--data-dir`로 공개, 개인 DB의 상위 디렉터리를 지정할 수 있습니다. 새 설치에서 데이터 경로의 우선순위는 `--data-dir`, `CHIRON_DATA_DIR`, OS 기본 경로입니다. 기존 설치는 저장된 경로를 재사용합니다. 두 디렉터리는 서로 독립된 경로여야 합니다. 다른 파일이 있는 미관리 실행 폴더는 설치 대상으로 사용하지 않습니다.

첫 실행 시 기본 공개 공고를 가져오는 원본은 배포본에 포함된 관측 스냅샷입니다. 기존 공개 DB는 식별자와 스키마를 확인합니다. 버전 전환 시 공개 DB를 SQLite의 온라인 백업 방식으로 `<prefix>/backups`에 보관하고 복사본에서 마이그레이션을 시험합니다. 기존 개인 DB에 스키마 변경이 필요하면 권한이 제한된 임시 디렉터리에서 그 변경도 점검합니다. 실제 마이그레이션은 각 DB에서 트랜잭션으로 수행합니다. 외부 서비스로 자료를 전송하지 않습니다.

## 설치 소스와 프로필

| 입력 | 검증 |
| --- | --- |
| `--source /path/to/project-chiron` | 소스, 패키지 데이터, 의존성 메타데이터와 실행 명령이 맞는 기존 wheel을 사용하거나 격리한 입력 복사본에서 빌드 |
| `--source /path/to/release.zip --sha256 HEX` | 전체 ZIP의 외부 해시, manifest의 파일 목록과 각 파일 해시, CHIRON wheel의 RECORD |
| `--source /path/to/unpacked --sha256 HEX` | `RELEASE-MANIFEST.json`의 외부 해시, 등록된 구성원과 wheel |
| `--source /path/to/project_chiron-VERSION-py3-none-any.whl --sha256 HEX` | 설치할 wheel 자체의 외부 해시, 패키지 이름, 버전, RECORD |

`--source` 생략 시 설치기가 들어 있는 배포 디렉터리나 checkout을 사용합니다. 해시는 배포자가 별도 전달한 신뢰 가능한 값을 사용할 수 있을 때 지정합니다. 입력에 함께 들어 있는 manifest의 자체 일관성 확인과 배포자 인증은 별개입니다.

| 프로필 | 설치되는 기능 |
| --- | --- |
| `--profile mcp` | 기본. 코어, 고정된 MCP SDK와 PDF 파서, 공개 stdio 연결 확인 |
| `--profile core` | 외부 런타임 패키지 없이 기본 CLI, SQLite, 샘플 공고 검색 |
| `--profile dev` | MCP 프로필과 Ruff 개발 도구 |

이미 wheel이 있는 core 설치는 오프라인에서 실행할 수 있습니다. `--venv /new/path`는 이전 버전에서 제공한 독립 core 설치 방식입니다. 새 가상환경 경로를 받으며, 실행 환경을 세대별로 유지하는 설치와는 별도로 운영합니다.

## 오프라인 설치

배포본에 사용할 환경의 wheelhouse가 들어 있으면 `--offline`으로 설치할 수 있습니다. rc2 배포 ZIP에는 Apple Silicon macOS의 CPython 3.14용 `wheelhouses/macos-arm64-cp314`가 들어 있습니다. 이전 후보에서 검증한 CPython 3.12와 3.15용 Mac wheelhouse는 각 배포본의 manifest에서 확인하세요. 장비 검증 키트는 ZIP 안의 `START-HERE.md`부터 실행합니다. [실장비 절차](DEVICE-VERIFICATION.md)

다른 플랫폼이나 별도 키트에는 대상 Python, OS, CPU용 wheelhouse와 별도로 확인한 lock 해시를 지정합니다.

```sh
python3.14 scripts/install.py install --offline \
  --source /path/to/release.zip --sha256 ZIP_SHA256 \
  --wheelhouse /path/to/target-wheelhouse --lock-sha256 LOCK_SHA256
```

식별자 `ZIP_SHA256`과 `LOCK_SHA256`은 64자리 실제 값으로 바꿉니다. `requirements.lock`은 모든 패키지의 정확한 버전과 wheel 해시를 포함해야 합니다. 설치기는 `pip --no-index --only-binary=:all: --require-hashes`로 검사합니다. 오프라인 설치 중 키트가 없거나 wheel과 해시가 일치하지 않으면 해당 원인을 반환합니다. checkout에서 직접 오프라인 빌드하는 경우에는 고정된 빌드 백엔드 wheel과 그 해시도 필요합니다. `scripts/prepare_wheelhouse.py --help`에서 대상 플랫폼용 키트 준비 명령을 확인할 수 있습니다.

## AI 클라이언트 등록

프로젝트 범위의 원하는 클라이언트만 선택합니다. `--client`는 반복할 수 있습니다.

```sh
sh ./install.sh install --client codex --client claude --client gemini \
  --scope project --project-dir "/path/to/my/project"
```

`--client all --dry-run`을 사용하면 현재 PATH에서 발견한 세 CLI와 들어갈 경로를 볼 수 있습니다. 같은 명령에서 `--dry-run`을 빼면 발견한 클라이언트만 등록하고 `client_detection`에 결과를 남깁니다. GUI만 설치한 경우에는 `--client`로 클라이언트를 직접 지정할 수 있습니다. 전역 사용자 설정을 선택하려면 `--scope user`를 명시합니다. Claude Code는 `--scope local`도 지원합니다. 임시 프로필의 설정은 `--client-home /absolute/test/home`으로 분리합니다.

등록 결과의 실행 파일은 설치 결과의 `python`입니다. 인수는 `-I -m chiron --data-dir <절대 경로> mcp --collection`입니다. 클라이언트를 다시 시작한 뒤 `chiron-mcp` 도구 목록에서 공개 공고를 조회합니다. 클라이언트가 표시하는 작업 폴더 신뢰, 서버 사용 확인 등은 해당 클라이언트에서 결정합니다. 개인 메모리 접근에는 별도 승인과 인증이 필요합니다.

## 유지보수

| 명령 | 결과 |
| --- | --- |
| `status` | 현재 버전, 프로필, 데이터 경로, 활성 세대, 진행 중 작업 |
| `doctor` | 실행 파일 무결성, 공개 DB, MCP 프로필의 실제 연결과 재연결 검사 |
| `update --source PATH` | 후보를 격리 검증하고 기존 실행 경로를 유지하며 전환 |
| `repair` | 등록된 wheel 해시로 실행 환경을 다시 만들고 검증 |
| `rollback` | 이전 검증된 실행 환경이 현재 DB를 읽을 수 있는지 확인한 뒤 전환 |
| `uninstall --yes` | 설치 기록과 일치하는 실행 파일 및 설치기가 등록한 MCP 설정 제거 |

다른 위치를 선택했다면 매번 같은 `--prefix`를 전달합니다. 동일 wheel과 프로필로 다시 설치하면 기존 세대를 재사용합니다. `CHIRON_FREEZE=1`에서 `status`와 `doctor`는 실행할 수 있습니다. 변경 작업은 동결을 해제한 뒤 실행합니다.

제거 시 사용자 데이터, 공개 DB 백업, 수정했거나 따로 추가한 파일을 보존합니다. 실행 런처 자체를 다시 만들어야 할 때 기존 디렉터리 전체는 결과의 `launcher_backup` 경로에 남습니다. 중단된 전환은 다음 변경 명령이 재개하거나 검증된 이전 실행 환경으로 되돌립니다. 스키마가 이미 진행돼 이전 실행 환경으로 안전하게 돌아갈 수 없으면 `recovery_pending`을 표시합니다. 이 경우 원인을 해결한 뒤 `repair`를 다시 실행합니다. SQLite의 최신 사용자 변경을 덮어쓰는 방식으로 복구하지 않습니다.

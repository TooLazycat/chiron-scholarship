# 운영체제별 호환성 CI

rc1의 1회 검증은 [실행 46162002022](../../verification/run-46162002022.md)에 보관했습니다. rc2는 [보유 장비 시험](../DEVICE-VERIFICATION.md)을 먼저 진행합니다. 추가 수집 CI를 승인받으면 `rc2-collection.yml`의 지정 브랜치에서 요청 파일을 넣어 기존 10곳과 신규 5곳을 확인합니다. [실행 조건](../../.github/workflows/README.md)

워크플로 파일이 기본 브랜치에 반영된 뒤 저장소 쓰기 권한이 있는 사람이 GitHub Actions의 **CHIRON native compatibility**에서 `Run workflow`를 선택하면 세 운영체제에서 Python 3.12, 3.13, 3.14, 3.15를 각각 시험합니다. 커밋과 PR은 실행을 시작하지 않습니다. 수동 실행자는 선택한 리비전과 GitHub Actions 사용량을 확인합니다. 이 문서는 실행 방법이며, 원격 통과 기록은 각 작업의 결과 파일에서 확인합니다. [GitHub 수동 워크플로 실행](https://docs.github.com/en/actions/how-tos/manage-workflow-runs/manually-run-a-workflow)

| GitHub 러너 | CPU | 해석할 수 있는 결과 |
| --- | --- | --- |
| `macos-15` | arm64 | macOS 15에서 해당 Python 버전의 코어, PDFKit, MCP 실행 |
| `ubuntu-24.04` | x64 | 네이티브 Ubuntu 24.04에서 코어, pypdf, MCP 실행 |
| `windows-2025` | x64 | Windows Server 2025에서 Windows 경로, 실행 파일, SQLite, pypdf, MCP 실행. Windows 11 데스크톱 실기 결과는 별도 측정 |

하네스가 실제 운영체제, 아키텍처와 Python 버전을 기록하고 매트릭스와 대조합니다. WSL에서는 로컬 실험을 할 수 있으며 결과에 `wsl`이 표시됩니다. 네이티브 Ubuntu 러너를 지정한 검증에서는 WSL을 거부합니다. [GitHub 호스티드 러너 사양](https://docs.github.com/en/actions/reference/runners/github-hosted-runners)

## 합격 조건

| 단계 | 통과해야 하는 항목 |
| --- | --- |
| Level 1 Core Compatibility | pip를 설치하지 않은 별도 venv에서 MCP SDK, pypdf, Ruff가 없음을 확인한 뒤 설치기 시험을 포함한 전체 unittest를 실행합니다. 설치기 시험은 독립된 임시 venv를 생성할 수 있습니다. 타깃별 dev wheelhouse의 패키지를 SHA-256과 대조한 뒤 새 venv에서 전체 테스트, 한국어 PDF, Ruff 검사와 포맷 검사를 실행합니다. |
| 배포와 데이터 보존 | Git 아카이브의 소스로 wheel 두 개를 만들고 release ZIP과 파일 해시를 검사합니다. Git에서 생성한 클라이언트 패키지 5개의 CRC와 SHA-256을 release ZIP 안의 사본과 대조합니다. 임시 폴더에 설치한 후 재설치, 다른 wheel로 업데이트, 복구, 백업의 별도 디렉터리 복원, 이전 설치 세대로 롤백, 제거, 다시 설치를 실행합니다. |
| Level 2 MCP Protocol Compatibility | 실제 설치된 Python으로 stdio의 초기화, 도구 열거, 공개 도구 7개 호출, 재접속 후 같은 공고 조회를 확인합니다. 한글 데이터 경로와 공개 공고 218개의 ID 및 원문 URL을 검사합니다. 설치 후 추가한 합성 정보원과 SQLite 파일 해시가 유지되고, 공개 도구가 개인 DB를 만들지 않아야 합니다. |
| Level 3 Client End-to-End Compatibility | 로그인한 개별 제품에서 설치 화면, 실제 대화, 도구 선택과 결과 표시까지 검증해야 합니다. 이 워크플로는 로그인과 모델 호출을 수행하지 않으며 Level 3 결과를 생성하지 않습니다. |

업데이트 시험은 동일한 Git 리비전을 서로 다른 타임스탬프로 패키징한 두 wheel을 사용합니다. 코드와 버전이 같은 상태에서 변경된 배포 파일이 실제 설치 세대를 교체하는지 측정합니다. 상이한 제품 버전 사이의 마이그레이션은 해당 버전 조합으로 별도 검증합니다.

코어 시험에서는 설치하지 않은 MCP SDK와 pypdf 검사 또는 없는 Node.js 런처 검사의 생략을 기록합니다. 개발 의존성을 설치한 시험에서는 SDK, pypdf와 Node.js 검사가 모두 실행되어야 합니다. PDFKit, macOS 메모리 감시, macOS 파일 ACL, Linux 확장 속성, Windows DACL 검사는 해당 운영체제에서 실행합니다. Windows 심볼릭 링크 검사는 해당 기능을 사용할 수 없는 경우에만 생략할 수 있습니다. 예기치 않은 생략, 예상 실패로 표시한 테스트, 실패와 오류는 해당 조합의 실패로 집계합니다.

## 로컬 재현

저장소 루트에서 원하는 버전의 Python으로 실행합니다. 명령 끝에는 아직 존재하지 않는 결과 디렉터리를 지정합니다. `native` 실행은 Git, Node.js, Python venv 및 인터넷을 통한 공개 PyPI 접근이 필요합니다. wheelhouse 생성 후 의존성 설치와 관리형 런타임의 설치 시험은 오프라인으로 수행합니다.

```sh
python scripts/ci_compatibility.py core --output ../chiron-core-result
python scripts/ci_compatibility.py native --output ../chiron-native-result
```

`core`는 외부 패키지 다운로드 없이 현재 작업 트리의 전체 테스트를 실행합니다. `native`는 작업 트리에서 테스트를 수행하고 `git archive HEAD`의 소스로 배포본을 만듭니다. `summary.json`에는 검사한 커밋과 작업 트리 변경 여부가 들어갑니다. 원격 매트릭스는 깨끗한 체크아웃으로 시작합니다. 워크플로는 세 액션의 SHA를 고정하고 읽기 전용 저장소 권한으로 실행합니다. checkout은 인증 정보를 Git 설정에 남기지 않습니다. [checkout](https://github.com/actions/checkout/commit/de0fac2e4500dabe0009e67214ff5f5447ce83dd), [setup-python](https://github.com/actions/setup-python/commit/a309ff8b426b58ec0e2a45f0f869d46889d02405), [upload-artifact](https://github.com/actions/upload-artifact/commit/bbbca2ddaa5d8feaa63e36b76fdaad77386f024f)

## 결과 파일

각 매트릭스 작업은 러너 임시 디렉터리 아래 `chiron-native-results`를 사용합니다. GitHub의 artifact 이름에는 러너와 Python 버전이 들어가며 14일 동안 보관합니다. 실패한 작업도 작성된 결과를 보관합니다. 파일이 생성되기 전에 Python 설치 또는 checkout이 실패하면 해당 액션 로그에서 원인을 확인합니다.

| 결과 파일 | 기록 내용 |
| --- | --- |
| `summary.json` | 운영체제와 Python, 커밋, 단계별 경과 시간과 실패 단계 |
| `core-suite.json`, `dev-suite.json` | 실행 횟수, 생략한 테스트와 사유, 예상 밖의 결과 |
| `requirements.lock`, `wheelhouse.json` | 해당 OS와 Python ABI에서 받은 wheel들의 SHA-256, 프로필, 잠금 파일 해시 |
| `packages.json` | Git 아카이브, 빌드 도구, wheel, release ZIP, 플러그인의 해시 |
| `installation.json` | 백업 복원, 세대 교체, 설치 및 제거에 걸친 공개 데이터 보존과 MCP 프로토콜 결과 |

## 선택형 실제 정보원 검사

`live_chain`을 선택하면 Ubuntu 24.04와 Python 3.14 조합에서 별도 작업을 한 번 실행합니다. 등록된 서울대학교 정보원과 검증된 규칙을 사용해 `scripts/verify_environment.py --strict-chain`으로 DNS, robots, TLS, 목록, 상세, 첨부, SQLite, 로컬 REST, MCP 조회를 검사합니다. 일반 매트릭스는 이 정보원을 호출하지 않습니다. 이 작업의 `live-chain.json`에는 시도 시각과 단계별 결과가 들어갑니다. 사이트의 접근 제한과 자료 부재를 포함해 필수 단계 하나라도 확인되지 않으면 해당 라이브 작업이 실패합니다.

```sh
python scripts/ci_compatibility.py live --output ../chiron-live-result
```

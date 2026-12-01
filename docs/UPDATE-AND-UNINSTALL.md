# 업데이트, 복구와 제거

설치에 사용한 `scripts/install.py`와 같은 `--prefix`를 사용하세요. Windows에서는 아래 `python`을 `py -3`으로 바꿀 수 있습니다. 새 릴리스는 팀에서 승인한 배포 경로나 기존 권한이 있는 Git 저장소에서 받습니다.

장비 검증에서는 rc2 키트의 격리된 설치 경로를 사용하세요. 기존 설치를 업데이트했다면 `doctor`를 실행하고 등록한 클라이언트에서 샘플 공고를 다시 검색합니다. [배포 ZIP과 검증 키트](INSTALLATION.md), [실측 범위](TESTING-MATRIX.md)

| 작업 | 명령 | 확인할 결과 |
| --- | --- | --- |
| 상태 | `python scripts/install.py status` | 현재 버전, 설치 프로필, 데이터 위치와 등록 대상 |
| 변경 미리 보기 | `python scripts/install.py update --source NEW_RELEASE.zip --dry-run` | 대상 버전과 변경 범위. 독립적으로 받은 ZIP 해시가 있으면 `--sha256 HASH` 추가 |
| 업데이트 | `python scripts/install.py update --source NEW_RELEASE.zip --yes` | 별도 환경에서 검증 후 활성 버전 전환. 이어서 `doctor` 및 실제 클라이언트에서 검색 |
| 복구 | `python scripts/install.py repair --yes` | 저장된 설치본과 의존성으로 실행 경로 및 설정 재검사. 외부에서 수정한 동명 설정은 충돌 사유를 확인 |
| 이전 실행 환경 | `python scripts/install.py rollback --yes` | 보관된 이전 세대와 데이터 스키마가 호환될 때 그 실행 환경 재선택 |
| 제거 | `python scripts/install.py uninstall --dry-run`, 그다음 `python scripts/install.py uninstall --yes` | CHIRON이 등록한 항목과 소유 파일을 정리. 기존 사용자 파일과 커리어 DB 유지 |

새 버전에서 처음 읽는 기존 DB는 스키마와 백업을 확인하세요. 스키마가 달라진 후 실행 파일만 되돌려도 DB까지 과거 시점으로 복원되지는 않습니다. 자동 업데이트는 꺼져 있습니다. 수동으로 클라이언트 자체에서 설치한 플러그인은 해당 클라이언트에서 제거합니다. 서로 다른 등록 방법의 이력은 각 소유자가 관리합니다.

v0.3.0으로 업데이트할 때 이전 개인 DB는 설치 단계에서 사본으로만 스키마 변환을 시험합니다. 개인 모드를 계속 쓰려면 클라이언트를 종료하고 `local-migrate`로 검증 백업을 만든 다음 변환합니다. 앱 설정을 다시 만들 때도 같은 데이터 폴더를 사용합니다. [이관과 복원](LOCAL-MEMORY.md)

## 기존 v0.2.0rc1 데이터 사용

이전 기본 위치는 실행 폴더 아래의 `data/`였습니다. 계속 사용하려면 `--data-dir`에 기존 폴더의 절대 경로를 명시하세요. 설치본은 다른 폴더에서 기존 개인 DB를 검색하지 않습니다. 경로를 실제로 옮기려면 해당 클라이언트와 워커를 먼저 종료하고 별도의 빈 폴더에 SQLite 백업을 만든 뒤 `PRAGMA integrity_check`, 공개 공고의 ID와 수, 합성 계정의 내보내기 결과를 확인합니다. 팀원의 실데이터 이전과 원본 정리는 소유자가 개별 승인합니다.

## 개인 데이터 삭제

일반 제거는 데이터 디렉터리를 보존합니다. 계정 소유자가 본인의 공개되지 않은 데이터를 먼저 `chiron-core export`로 확인하고 보관할 수 있습니다. 본인 토큰이 설정된 세션에서 `chiron-core delete-account --confirm`을 실행하면 해당 계정의 개인 데이터가 삭제됩니다. 이미 사용한 외부 백업이나 별도로 복사한 파일은 그 소유자가 관리합니다.

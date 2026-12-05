# v0.4.1rc2 출시 후보

v0.4.1rc2는 PR #32의 병합 커밋 `2249c99`에 담긴 설치 및 복원 수정을 반영한다. Windows에서 로컬 플러그인은 축약된 폴더 이름을 실제 경로로 풀어 설치 기록과 대조한다. 한글이 들어간 클라이언트 설정 결과도 기본 코드페이지에서 읽을 수 있다. 사용자가 인수인계 파일을 편집해도 제목을 읽을 때 본문의 줄바꿈을 보존한다. 일반 설치와 업데이트는 공개판 v0.4.0을 사용한다.

## 후보 설치

1. 별도로 받은 `project-chiron-v0.4.1rc2.zip`의 SHA-256을 신뢰하는 경로에서 받은 값과 대조한다. macOS에서는 `shasum -a 256 project-chiron-v0.4.1rc2.zip`, Linux에서는 `sha256sum project-chiron-v0.4.1rc2.zip`, Windows PowerShell에서는 `Get-FileHash project-chiron-v0.4.1rc2.zip -Algorithm SHA256`을 사용한다.
2. ZIP을 새 폴더에 풀고 `project-chiron` 폴더에서 아래 명령을 실행한다. `ZIP_PATH`를 원래 ZIP의 절대 경로로, `ZIP_SHA256`을 앞에서 대조한 값으로 바꾼다. Windows에서는 `python` 대신 `py -3`를 쓸 수 있다. 미리보기에서 연결할 앱, 데이터 폴더와 설치 경로를 확인한다.

   ```sh
   python scripts/install.py install --source "ZIP_PATH" --sha256 ZIP_SHA256 --client auto --scope user --dry-run
   ```

3. 적용할 때에는 같은 명령의 `--dry-run`을 `--yes`로 바꾼다. 기존 설치를 갱신할 때에는 `install` 대신 `update`를 쓰고 기존 경로, 앱과 설정 범위를 지정한다. 설치 후 `python scripts/install.py doctor`를 실행한 다음 해당 앱에서 ‘장학’을 검색해 합성 예제의 상세와 근거를 확인한다.

### 오프라인 MCP 설치

ZIP에는 macOS arm64용 CPython 3.14 의존성이 들어 있다. 이 환경에서는 설치 명령에 `--profile mcp --offline`을 추가한다. Windows x64와 Ubuntu x64에서는 같은 운영체제, 아키텍처와 Python 버전에서 준비한 의존성 폴더가 필요하다. 인터넷에 연결된 준비 장비에서 같은 후보의 **소스 ZIP**을 풀고 `python scripts/prepare_wheelhouse.py --profile mcp --output native-wheels`를 실행한다. 생성한 폴더를 설치 장비로 옮기고 준비 장비에서 확인한 `requirements.lock`의 SHA-256을 별도로 보관한다. 설치나 업데이트 명령에는 `--profile mcp --offline --wheelhouse "의존성_폴더_절대경로" --lock-sha256 잠금파일_SHA256`을 추가한다.

## 개인 DB 이전과 복원

이전 버전의 개인 DB를 계속 쓰려면 연결한 앱을 종료한 뒤 후보 런타임에서 `chiron-core --data-dir DATA_DIR local-migrate BACKUP_DIR`를 실행한다. `DATA_DIR`은 기존 데이터 폴더로, `BACKUP_DIR`은 새 백업 경로로 바꾼다. 이어서 `chiron-core local-verify-backup BACKUP_DIR`로 백업을 검사한다. DB 밖의 첨부, 작성한 서류와 클라이언트 키는 따로 보관한다. 자격 기록 권한은 소유자가 필요한 클라이언트에 부여한다.

이전 실행 환경과 현재 데이터 스키마가 호환될 때에는 같은 설치 경로에서 `python scripts/install.py rollback --yes`를 실행할 수 있다. 이전 스키마가 필요하면 현재 자료를 따로 보관하고 `chiron-core local-restore-backup BACKUP_DIR RESTORE_DIR`로 빈 폴더에 백업 시점의 DB를 복원한다.

## 공고 판정의 검증 범위

rc1에서 별도로 평가한 두 집단의 결과를 유지한다. 새 공식 공고 9건에서는 전체 본문 6/9, 발췌 7/9에서 접수 상태가 사전 판독과 일치했다. 접수 중이거나 예정인 5건을 마감으로 오판한 사례는 0건이었다. 이전 제품 `6955a42`를 동결한 뒤 평가한 같은 게시 양식의 공고 2건에서는 전체 본문과 발췌 모두 2/2가 일치했다. 실제 지원자의 자격 판정 정확도는 별도 독립 평가가 필요하다.

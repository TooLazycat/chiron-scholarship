# 기존 공개 공고 MCP 연결

이 경로는 기존 MCP에서 조회하거나 고정 응답을 재생할 때 사용합니다. CHIRON이 공식 HTML을 직접 요청한 결과는 [수집 엔진 실측](../LIVE-COLLECTION.md)에 있습니다.

`sync-legacy`는 인하대학교 공개 공지(`inha`)와 Opportunity Radar(`radar`)의 레지스트리와 선택한 공개 정보원을 읽습니다. 레지스트리 조회는 정보원 정의만 등록합니다. 실제 공고 수, 수집 성공률, 검증된 대학 수는 별도의 공고 수집 결과에서 확인합니다.

| 운영자가 가진 실행 경로 | 선택 방법 |
| --- | --- |
| 검토한 stdio 서버 실행 파일 | `--command`에 인수 없는 절대경로를 지정합니다. Windows는 기본 실행 파일인 `.exe`를 사용합니다. |
| 기존 Python 패키지가 설치된 venv | `--python`에 해당 venv 인터프리터의 절대경로를 지정합니다. CHIRON에 포함된 브리지가 그 패키지의 공개 MCP를 stdio로 시작합니다. |
| 기존 소스 체크아웃과 venv | 기존 `--checkout`과 `--python` 인수를 함께 사용합니다. |

```sh
chiron-core sync-legacy inha --command "/opt/career tools/inha-stdio" --registry-only
chiron-core sync-legacy radar --python "/opt/career tools/radar-venv/bin/python" --registry-only
chiron-core sync-legacy inha --checkout "/path/to/inha-checkout" --python "/path/to/inha-venv/bin/python" --registry-only
```

예시 경로를 실제 설치 위치로 바꿉니다. Windows venv에서는 `Scripts\python.exe`를 사용합니다. 2026년 11월 28일 확인한 두 원본의 `inha-public-notice-reader`와 `opportunity-radar` 콘솔 기본 명령은 HTTP 서버를 시작합니다. 해당 설치본에는 `--python` 경로를 사용합니다. 별도의 stdio 실행 파일을 준비한 경우 `--command`로 지정할 수 있습니다.

기본 연결을 저장하려면 환경 변수 `CHIRON_INHA_MCP_COMMAND`, `CHIRON_RADAR_MCP_COMMAND`에 신뢰하는 stdio 프로그램의 전체 경로를 각각 설정합니다. 옵션으로 직접 지정한 경로가 우선합니다. 프로그램은 설치한 사용자 권한으로 실행되며, 프로그램명 검색, 셸 문자열, 임의 인수, 프로그램 자동 설치는 제공하지 않습니다. MCP 하위 프로세스에는 SDK의 운영체제 변수 허용 목록과 UTF-8 설정만 전달합니다. CHIRON 개인 토큰, 토큰 파일 위치, 데이터 디렉터리와 API 인증정보는 전달하지 않습니다.

```sh
chiron-core doctor --json
chiron-core doctor --json --probe-legacy
chiron-core sync-legacy radar --registry-only
chiron-core sync-legacy inha --source inha-academic --limit 10 --details 1
```

`doctor`의 `legacy_connections`에는 제공자별 상태가 들어갑니다. `disabled`는 명령이 설정되지 않은 상태, `configured_unverified`는 실행 파일 경로만 확인한 상태입니다. `--probe-legacy`를 지정하면 각 설정에 최대 15초를 사용해 MCP 초기화와 실제 `list_sources` 호출 및 레지스트리 형식을 점검합니다. 성공은 `registry_verified`와 정보원 수로, 실패는 `failed`와 오류 코드로 표시합니다. 실제 공고 스캔이나 데이터베이스 등록은 진단 중 수행하지 않습니다. 공개 CHIRON 도구 7개의 검사는 기존 `--probe`가 담당합니다.

이 버전에서는 실제 기존 두 프로젝트를 설치 Python 및 체크아웃 경로에서 각각 조회해 인하 17개, Opportunity Radar 151개 정보원 정의가 일치하는 것을 확인했습니다. 이 수치는 조회 시점의 레지스트리 크기입니다. 합성 stdio 서버를 이용한 회귀 검사는 `python -m unittest tests.test_legacy_command tests.test_legacy`로 재현할 수 있습니다.

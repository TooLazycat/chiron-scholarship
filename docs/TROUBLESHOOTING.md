# 설치와 연결 문제 진단

`python scripts/install.py status`에서 실제 설치 위치와 프로필을 확인하고 `python scripts/install.py doctor`를 실행합니다. wheel을 직접 설치했다면 같은 가상환경에서 `chiron-core doctor --json --probe`를 사용합니다. 팀에 공유할 때는 개인정보가 담긴 파일, 토큰, 공고 외 개인 기록을 첨부하지 마세요.

| 증상 | 확인과 조치 |
| --- | --- |
| Python이 없거나 3.12 미만 | 사용자 계정에 3.12 이상의 CPython을 설치하고 다시 실행합니다. Windows에서는 `py -0p`로 등록된 Python을 확인합니다. |
| 설치 전에 버전 또는 해시 불일치 | 설치를 중단하고 신뢰한 배포자에게 받은 파일과 SHA-256을 비교합니다. 다시 받은 배포본으로 검사합니다. |
| 오프라인에서 MCP 또는 네이티브 wheel 누락 | 같은 운영체제, CPU, Python ABI에서 준비한 wheelhouse와 해당 lock 해시를 지정합니다. `pip check`와 실제 stdio probe가 통과할 때까지 해당 환경은 미검증입니다. |
| SDK 검사 성공, 클라이언트에 CHIRON 도구가 없음 | 등록 범위와 현재 작업 폴더, 클라이언트 버전, 첫 연결 승인, 조직 정책을 확인하고 클라이언트를 재시작합니다. 프로젝트 경로에 공백이 있어도 명령과 인수를 분리해 등록합니다. |
| 중복 이름, 소유권 또는 설정 충돌 | `--dry-run`과 등록 가이드의 `probe`로 같은 이름의 항목과 관리 주체를 확인합니다. 기존 항목이 속한 클라이언트에서 명시적으로 정리한 후 재시도합니다. |
| 공고가 0건이거나 다른 클라이언트와 결과가 다름 | 데이터 절대 경로를 대조합니다. 새 경로에서 `chiron-core init-sample`을 실행합니다. 기존 빈 DB도 보존되므로 별도 새 경로에서 표본을 시험할 수 있습니다. |
| 개인 도구가 보이지 않음 | 기본 공개 연결의 정상 상태입니다. 해당 클라이언트에 별도로 승인된 `--personal` 서버와 토큰 파일이 있는지 확인합니다. |
| `VERSION_CONFLICT` | 최신 프로필이나 경험 버전을 다시 읽고 변경 내용을 확인한 뒤 새 버전으로 재시도합니다. |
| `FROZEN`, `SCHEMA_VERSION` | 동결용 DB를 별도로 준비한 뒤 읽기 전용으로 여세요. 운영 데이터는 백업과 스키마 확인 후 승인된 업데이트 절차를 사용합니다. |
| DNS, TLS, robots 실패 또는 REST 포트 점유 | 네트워크가 허용되는 호스트에서 공식 URL 및 이용 제한, loopback 포트 가용성을 확인합니다. 같은 소스의 실패 상태와 실제 0건은 별개입니다. 로컬 검증 절차는 `python scripts/verify_environment.py --help`에 있습니다. |
| 장비 JSON을 비교할 때 소스가 다르다고 표시 | `DEVICE-KIT.json`의 커밋과 wheel 해시로 복제했는지 확인합니다. GitHub `main`의 문서가 추가된 커밋과 키트의 제품 커밋은 서로 다른 값입니다. 같은 키트로 다시 검사한 뒤 새 JSON 이름을 지정합니다. [재현 명령](DEVICE-VERIFICATION.md) |
| PDF 텍스트가 없음 | 텍스트층, 암호화, 크기 한도와 선택 파서 설치를 확인합니다. 이미지 스캔의 OCR과 구형 HWP 상태는 따로 반환합니다. |

[클라이언트별 진단](platforms/client-registration.md), [업데이트와 복구](UPDATE-AND-UNINSTALL.md), [실제 검증 수준](TESTING-MATRIX.md)

## macOS에서 공식 HTTPS가 실패할 때

`python benchmarks/operational/tls_environment.py`는 주소나 인증정보를 출력하지 않고 로컬 CA 개수, 호스트명 검증, 프록시 설정 여부를 알려 줍니다. `collector_trust_store_counts`를 봅니다. 설정한 `SSL_CERT_FILE`이나 `SSL_CERT_DIR`이 있다면 조직에서 받은 신뢰 파일 경로를 확인하세요. 이 진단은 외부 TLS 연결을 시도하지 않습니다. DNS, robots, 실제 상세와 첨부 결과는 [수집 검증](LIVE-COLLECTION.md)에 따로 기록합니다.

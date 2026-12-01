# 설치와 MCP 모듈 계약

`scripts/verify_device.py`는 지정한 제품 커밋과 배포 wheel, 평가 자료의 해시를 대조하고 단계별 JSON을 씁니다. `scripts/verify_client_session.py`는 실제 클라이언트가 호출한 기록을 모아 운영체제별로 집계합니다. [실행 명령과 출력](../DEVICE-VERIFICATION.md)

| 모듈 | 책임 및 공개 입력/출력 | 의존과 확장 |
| --- | --- | --- |
| `scripts/install.py`, `install_source.py` | install, status, doctor, update, repair, rollback, uninstall. 입력은 로컬 체크아웃/ZIP/wheel, 프로필과 클라이언트 범위, 선택적 잠금 해시. 종료 코드와 JSON 결과를 반환합니다. | 표준 라이브러리, 격리 venv, pip, 로컬 어댑터. 새 설치 경로는 해시/버전과 실패시 기존 상태를 유지하는 테스트를 추가합니다. |
| `platform_runtime.data_directory` | 명시적 경로, 환경변수, 운영체제 규칙으로 사용자별 절대 경로를 정합니다. | 기본 경로 규칙과 실제 플랫폼 증거를 한 쌍으로 관리합니다. 도메인 코드에 운영체제별 분기를 추가할 필요가 없습니다. |
| `client_config.manage_client` | 클라이언트, 범위, 프로젝트, 실행 파일, 데이터 경로를 받아 미리보기, 등록, 상태 확인, 복원과 해제를 제공합니다. | 각 클라이언트의 공식 포맷을 따릅니다. 기존 설정의 다른 항목이 유지되는지 검사합니다. [공식 명령과 설정](../platforms/client-registration.md) |
| `sample.initialize` | 입력한 빈 폴더에 해당 배포본의 표본을 한 번 초기화합니다. 공개판은 합성 예시를, 내부 검증판은 과거 공고 표본을 사용합니다. 결과는 건수, 전체 ID/URL 지문, 생성/보존 상태입니다. | 공개 도메인 모델과 저장소를 재사용합니다. 기존 DB에는 표본을 덧쓰지 않습니다. 지원되는 로컬 파일시스템에는 hard link 기능이 필요합니다. |
| `integrations/mcp_server.py`, `diagnostics.py` | 로컬 MCP 요청을 공통 서비스에 전달합니다. doctor는 설치 상태와 선택적 실제 subprocess 응답을 제공합니다. | Core에는 특정 클라이언트 의존성이 없습니다. 전송 선택 지점은 서버 실행 함수입니다. Streamable HTTP는 같은 도구를 재사용하며 원격 개인 접근에는 요청별 인증과 동의가 필요합니다. 외부 배포와 실제 앱 검증은 별도로 기록합니다. |
| `credentials.new_token_file` | 로컬 계정용 토큰을 새 파일에 기록합니다. CLI 결과에 토큰 본문을 포함하지 않습니다. | POSIX 소유자 전용 권한 또는 Windows 사용자 SID ACL을 적용합니다. 실 Windows 검증 수준은 매트릭스를 따릅니다. |
| `scripts/build_plugins.py`, `plugins/chiron/` | 버전이 일치하는 선언형 매니페스트, 런처와 안내로 각 클라이언트 패키지를 생성합니다. | 새 공급자 추가 시 기존 Core를 그대로 사용합니다. [패키지 개발 계약](../PLUGIN-DEVELOPMENT.md) |

이번 후보에서 `scripts/fetch_release.py`는 고정한 배포 태그의 ZIP 크기, SHA-256과 manifest의 제품 커밋을 대조합니다. `scripts/install_skill.py`는 선택한 앱의 설치 및 공고 스킬 두 개를 등록하고 상태 조회와 제거를 처리합니다. `--client auto`는 현재 세션의 앱을 판별하고, 불분명한 경우 명시적인 클라이언트를 요구합니다. [에이전트 설치](../AGENT-INSTALL.md)

## 시험

```sh
python -m unittest tests.test_platform_runtime tests.test_sample_installation tests.test_credential_files
python -m unittest tests.test_install tests.test_client_config tests.test_client_plugins
python scripts/build_plugins.py --output build/plugins
python -m unittest discover -s tests -t .
```

설치 파일, 스키마, 출처나 정의된 데이터 경계가 일치하지 않으면 종료 코드와 오류 원인을 확인합니다. 네트워크나 현재 클라이언트 제한이 원인인 단계는 별도로 기록합니다. [오류 해결](../TROUBLESHOOTING.md), [새 배포 ADR](../decisions/0003-portable-distribution.md), [검증 매트릭스](../TESTING-MATRIX.md)

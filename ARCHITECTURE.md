# CHIRON 아키텍처

## 문서에서 자격 판정까지

공식 문서에서 보이는 표제와 자식 항목을 읽고, 표제가 지정한 논리 연산과 각 항목의 인용을 공개 공고에 연결한다. 자격 엔진은 해당 공고의 현재 문서 지문, 항목 수, 적용 범위와 목록 경계를 검사한 뒤 승인된 프로필과 대조한다. 해석할 수 있는 원문, 확보해야 할 첨부, 사용자에게 물을 정보를 구분한다. [rc6 검증 범위](docs/RELEASE-0.3.0rc6.md)

## 자격 판정에서 공개 공고와 개인 기록이 만나는 지점

수집기는 공식 상세 본문의 필수 요건과 목록의 범위를 각각 기록한다. 같은 공고의 출처, URL, 문서 지문으로 두 근거가 연결될 때 자격 엔진이 목록 전체를 확인할 수 있다. 개인 MCP 도구는 이 결과를 해당 사용자가 확인한 프로필과 대조한다. 원문을 다시 확인할 항목과 사용자에게 물을 항목은 따로 반환한다. 장학금 목록은 자격과 접수 가능 시점을 각각 확인한다. [자격 알고리즘](docs/modules/eligibility-algorithm.md), [rc5 검증](verification/v030rc5/README.md)

## 현재 공고와 과거 근거의 경계

장학금 자격, 마감과 중복 수혜 판단은 공통 Core에서 계산합니다. 조회 시 현재 관측의 URL과 문서 지문을 확인하고 과거 근거는 이력에서 보존합니다. 개인 프로필을 모델 추출 입력에 보내지 않습니다. [엔진별 실제 구현](docs/modules/rc4-implementation-audit.md), [조합 판정 계약](docs/modules/financial-combinations.md)

공개 도구는 공고와 필드 근거를 공개 SQLite에서 읽습니다. 사용자 프로필을 이용한 자격 판정과 추천은 해당 사용자가 권한을 준 연결에서 진행합니다. AI가 제안한 규칙은 공식 원문과 같은 공고의 같은 문서 버전에서 다시 대조합니다. 수집 실패, 조건 충돌과 근거 부족을 보존합니다. [M01~M17 알고리즘과 평가](docs/modules/intelligence-engines.md), [근거 검증](docs/modules/evidence-algorithm.md)

설치 요청은 [설치 스킬](plugins/chiron/skills/chiron-install/SKILL.md)이 받아 사용 중인 앱의 등록 범위를 정합니다. 설치 관리자는 한 런타임을 준비하고 앱별 어댑터가 그 실행 파일을 가리키게 합니다. 재설치와 앱 전환 뒤에도 같은 사용자 데이터 경로를 재사용합니다. [설치와 배포 계약](docs/modules/distribution.md)

공고와 커리어 자료는 하나의 Core가 처리합니다. `create_mcp()`가 로컬 stdio와 HTTP의 공개 도구를 등록합니다. `remote_mcp`는 전송을, `remote_guard`와 `remote_auth`는 네트워크 경계와 요청별 권한을 맡습니다. `chiron.operations`는 공개 상태와 SQLite 백업을 제공합니다. `scripts/install.py`와 `chiron.client_config`가 설치와 클라이언트 설정을 관리합니다. 기존 loopback REST는 독립 WSGI 진입점입니다. [원격 MCP ADR](docs/decisions/0004-remote-mcp.md), [인증 계약](docs/AUTHENTICATION.md), [설치 ADR](docs/decisions/0003-portable-distribution.md)

새 정보원을 찾을 때는 공식 디렉터리와 학교 홈페이지에서 게시판 후보를 고릅니다. 사용자가 초기 수집을 요청하면 `refresh-public`은 서울대 지구환경과학부 게시판 한 곳에서 목록 한 페이지와 상세 최대 세 건을 조회합니다. `PublicHTTPS`가 robots와 접근 범위를 확인하며, `collectors.runtime`이 HTML에서 공고와 근거를 추출합니다. 기존 인하대 및 교외 공고 MCP의 응답은 별도 어댑터로 받아 공개 DB에 저장합니다. 수집 경로는 관측값과 함께 기록합니다. [수집 모듈 계약](docs/modules/collection-engine.md), [수집 규칙과 저장 경계](docs/decisions/0002-collection-engine.md)

수집 규칙은 생성, 테스트, 검증 또는 거부, 활성화, 성능 저하, 사용 종료, 롤백 이력을 기록합니다. 검증한 주소와 신뢰 범위를 버전에 묶습니다. 운영자는 로컬 CLI에서만 규칙과 예약을 변경할 수 있습니다. 작업 종료, 공고 저장과 체크포인트는 한 트랜잭션으로 반영됩니다.

Core는 Python 모듈러 모놀리스로 실행합니다. 기존 두 MCP는 독립 프로세스와 스키마를 유지하고 CHIRON이 그 결과를 정규화합니다. HTTP, stdio, CLI는 같은 애플리케이션 서비스 메서드를 호출합니다.

v0.3.0의 기본 연결은 로컬 stdio입니다. 같은 OS 사용자 안에서 GPT 계열, Claude와 Google 계열의 승인한 클라이언트는 같은 데이터 폴더와 하나의 Core를 씁니다. 가입 절차나 중앙 사용자 DB 없이 동작합니다. 공개 전송과 기존 요청별 OAuth 경계는 별도로 유지합니다. [공용 로컬 저장소 ADR](docs/decisions/0005-shared-local-memory.md)

## 시스템 구조도

![공식 게시판과 기존 공개 MCP의 수집 경로, 공통 Gateway에서 갈라지는 공개 조회와 권한별 개인 기능](docs/architecture/system.svg)

그림에서 왼쪽 화살표는 공고와 근거가 저장되는 경로, 오른쪽 화살표는 클라이언트가 호출하는 서비스와 그 서비스가 읽거나 쓰는 저장소를 가리킵니다. M01~M17은 모두 부분 구현 상태입니다. 각 엔진에서 실제 동작하는 기능과 평가가 필요한 범위는 [엔진 감사표](docs/modules/rc4-implementation-audit.md)에 있습니다. Mac의 설치와 통신, 네이티브 Codex 호출 및 Work 터미널 중계 기록은 [rc4 검증 기록](verification/v030rc4/README.md)에서 각각 확인할 수 있습니다.

구조가 바뀌면 [SVG 원본](docs/architecture/system.svg)의 노드와 연결선을 수정합니다. 아래 명령은 같은 원본에서 [Mermaid](docs/architecture/system.mmd)와 [고해상도 PNG](docs/architecture/system.png)를 다시 만듭니다. 그림을 내보내는 장비에 `rsvg-convert` 또는 Node.js와 `sharp`가 필요합니다.

```bash
python scripts/render_architecture.py
```

다음 명령은 Python 표준 라이브러리로 Mermaid 내용, PNG 크기와 청크 무결성, PNG에 기록된 SVG 원본 지문을 검사합니다.

```bash
python scripts/render_architecture.py --check
```

## 모듈과 인터페이스

| 모듈 | 인터페이스 |
| --- | --- |
| Core | `Source`, `Scan`, `Record`, `Evidence`, `Requirement`, `Question` |
| Collector adapters | 기존 MCP 응답 → 출처 레지스트리와 source별 `Scan`. 등록 수와 실제 시도 수를 별도 관리 |
| Collector Factory | 공개 HTML 링크 → 선언형 식별 규칙 → 독립 페이지 대조 → 후보 저장 및 활성화 |
| Opportunity Store | 수집 실행, 공고 및 원문 관측, 필드 근거, 버전 및 규칙 이력 |
| Career Memory | 클라이언트별 읽기와 쓰기 권한, 프로필 버전, 문서 출처, 지원 기록, 작업 상태와 인수인계 |
| Eligibility, Matching and Applications | 공통과 프로그램별 요건, AND, OR, NOT, 증거가 있는 추천과 문항별 작성 컨텍스트 |
| Scholarship Mode | 자격과 지원 기간, 지급과 서류 관측값을 같은 공고와 개인 저장소에서 비교 |
| Integrations | CLI, loopback WSGI REST, MCP stdio 및 Streamable HTTP. 원격 개인 경로는 요청별 보호 리소스 정책을 명시적으로 연결할 때만 등록 |

## 저장 및 갱신

공통 DB와 개인 DB는 별도 파일과 스키마 버전을 사용합니다. 수집 실행과 공고 관측은 한 트랜잭션으로 반영합니다. 공개 URL 식별자로 공고를 연결하되 제목만으로 병합하지 않습니다. 관측 이력은 출처와 식별자별로 쌓입니다. 시간이 오래된 응답과 접근 실패는 확인된 기록을 덮어쓰지 않습니다. 같은 우선순위의 근거가 다른 값을 주장하면 현재값과 대안을 함께 제공합니다.

개인 레코드를 여러 클라이언트가 동시에 수정하면 쓰기 트랜잭션 안에서 버전을 대조합니다. 공개 SQLite는 대량 검색과 수집 이력에 씁니다. 개인 SQLite의 일부 기록은 JSON, Markdown, JSONL로 내보냅니다. 사용자가 검토한 프로필과 작업 상태는 확인한 버전으로 반영합니다. [저장 원본과 파일 계약](docs/LOCAL-MEMORY.md)

신규 개발과 패키징은 MacBook Air M1에서 공통 트리를 사용합니다. 직접 HTTPS와 장시간 부하는 Ryzen Windows 데스크톱에서, 깨끗한 Windows 및 Ubuntu 설치는 MSI PS63과 게스트에서 검증합니다. [세 장비와 공통 평가 자료](docs/DEVICE-VERIFICATION.md)

모듈별 실행과 오류는 [인터페이스 문서](docs/modules/interfaces.md), 기술 선택의 이유는 [ADR 0001](docs/decisions/0001-modular-core.md), 개인정보와 동결 경계는 [보안 정책](SECURITY.md)에 있습니다.

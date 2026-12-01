# CHIRON 아키텍처

## 현재 공고와 과거 근거의 경계

장학금 자격, 마감과 중복 수혜 판단은 공통 Core에서 계산합니다. 조회 시 현재 관측의 URL과 문서 지문을 확인하고 과거 근거는 이력에서 보존합니다. 개인 프로필을 모델 추출 입력에 보내지 않습니다. [엔진별 실제 구현](docs/modules/rc4-implementation-audit.md), [조합 판정 계약](docs/modules/financial-combinations.md)

rc3에서는 공개 SQLite의 공고와 필드 근거를 확인한 뒤, 승인된 개인 연결에서만 자격과 추천 순위를 계산합니다. AI가 제안한 규칙은 공식 원문과 같은 공고의 같은 문서 버전에서 다시 대조합니다. 수집 실패, 조건 충돌과 근거 부족을 보존합니다. [M01~M17 알고리즘과 평가](docs/modules/intelligence-engines.md), [근거 검증](docs/modules/evidence-algorithm.md)

설치 요청은 [설치 스킬](plugins/chiron/skills/chiron-install/SKILL.md)이 받아 사용 중인 앱의 등록 범위를 정합니다. 설치 관리자는 한 런타임을 준비하고 앱별 어댑터가 그 실행 파일을 가리키게 합니다. 재설치와 앱 전환 뒤에도 같은 사용자 데이터 경로를 재사용합니다. [설치와 배포 계약](docs/modules/distribution.md)

공고와 커리어 자료는 하나의 Core가 처리합니다. `create_mcp()`가 로컬 stdio와 HTTP의 공개 도구를 등록합니다. `remote_mcp`는 전송을, `remote_guard`와 `remote_auth`는 네트워크 경계와 요청별 권한을 맡습니다. `chiron.operations`는 공개 상태와 SQLite 백업을 제공합니다. `scripts/install.py`와 `chiron.client_config`가 설치와 클라이언트 설정을 관리합니다. 기존 loopback REST는 독립 WSGI 진입점입니다. [원격 MCP ADR](docs/decisions/0004-remote-mcp.md), [인증 계약](docs/AUTHENTICATION.md), [설치 ADR](docs/decisions/0003-portable-distribution.md)

공개 수집은 공식 학교 디렉터리에서 시작합니다. `PublicHTTPS`가 접근 정책을 확인한 뒤 목록과 상세 HTML을 읽습니다. `collectors.factory`의 규칙으로 글을 찾으면 상세 추출기가 원문 근거를 만들고, 수집 작업이 공통 DB에 저장합니다. rc2는 상세 표제, 페이지 식별과 새 공고 검증을 보강했습니다. 개인 기능은 공고가 저장된 뒤 서비스 인터페이스로 연결합니다. [수집 모듈 계약](docs/modules/collection-engine.md), [수집 규칙과 저장 경계](docs/decisions/0002-collection-engine.md)

수집 규칙은 생성, 테스트, 검증 또는 거부, 활성화, 성능 저하, 사용 종료, 롤백 이력을 기록합니다. 검증한 주소와 신뢰 범위를 버전에 묶습니다. 운영자는 로컬 CLI에서만 규칙과 예약을 변경할 수 있습니다. 작업 종료, 공고 저장과 체크포인트는 한 트랜잭션으로 반영됩니다.

초기 버전은 Python 모듈러 모놀리스입니다. 기존 두 MCP는 독립 프로세스와 스키마를 유지하고 CHIRON이 그 결과를 정규화합니다. HTTP, stdio, CLI는 같은 애플리케이션 서비스 메서드를 호출합니다.

v0.3.0의 기본 연결은 로컬 stdio입니다. 같은 OS 사용자 안에서 GPT 계열, Claude와 Google 계열의 승인한 클라이언트는 같은 데이터 폴더와 하나의 Core를 씁니다. 가입 절차나 중앙 사용자 DB 없이 동작합니다. 공개 전송과 기존 요청별 OAuth 경계는 별도로 유지합니다. [공용 로컬 저장소 ADR](docs/decisions/0005-shared-local-memory.md)

```mermaid
flowchart TD
    G["승인한 로컬 클라이언트"] --> S["공통 서비스"]
    M["기존 두 MCP"] --> C["공개 공고 정규화"]
    F["게시판 규칙 실행기"] --> C
    C --> P["공통 공고 SQLite"]
    S --> P
    S --> U["개인 커리어 SQLite"]
    U --> X["JSON, Markdown, JSONL"]
    P --> R["자격 판정, 추천"]
    U --> R
    R --> A["초안 검증, 일정 제안"]
```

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

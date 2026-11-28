# CHIRON 아키텍처

초기 버전은 Python 모듈러 모놀리스입니다. 기존 두 MCP는 독립 프로세스와 스키마를 유지하고 CHIRON이 그 결과를 정규화합니다. HTTP, stdio, CLI는 같은 애플리케이션 서비스 메서드를 호출합니다.

```mermaid
flowchart TD
    G["CLI, REST, MCP"] --> S["애플리케이션 서비스"]
    M["기존 두 MCP"] --> C["공개 공고 정규화"]
    F["게시판 규칙 실행기"] --> C
    C --> P["공통 공고 SQLite"]
    S --> P
    S --> U["개인 커리어 SQLite"]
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
| Career Memory | 인증된 주체로 격리한 프로필, 경험, 지원 상태, 일정, 초안과 변경 버전 |
| Matching and Applications | 검증된 자격 비교, 단순 관련성 정렬, 확정 경험에서 만든 초안 및 근거 확인 |
| Integrations | CLI, loopback WSGI REST, 로컬 MCP stdio |

## 저장 및 갱신

공통 DB와 개인 DB는 별도 파일과 스키마 버전을 사용합니다. 수집 실행과 공고 관측은 한 트랜잭션으로 반영합니다. 공개 URL 식별자로 공고를 연결하되 제목만으로 병합하지 않습니다. 관측 이력은 출처와 식별자별로 쌓입니다. 시간이 오래된 응답과 접근 실패는 확인된 기록을 덮어쓰지 않습니다. 같은 우선순위의 근거가 다른 값을 주장하면 현재값과 대안을 함께 제공합니다.

모듈별 실행과 오류는 [인터페이스 문서](docs/modules/interfaces.md), 기술 선택의 이유는 [ADR 0001](docs/decisions/0001-modular-core.md), 개인정보와 동결 경계는 [보안 정책](SECURITY.md)에 있습니다.

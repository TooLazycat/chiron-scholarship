# 모듈별 계약과 검증

| 모듈 및 진입점 | 입력 → 출력 | 의존 관계 및 확장 | 오류와 시험 |
| --- | --- | --- | --- |
| `core.py` | 공통 출처, 응답, 공고, 근거, 문항, 조건 데이터 | 표준 라이브러리. 새 역할은 증거 타입과 시간 정밀도를 함께 정의 | `test_store`에서 잘못된 빈 결과, 충돌, 검증 URL 검사 |
| `collectors/legacy.py`, `legacy_client.py` | 기존 registry, 목록, 선택 상세 → 출처별 표준 `Scan` | 읽기 전용 MCP. 기존 공개 명칭과 SDK 런타임 유지 | 잘못된 레코드 격리, `LEGACY_SCOPE`. `tests.test_legacy` |
| `collectors/factory.py`, `network.py` | 공식 HTML, 허용 호스트, 독립 페이지의 정답 → 수집 규칙과 조회 범위 | 선언형 URL 규칙. 새 입력 형식은 공통 `Scan` 계약을 따름 | `PARSER_BROKEN`, `ROBOTS_UNVERIFIED`, `RATE_LIMITED`. `tests.test_factory` |
| `collectors/discovery.py`, `extraction.py`, `runtime.py` | 상세 제목, 본문, 후속 목록, 게시물 ID → 확인한 동일성, 필드 근거와 조회 범위 | 공식 HTML 및 허용한 문서 파서 | `HOLDOUT_TITLE_COLUMN_UNCONFIRMED`, `FOLLOWUP_NOVEL_ROWS_UNCONFIRMED`. `tests.test_notice_details`, `tests.test_pagination_rc2` |
| `collectors/university.py` | 공식 형식 CSV → 중복을 제거한 본교 후보와 미확인 URL | 후보 등록과 실제 게시판 시도를 독립적으로 집계 | 헤더, URL 검증. `tests.test_admin` |
| `opportunities.py` | 공고 스캔 → 공통 DB 및 조회 범위, 원문 증거와 관측 이력 | 공개 DB, 트랜잭션, 중복 조건 통제 | 동시 재생, SQLite 재시작, 정정과 충돌. `tests.test_store` |
| `career_memory.py` | 로컬 인증 토큰 및 프로필, 경험 → 소유자 범위 값과 버전 | 개인 DB. 새 개인 엔터티의 조회, 수정, 삭제에 인증된 주체 적용 | `UNAUTHORIZED`, `VERSION_CONFLICT`. `tests.test_personal` |
| `matching.py` | 공고, 프로필, 경험 → 자격 및 설명 가능한 추천 | 결정론. 공식 근거 및 완전한 조건에서만 자격을 확정 | 미확인/부적합, 날짜 정밀도 경계. `tests.test_personal` |
| `applications.py` | 문항 및 확인 경험 → 초안, 사실 ID와 제한 길이 | 외부 모델 없이 동작. 새 문장 생성기는 별도 사실 검증을 통과해야 함 | `DRAFT_CONFLICT`, 근거 누락, 문자 기준 확인. `tests.test_personal` |
| `scheduler.py` | 공고 마감 증거 및 개인 상태 → 일정 제안과 확정 항목 | 시간 단위를 유지하고 외부 캘린더는 슬롯 밖에서 연동 | 날짜-only와 이벤트 중복. `tests.test_personal` |
| `integrations/rest.py`, `integrations/mcp_server.py` | 구조화 입력 → JSON 또는 MCP 도구 응답 | `service.py`에 위임. 운영 기능은 사용자 gateway 밖에 배치 | 입력 제한, 권한과 계약. `tests.test_personal`, `tests.test_mcp` |
| `integrations/remote_mcp.py`, `remote_guard.py`, `remote_auth.py` | SDK의 HTTP 요청과 선택형 보호 정책 → 같은 공개 도구와 요청자에게 허용한 개인 도구 | 전송, 요청 제한, 토큰 검증, 계정 동의를 분리. [전송 계약](../REMOTE-MCP.md), [인증 계약](../AUTHENTICATION.md) | `tests.test_remote_mcp`, `tests.test_remote_auth`. 기본 공개 경로는 준비한 공개 DB를 읽기 전용으로 연다. |
| `operations.py`, `recruitment_snapshot.py` | 로컬 데이터 디렉터리와 명시적으로 선택한 작업 → 운영 상태, 새 경로의 검증 백업 또는 추가 공고 수 | 백업은 SQLite, 추가 공고는 해시로 고정한 공개 자료를 사용. 수집 실패와 마지막 관측을 보관 | [운영 절차](../OPERATIONS.md), [표본 검산](../LIVE-COLLECTION.md) |
| `notice_semantics.py`, `eligibility.py` | 공고의 근거와 프로그램 범위, 확인된 개인 정보 → 구조화한 조건과 판단 | 명시한 범위와 연결어를 분석합니다. 문장 범위가 불명확하면 미확인 조건을 반환합니다. | [조건과 검증](../SCHOLARSHIP-MVP.md), `tests.test_core_intelligence` |
| `career_documents.py`, `local_memory.py` | 근거가 있는 구조화 문서, 버전과 권한 → 확인한 사실, 휴대용 기억과 인수인계 | 원문 위치와 해시를 쓰며, 반영할 JSON과 Markdown은 사용자가 확인합니다. | `VERSION_REQUIRED`, `VERSION_CONFLICT`, `EXPORT_SCHEMA`. `tests.test_shared_local_memory` |
| `scholarship.py`, `financial_opportunities.py` | 공개 공고와 승인된 개인 자료 → 유형, 적격, 금액, 준비 자료와 남은 확인 | 기존 공통 스키마를 재사용합니다. 금액, 시간, 상태의 근거를 포함합니다. | `NOT_APPLICABLE`, `NEEDS_VERIFICATION`, `CONFLICTING_EVIDENCE`는 운영 장애와 별도 상태입니다. |

## REST v1

| 메서드 및 경로 | 권한 및 payload |
| --- | --- |
| GET `/health`, `/v1/coverage` | 공개 |
| GET `/v1/opportunities`, `/v1/opportunities/{id}` | 공개. 목록은 `keyword`, `source_id`, `category`, `limit`, `offset` |
| GET/PUT `/v1/profile` | Bearer. PUT은 전체 프로필과 선택 `expected_version` |
| POST `/v1/experiences` | Bearer. 경험 구조 데이터 |
| PUT/DELETE `/v1/experiences/{experience_id}` | Bearer. 소유자 경험만 변경 |
| GET `/v1/recommendations` | Bearer. 선택 `limit` |
| GET/PUT `/v1/applications/{opportunity_id}` | Bearer. `status` 및 실제 결과를 기록할 때 `confirmed: true` |
| PUT `/v1/applications/{opportunity_id}/events` | Bearer. `kind`, `value`, `precision`, 선택 `id` |
| POST `/v1/drafts/{opportunity_id}` | Bearer. `question_id` 또는 `question`, 선택 `experience_ids` |
| POST `/v1/drafts/{opportunity_id}/{draft_id}` | Bearer. `{"approve":true}` |
| GET `/v1/account/export` / DELETE `/v1/account` | Bearer. 계정 내보내기와 삭제 |

설치 관리자는 `mcp --collection`을 등록해 공개 도구 7개를 연결합니다. 레거시 옵션 없는 `mcp` 호출은 `search_opportunities`, `get_opportunity`, `get_coverage`를 제공합니다. 개인 세션은 프로필, 경험, 추천 및 초안 도구를 추가합니다. 계정 생성, 규칙 활성화 및 공식 출처 신규 실행은 CLI 경계에 있습니다.

v0.2 수집 모듈, 새 공개 조회 경로와 운영자 명령은 [수집 엔진 모듈 계약](collection-engine.md), [정기 수집](../collection-jobs.md), [온보딩](../../ONBOARDING.md)에 있습니다. 기존 MCP stdio 도구 목록은 기본 설정으로 그대로 호출할 수 있습니다.

# 모듈별 계약과 검증

## 개발판 로컬 자격 MCP

소유자가 승인한 로컬 stdio는 자격 이력 등록 및 목록, 공고별 판정, 상태별 추천, 준비 상태 갱신을 제공한다. 조회와 변경 권한을 따로 검사하며 공개 및 원격 MCP에는 등록하지 않는다. 저장 요청에는 사용자 확인과 현재 기록 버전이 필요하고, 공고별 요청은 현재 원문 지문과 추적할 요건의 ID도 받는다. [도구 이름과 사용 예](../QUALIFICATION-READINESS.md#실제로-요청하는-순서), [MCP 계약](../../src/chiron/integrations/qualification_mcp.py)

`find_opportunities_by_readiness`의 선택 인자 `published_window_only`를 켜면 현재 접수 기간을 확인한 결과만 남긴다. 상태를 조회할 권한과 도구 이름은 기존 계약을 따른다. [기간 필터와 접수 상태](../QUALIFICATION-READINESS.md)

## v0.4.0의 로컬 지원 준비 인터페이스

공식 URL 한 개는 `prepare_application_packet`의 `source_url`로 전달한다. `request_application_writing`은 문서 유형과 공유 승인을 확인하고 설치 이름, 선택한 스킬과 개입 강도를 반환한다. 소유자는 검증 결과를 보고 파일에 적용할 수정만 고른다. [윤문 계약과 예시](../ADAPTIVE-WRITING.md)

공식 공고의 상세 HTTPS 주소만 입력하면 먼저 공개 저장소에서 같은 주소를 찾는다. 없으면 지정한 호스트의 공개 페이지를 읽어 URL과 본문 해시를 기록한다. 같은 페이지임을 확인할 수 없거나 확인할 첨부·범위가 남은 경우 검토한다. 로그인 세션, 지원자 정보, 양식 작성 권한을 이 조회에 전달하지 않는다. [공고 입력 판독기](../../src/chiron/job_intake.py)

근거 검토와 자격 정보 설정은 소유자용 로컬 인터페이스다. 공개 MCP 7개에는 개인 자료 조회, 채용 양식 입력과 제출 권한이 없다. 양식 매핑은 근거가 부족한 항목을 미해결로 내보내며 동의와 서명은 수동으로 남긴다. [양식 매핑](../../src/chiron/form_mapping.py), [실사이트 권한](../ATS-COMPATIBILITY.md)

로컬 CLI는 포트폴리오 등록, 사실 확인, 지원서 상태 조회와 기업별 서류 생성을 연결한다. 공개 MCP와 채용 사이트 측 권한은 별도로 관리한다. [입력과 단계별 결과](../APPLICATION-COPILOT.md), [M01~M17 연결](application-copilot.md)

빌더 JSON 호출과 공개 MCP stdio 및 HTTP가 같은 입력 스키마를 제공합니다. 등록되지 않은 인수와 숫자로 변환할 수 있는 문자열도 거절합니다. `builder-preflight`는 합성 공고로 로컬 JSON과 stdio에서 공개 조회 7개의 응답을 대조합니다. [빌더 실행 안내](../BUILDER.md)

## rc4 인터페이스

기존 공개 stdio 도구를 유지합니다. 인증된 장학금 검색은 선택한 공고들의 동시 신청과 수혜 결과를 구분하며, 운영자의 공식 공고 갱신은 설치 관리자에서 별도로 요청합니다. [금융 응답의 제한](financial-combinations.md), [수집 명령](../LIVE-COLLECTION.md)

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
| GET `/v1/recommendations` | Bearer. 선택 인자 `limit`, `category`, `keyword`, `mode`, `after_id`. 자격 전체 조회는 `mode=eligibility`와 이전 응답의 `next_after_id`를 사용합니다. |
| GET/PUT `/v1/applications/{opportunity_id}` | Bearer. `status` 및 실제 결과를 기록할 때 `confirmed: true` |
| PUT `/v1/applications/{opportunity_id}/events` | Bearer. `kind`, `value`, `precision`, 선택 `id` |
| POST `/v1/drafts/{opportunity_id}` | Bearer. `question_id` 또는 `question`, 선택 `experience_ids` |
| POST `/v1/drafts/{opportunity_id}/{draft_id}` | Bearer. `{"approve":true}` |
| GET `/v1/account/export` / DELETE `/v1/account` | Bearer. 계정 내보내기와 삭제 |

설치 관리자는 `mcp --collection`을 등록해 공개 도구 7개를 연결합니다. 레거시 옵션 없는 `mcp` 호출은 `search_opportunities`, `get_opportunity`, `get_coverage`를 제공합니다. 개인 세션은 프로필, 경험, 추천 및 초안 도구를 추가합니다. 계정 생성, 규칙 활성화 및 공식 출처 신규 실행은 CLI 경계에 있습니다.

v0.2 수집 모듈, 새 공개 조회 경로와 운영자 명령은 [수집 엔진 모듈 계약](collection-engine.md), [정기 수집](../collection-jobs.md), [온보딩](../../ONBOARDING.md)에 있습니다. 기존 MCP stdio 도구 목록은 기본 설정으로 그대로 호출할 수 있습니다.

## rc3 추천 조회

개인 MCP의 `recommend_opportunities`에서 `ranked`는 관련도가 있는 공고에 우선순위를 두고, 관심사 점수가 0인 장학금과 지원금, 학생 근로도 후보로 살펴봅니다. `eligibility`는 관심사 점수에 관계없이 요청한 범위에서 필수 조건을 평가합니다. 적격과 확인이 필요한 공고는 응답의 `eligible`와 `needs_verification`에 ID로 나뉘며, 각 ID의 판정 근거와 모집 시기는 같은 페이지의 `items`에 있습니다. 종료가 확인된 공고와 필수 자격 미충족 공고는 추천 범위에서 빠집니다.

개인 MCP의 `find_scholarships`는 지원 금액과 지급 일정, 제출 서류를 함께 보여 줍니다. 한 그룹의 다음 결과는 `group`을 지정하고 `next_after_id[group]` 값을 `after_id`로 넘겨 조회합니다. 공개 검색에서 찾은 지원 유형의 근거가 부족하면 개인 조회에서도 확인 필요 목록에 남습니다. `official_url`이 비어 있을 때 관측 주소는 `canonical_url`에서 확인합니다. [합성 추천 결함 재현](../../benchmarks/scholarship/recommendation_trace.py)

공개 검색의 `title_match=hangul_spacing`은 붙여 쓰거나 띄어 쓴 한글 제목을 함께 찾습니다. 기본값 `literal`은 기존 검색을 유지합니다. 후보 이름, 개인 경험 ID와 관련도 점수를 반환하는 추천에서는 `relevance_components`로 단어, 선호 범주, 확인한 경험과 진로가 몇 점씩 반영됐는지 확인할 수 있습니다. 자격과 접수 가능 시기는 이 점수와 별도로 반환합니다.

지원서의 `review_application_draft`는 수정한 글을 줄 단위로 확인합니다. `claim_reviews`에서 확인된 줄에는 `fact_id`, `source_version`, 경험 필드 이름이 담깁니다. 어떤 사실에 해당하는지 특정하지 못하면 사실 ID와 버전은 비워 두고 이유를 돌려줍니다. 팀 성과에는 팀 성과임을 밝히는 문구가 필요합니다. 문맥이 바뀐 수치는 같은 숫자가 다른 경험에 있어도 확인을 요청합니다. 확인한 경험이 수정되면 이전 초안은 승인할 때 다시 대조합니다.

이력서·포트폴리오 분석 결과를 가져올 때는 같은 문장에서 팀 주어를 잘라 낸 인용과 수치 단위를 잘라 낸 인용을 거절합니다. 같은 인용이 여러 곳에 나오면 개인 행동이나 성과의 위치를 특정할 수 있도록 더 긴 인용이 필요합니다. 확인된 사실을 자유롭게 바꿔 쓴 문장은 사용자가 검토할 수 있게 원래 표현 그대로 돌려줍니다. [출처와 편집 회귀 시험](../../tests/test_application_provenance.py)

[제목 검색과 추천 알고리즘, 비용 및 검증 결과](retrieval-and-ranking-algorithms.md)

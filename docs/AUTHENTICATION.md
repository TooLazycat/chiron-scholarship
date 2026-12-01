# CHIRON 원격 인증과 사용자 권한

기본 HTTP 서버는 `/mcp`에서 공개 공고 조회 도구 7개를 제공합니다. 개인 엔드포인트의 기본값은 비활성입니다. v0.2.2rc1의 개인 경로는 임시 계정과 로컬 검증 키로 시험했습니다. v0.2.2rc2의 장비 시험은 공개 모드의 연결을 확인했습니다. 실제 IdP를 거친 사용자 동의와 운영 연결은 미검증입니다. [전송별 확인 범위](TESTING-MATRIX.md)

## 실행 경계

| 경로 | 인증 | 노출되는 데이터 |
| --- | --- | --- |
| 로컬 stdio 공개 모드 | OS 사용자의 로컬 프로세스 | 공개 공고와 수집 상태 |
| 로컬 stdio 개인 모드 | 사용자가 명시한 기존 CHIRON 세션 | 해당 로컬 계정의 프로필, 경험, 추천, 지원 관리 |
| HTTP `/mcp` | 공개 조회 | 공통 공개 DB의 읽기 전용 결과 |
| HTTP `/mcp/personal` | 해당 요청의 OAuth 액세스 토큰과 로컬 계정의 등록된 동의 | 해당 사용자에게 허용한 개인 도구 |

HTTP 개인 서버로 로컬 stdio 세션을 전달하면 시작 단계에서 거절합니다. MCP 도구의 인수에는 사용자 ID나 계정 토큰이 없습니다. 기존 계정 및 OAuth 등록이 있어야 개인 HTTP 요청을 처리합니다. 이 경로는 데이터베이스를 새로 만들거나 스키마를 변경하지 않습니다.

운영자 계정에도 개인 계정을 대리하는 권한은 없습니다. 원격 MCP의 양쪽 도구 집합에서 수집 실행, 수집 규칙 생성, 배포, 계정 연결 관리, 지원서 제출은 제공하지 않습니다.

## OAuth 리소스 서버

인증 어댑터는 `chiron.integrations.remote_auth.RemoteAuth`입니다. 운영자가 직접 검토한 HTTPS 발급자 URI, 정확한 보호 리소스 URI, 허용할 클라이언트 ID, `kid`별 RSA 공개키와 `GrantStore` 인스턴스를 받습니다. 어댑터를 명시적으로 주입한 `create_app(..., authorization=policy)`에서만 개인 경로를 등록합니다. 보호 리소스 URI는 전송 계층에 설정한 외부 HTTPS URL의 `/mcp/personal`과 일치해야 합니다.

CHIRON은 보호 리소스 메타데이터를 `/.well-known/oauth-protected-resource/mcp/personal`에 게시합니다. 보호 요청에서 인증이 필요하면 HTTP 401의 `WWW-Authenticate`에 이 문서의 `resource_metadata` URI를 제공합니다. 메타데이터에는 리소스, 발급자, 지원 범위, Bearer 헤더 방식이 있습니다. 클라이언트 등록, 로그인, 사용자 동의, PKCE를 사용한 인가 코드 교환, 토큰 발급, 갱신은 선택한 외부 인가 서버와 클라이언트가 담당합니다. 실제 연동 시 클라이언트가 인가와 토큰 요청에 정확한 `resource`를 사용하는지도 확인해야 합니다. [MCP Authorization](https://modelcontextprotocol.io/specification/2025-11-25/basic/authorization), [RFC 9728](https://www.rfc-editor.org/rfc/rfc9728)

검증은 설치 환경의 PyJWT와 cryptography를 사용합니다. 토큰은 단일 `Authorization: Bearer` 헤더로 받습니다. 서버에 고정한 `RS256`과 2048∼8192비트 공개키를 사용하며, `typ`은 `at+jwt` 또는 `application/at+jwt`를 받습니다. 서명, `iss`, 단일 `aud`, `sub`, 등록된 `client_id`, `iat`, `exp`, `jti`, `scope`와 제공된 `nbf`를 검사합니다. 기본 허용 수명은 1시간입니다. 발급 정책에 맞춰 최대 24시간 범위에서 더 짧거나 긴 한도를 명시할 수 있습니다. 키를 바꿀 때는 신뢰 경로에서 확인한 공개키로 설정을 갱신합니다. 요청이 제공하는 키 위치를 조회하는 네트워크 작업은 없습니다. [RFC 9068](https://www.rfc-editor.org/rfc/rfc9068), [PyJWT 검증 API](https://pyjwt.readthedocs.io/en/stable/api.html)

무효한 토큰은 401입니다. 서명은 유효하더라도 연결되지 않은 계정, 허용되지 않은 범위 또는 심사 동결 중 변경은 403입니다. 토큰의 범위가 부족한 요청에는 `insufficient_scope`와 필요한 범위를 표시합니다. 손상되거나 호환되지 않는 권한 저장소는 503입니다. 응답이나 진단에 서명 토큰, 사용자 입력 내용, 외부 subject, 내부 계정 ID를 기록하지 않습니다.

## 사용자 동의와 조회 도구

사용 가능한 범위는 토큰에 부여된 범위와 로컬 사용자가 해당 리소스, 클라이언트에 등록한 범위의 교집합입니다. `tools/list`는 현재 사용할 수 있는 도구를 반환합니다. `tools/call`은 매 요청마다 계정의 존재와 최신 동의를 다시 확인합니다.

| 원격 도구 | 필요한 범위 | 동의하는 동작 |
| --- | --- | --- |
| `get_profile` | `chiron:profile:read` | 본인의 프로필과 버전 조회 |
| `update_profile` | `chiron:profile:write` | 본인 프로필 전체 갱신, 선택적 버전 검사 |
| `list_experiences` | `chiron:experiences:read` | 본인의 경험, 증빙 참조 및 확인 상태 조회 |
| `save_experience` | `chiron:experiences:write` | 본인 경험 추가, 수정 |
| `recommend_opportunities` | `chiron:recommendations:read` | 본인의 프로필과 경험을 이용해 공고 적합도와 이유 산출 |
| `get_application_status` | `chiron:applications:read` | 해당 공고에 대한 본인의 지원 상태, 일정, 검토 초안 조회 |
| `prepare_application` | `chiron:applications:write` | 선택한 본인 경험과 공고를 이용해 검토할 초안 작성, 저장 |

원격 `get_profile` 쿼리는 프로필 행만 읽습니다. 기존 로컬 stdio 응답의 경험 목록은 호환성을 위해 유지합니다. 신청 상태 조회와 초안 작성은 신청자의 자료를 읽는 권한을 포함하므로 도구 단위로 동의를 받습니다. 다른 사용자의 경험 식별자를 제출해도 본인 계정의 행만 검색합니다.

## 로컬 계정 연결 및 철회

운영자는 IdP가 검증한 subject의 실제 소유자와 연결할 로컬 계정 소유자를 먼저 확인합니다. 이메일 주소나 표시 이름으로 기존 계정을 자동 연결하지 않습니다. 기존 계정 소유자의 CHIRON 토큰 파일이 필요합니다. POSIX에서는 현재 OS 사용자가 소유한 파일에만 읽기 권한을 허용하도록 설정합니다. subject는 파일 또는 표준 입력으로 받습니다.

```sh
chiron-remote-grant link \
  --data-dir "/path/to/chiron-data" \
  --issuer "https://id.example.test/tenant" \
  --resource "https://career.example.test/mcp/personal" \
  --client-id reviewed-client \
  --token-file "/path/to/owner.token" \
  --subject-file "/path/to/verified-subject.txt" \
  --scope chiron:profile:read \
  --scope chiron:experiences:read

chiron-remote-grant revoke \
  --data-dir "/path/to/chiron-data" \
  --issuer "https://id.example.test/tenant" \
  --resource "https://career.example.test/mcp/personal" \
  --client-id reviewed-client \
  --token-file "/path/to/owner.token" < "/path/to/verified-subject.txt"
```

위 URI는 예시입니다. `python -m chiron.integrations.remote_auth`도 같은 명령을 제공합니다. 같은 소유자가 다시 `link`하면 범위 전체를 새 목록으로 교체합니다. 다른 소유자가 이미 연결한 신원은 거절합니다. `revoke`와 계정 삭제는 이후 요청의 접근을 차단합니다. 기존 액세스 토큰의 만료 전에도 로컬 철회가 적용됩니다. 외부 IdP만 수행한 개별 JWT 철회는 별도 온라인 확인 없이 즉시 반영되지 않으므로, 발급자에서의 철회와 로컬 철회를 함께 운영합니다.

최초 동의 시 사용자 데이터 디렉터리에 `remote_grants.sqlite3`를 만듭니다. 발급자, 리소스, 클라이언트, subject의 지문, 로컬 계정 참조, 범위 목록을 저장합니다. 토큰, 서명 개인키, subject 원문은 저장하지 않습니다. 가입, 연결 변경은 원격에서 수행할 수 없습니다. 로컬 계정 삭제 트랜잭션에서 연결 행도 함께 지웁니다. 공개 서버를 시작하거나 준비 상태를 확인해도 개인 DB 및 동의 저장소는 생성되지 않습니다.

심사를 위해 `CHIRON_FREEZE=1`을 설정하면 원격 개인 쓰기와 운영자 연결 변경을 차단합니다. 캐시된 사용자 요청도 권한을 다시 확인합니다. 기존 로컬 stdio의 사용자 전용 동작은 유지합니다. 운영 서버를 구성할 때는 프로세스가 읽는 자료, 키 경로와 TLS 종단을 검증하고, 실제 IdP의 등록, 동의, 갱신, 철회를 별도로 시험해야 합니다.

## 개발 및 검증

`src/chiron/integrations/remote_auth.py`는 토큰 검사, 동의 범위, 운영용 로컬 CLI를 담당합니다. `mcp_server.py`는 원격 호출의 사용자와 도구를 연결합니다. `career_memory.py`는 승인된 계정으로 개인 SQL 조회를 제한합니다. 권한 DB의 스키마는 `src/chiron/migrations/remote_grants_001.sql`에 있습니다. 범위를 추가할 때 도구 등록과 권한 표, 사용자별 조회 테스트를 함께 변경합니다.

```sh
python -m unittest tests.test_remote_auth tests.test_mcp -v
```

MCP 프로필이 설치된 환경에서 실행합니다. 테스트는 실행마다 임시 RSA 개인키와 합성 계정 A, B, C, 운영자를 만듭니다. SDK와 ASGI 전송으로 사용자별 도구 목록, A/B 동시 쓰기, 타인 경험 수정 거절, 권한 철회, 동결, 사용자별 요청 제한, 국소 DB 생성 경계를 검사합니다. 외부 IdP, 실사용자 로그인, 공인 TLS 서비스, 외부 서비스 배포는 이 검증의 범위 밖입니다.

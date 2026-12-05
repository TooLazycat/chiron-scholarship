# 원격 MCP 인터페이스

## v0.4.0 지원서 작업의 연결 범위

Application Copilot은 v0.4.0의 로컬 CLI와 소유자가 승인한 개인 stdio에서 실행한다. 공개 MCP 도구 일곱 개로 사용자의 원본 이력서를 읽거나 파일을 첨부할 수 없다. 원격 개인 MCP에도 지원 페이지 입력과 최종 제출을 추가하지 않는다. 공개 제품과 공모전용 어댑터는 각각의 배포본에 해당하는 계약을 따른다. [로컬 서류 준비](APPLICATION-COPILOT.md)

CHIRON v0.2.2rc2의 기본 공개 HTTP 주소는 `http://127.0.0.1:8787/mcp`입니다. `create_mcp`가 로컬 stdio와 HTTP에 검색, 상세, 수집 범위, 출처 목록, 출처 상태, 근거와 변경 이력 도구를 등록합니다. HTTP 프로세스는 현재 스키마의 공개 DB를 SQLite 읽기 전용으로 엽니다. 빈 데이터 디렉터리는 운영자가 CLI로 준비합니다.

## 프로토콜과 재현

MCP Python SDK 1.30.0의 `StreamableHTTPSessionManager`가 JSON-RPC 초기화, 알림, 도구 목록, 호출 및 버전 협상을 처리합니다. CHIRON은 독립 요청과 JSON 응답을 선택합니다. 클라이언트는 `POST`에 `Content-Type: application/json`과 `Accept: application/json, text/event-stream`을 보내고 초기화 이후 협상한 `MCP-Protocol-Version`을 사용합니다. 알림 응답은 HTTP 202입니다. `Mcp-Session-Id` 발급, 재개 가능한 이벤트 스트림 및 독립 SSE 구독은 제공하지 않습니다. `GET` 또는 `DELETE`로 MCP 주소에 접근하면 405가 반환됩니다. [2025-11-25 전송 명세](https://modelcontextprotocol.io/specification/2025-11-25/basic/transports), [SDK 1.30.0](https://pypi.org/project/mcp/1.30.0/)

2026-11-28 확인 기준 MCP 공식 최신 버전은 **2026-07-28**입니다. 이 릴리스의 고정 SDK와 실제 클라이언트가 협상한 버전은 **2025-11-25**입니다. 최신 명세 전용 클라이언트와의 호환성은 미검증입니다. [공식 버전 목록](https://modelcontextprotocol.io/specification/versioning), [2026-07-28 변경 사항](https://modelcontextprotocol.io/specification/2026-07-28/changelog)

| 경로 | 동작 |
| --- | --- |
| `POST /mcp` | 인증 없이 공개 조회 7개. 쿼리 문자열은 거부합니다. |
| `POST /mcp/personal` | 운영자가 별도로 보호 리소스를 구성한 경우만 등록합니다. 각 요청의 Bearer 인증, 계정 연결, 허용된 scopes를 검사합니다. |
| `GET /.well-known/oauth-protected-resource/mcp/personal` | 보호 리소스를 활성화하면 인증 서버, 리소스와 지원 scopes를 조회할 수 있습니다. 인증 실패 시 `WWW-Authenticate`가 이 문서를 가리킵니다. |
| `GET /healthz` | 살아 있는 HTTP 프로세스는 `{"status":"alive"}`를 반환합니다. |
| `GET /readyz` | MCP lifespan이 실행 중이며 현재 공개 DB를 읽을 수 있으면 `{"status":"ready"}`와 200, 준비되지 않았으면 `{"status":"unavailable"}`와 503을 반환합니다. |

## 설치 확인

MCP 선택 의존성을 설치한 Python에서 다음 명령을 실행합니다. 예시는 공개 스냅샷을 새 로컬 경로에 명시적으로 준비합니다. 수집 중인 기존 경로를 선택할 수도 있습니다. 설치 과정은 [설치 안내](INSTALLATION.md)를 참조합니다.

```sh
chiron-core --data-dir ./chiron-http-data init-sample
chiron-remote-mcp --data-dir ./chiron-http-data
```

저장소에서는 다음 두 검사를 각각 실행할 수 있습니다. `--data-dir`을 생략하면 전용 임시 DB를 사용합니다. `--output`은 결과 JSON을 지정한 파일에 기록합니다.

```sh
python scripts/verify_remote_mcp.py --transport tcp --output remote-tcp.json
python scripts/verify_remote_mcp.py --transport asgi --output remote-asgi.json
python -m unittest tests.test_remote_mcp tests.test_remote_auth
```

TCP 검사는 임의의 loopback 포트에 Uvicorn을 띄웁니다. MCP 세션을 두 번 열어 초기화, 공개 도구 7개, 한국어 검색과 같은 공고의 재조회를 확인한 뒤 서버를 닫습니다. 소켓을 열 수 없으면 `BLOCKED`와 종료 코드 2를 반환합니다. ASGI 검사는 같은 SDK 클라이언트를 HTTPX 메모리 전송에 연결합니다. 두 검사에서 동작 실패는 종료 코드 1입니다. rc1 초기 Mac 개발 환경은 `bind`에서 `EPERM`을 반환했습니다. 이후 rc1 CI의 세 운영체제와 rc2의 M1에서 실제 소켓을 열어 공개 도구를 호출했습니다. [rc1 CI 기록](../verification/run-46162002022.md), [rc2 M1 원본](../verification/rc2/mac-device.json)

## HTTP 정책

macOS arm64의 CPython 3.14.7과 218건의 공고에서 ASGI 앱을 먼저 시작하고 SDK 클라이언트 5개를 각각 초기화했습니다. 초기화 p50/p95는 6.930/20.604ms였습니다. 각 세션에서 `get_coverage`를 호출한 뒤 한국어 검색 5회씩 총 25회를 측정한 결과는 34.995/57.128ms였습니다. 이 수치는 프로세스 기동, 실제 TCP와 TLS 시간을 포함하지 않습니다. [측정 원자료](../benchmarks/operational/http_latency_022.json), [재현 스크립트](../benchmarks/operational/http_latency.py), [실제 소켓 시도](../benchmarks/operational/remote_tcp_022.json)

| 제어 | 기본값 | 동작 |
| --- | --- | --- |
| 요청 본문 | 65,536바이트 | `Content-Length`와 실제 수신 청크 모두 검사합니다. 초과하면 413입니다. 압축 본문은 415입니다. |
| 응답 본문 | 4 MiB | 응답 전송 전에 직렬화된 크기를 검사합니다. 초과하면 503 `RESPONSE_LIMIT`입니다. 목록 도구는 쪽 크기를 줄여 재조회할 수 있습니다. |
| 요청 기한 | 15초 | 수신, 처리, 송신에 적용합니다. 응답 시작 전에는 504입니다. 도중 연결 해제는 작업 취소와 슬롯 회수를 시도합니다. 응답 헤더가 이미 송신되면 스트림을 종료합니다. |
| 동시 요청 | 8 | 단일 프로세스 내 빈 슬롯이 없으면 503 `SERVER_BUSY`와 `Retry-After`를 반환합니다. |
| 분당 요청 | 실제 연결 IP당 120, 검증된 사용자당 60 | 60초 고정 구간과 종류별 최대 1,024개 키를 사용합니다. 사용자 한도는 같은 발급자, 사용자라면 클라이언트나 IP가 달라도 공유합니다. 한도 초과는 429입니다. |

`--max-request-bytes`, `--max-response-bytes`, `--timeout-seconds`, `--concurrency`, `--requests-per-minute`, `--user-requests-per-minute`로 조정할 수 있습니다. 응답 크기 한도는 네트워크 전송량을 제한합니다. SDK가 결과를 직렬화하는 동안의 프로세스 메모리는 별도의 운영 자원 한도로 관리합니다. 개인 변경 요청에서 연결이 끊겼다면 같은 변경을 다시 보내기 전에 계정 상태와 버전을 먼저 확인합니다.

Host는 구성한 주소, 포트와 대조합니다. Origin을 보낸 클라이언트는 서버의 Origin 또는 운영자가 등록한 정확한 Origin과 일치해야 합니다. `--allow-origin https://viewer.example.org` 형식으로 브라우저를 추가할 수 있습니다. 외부 HTTP Origin 및 와일드카드는 거부합니다. 승인된 Origin의 CORS preflight는 `POST`와 `Accept`, `Content-Type`, `Authorization`, `MCP-Protocol-Version` 헤더만 허용합니다. 요청 인증은 Authorization 헤더를 사용합니다. 쿠키와 전달 인증 헤더는 SDK로 넘기지 않습니다. 데스크톱 SDK는 Origin 없이도 Host, TLS, 인증 검사를 받습니다. [MCP Origin 검증](https://modelcontextprotocol.io/specification/2025-11-25/basic/transports)

## ASGI 및 개인 경로

`chiron.integrations.remote_mcp.create_app(data_dir, settings=None, *, authorization=None, metrics=None, readiness=None)`는 Starlette ASGI 애플리케이션을 반환합니다. 호스트 서버는 lifespan을 활성화해야 합니다. 선택적인 `readiness()`가 거짓이거나 예외를 반환하면 공개 준비 상태는 503입니다. `metrics("remote_http", status=..., seconds=...)`는 동기 콜백입니다. 경로, 도구 인자, 사용자, IP, 자격증명은 이 콜백에 전달하지 않습니다. 기록만 빠르게 큐에 넣도록 구성합니다.

개인 경로에는 고정된 HTTPS 발급자와 리소스, 승인한 클라이언트 ID, 검토한 RS256 검증 키, 로컬 계정 소유자가 승인한 연결을 가진 `RemoteAuth`를 주입해야 합니다. `resource`는 `settings.public_url + "/mcp/personal"`과 일치해야 합니다. 유효한 Bearer가 없으면 401, 권한이나 계정의 승인이 부족하면 403입니다. 요청 범위의 주체를 통해 권한을 다시 검사하고 그 사용자의 도구만 표시합니다. CLI 기본 서버는 공개 경로만 제공합니다. [MCP 권한 명세](https://modelcontextprotocol.io/specification/2025-11-25/basic/authorization), [운영 절차](DEPLOYMENT.md)

지원 패키지 준비와 윤문 요청 및 제안 검토는 소유자가 지정한 개인 stdio 클라이언트에 등록한다. 원격 계정에 부여한 지원서 초안 권한은 이 세 가지 로컬 도구의 권한과 별개다. [로컬 도구와 설정](NATIVE-AI-CONNECTION.md#현재-클라이언트에서-기업별-지원-서류-요청)

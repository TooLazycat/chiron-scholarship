# CHIRON HTTP 운영 절차

v0.2.2rc2의 M1에서는 실제 loopback 소켓과 stdio에서 공개 도구를 호출했습니다. 공인 주소와 운영 TLS, 실제 OAuth 발급자, 외부 AI 클라이언트의 접속은 배포 환경에서 확인해야 합니다. [전송 계약과 실측](REMOTE-MCP.md), [플랫폼별 상태](PLATFORM-COMPATIBILITY.md)

## 데이터 준비와 기동

1. MCP 프로필을 갖춘 CHIRON 설치에서 사용할 데이터 디렉터리를 고릅니다. 상대 경로는 실행하는 작업 디렉터리를 기준으로 합니다. 서비스 계정에는 공개 SQLite 파일과 상위 폴더를 읽을 권한을 부여합니다. 수집기, 백업, 사용자 승인 관리는 별도 운영자 프로세스가 수행합니다. [설치 안내](INSTALLATION.md)
2. 예시 데이터를 사용할 때만 `chiron-core --data-dir ./chiron-http-data init-sample`을 실행합니다. 기존 아카이브를 사용하면 `chiron-core --data-dir ./chiron-http-data doctor --json`에서 스키마, SQLite 무결성, 공고, 출처 수를 확인합니다.
3. `chiron-remote-mcp --data-dir ./chiron-http-data`를 실행합니다. 기본 Uvicorn 프로세스 1개가 `127.0.0.1:8787`에만 바인딩합니다. 브라우저나 HTTP 클라이언트에서 `http://127.0.0.1:8787/healthz`와 `/readyz`를 확인하고 MCP 클라이언트로 `/mcp`를 호출합니다. Python으로 마운트할 때는 ASGI lifespan을 활성화합니다.

읽기 전용 게이트웨이는 공개 DB의 생성 또는 마이그레이션을 수행하지 않습니다. 준비 상태 503이 지속되면 데이터 경로, 서비스 계정 권한, 설치된 스키마와 SQLite 무결성을 확인합니다. `chiron-core --data-dir ./chiron-http-data ops-status`는 운영자에게 최근 수집과 큐 상태를 보여 줍니다. HTTP 헬스 응답은 해당 내부 내역을 공개하지 않습니다.

## HTTPS 구성

| 연결 방식 | 필요한 설정 | 운영자가 확인할 항목 |
| --- | --- | --- |
| 로컬 개발 | 기본 loopback과 HTTP | 호출 호스트와 포트가 설정과 일치 |
| 동일 호스트의 TLS 프록시 | loopback 바인드, `--tls-proxy`, `--public-url https://career.example.org` | 프록시에서 인증서와 TLS를 검증하고 CHIRON에 정확한 공개 Host를 전달 |
| CHIRON에서 직접 TLS 종료 | `--tls-cert`, `--tls-key`, 공개 HTTPS Origin, 외부 인터페이스에는 추가로 `--allow-network` | 인증서 체인과 실제 도메인, 키 파일 권한, 방화벽 및 공개 범위 |

`career.example.org`는 설명용 DNS 이름입니다. 실제 배포에는 제어권을 확인한 주소와 별도 승인이 필요합니다. 공개 URL에는 `/mcp` 경로를 붙이지 않습니다. TLS 프록시 경로는 동일 호스트의 loopback 연결만 받습니다. CHIRON은 `X-Forwarded-For`나 `X-Forwarded-Proto`를 신뢰하지 않으므로 프록시의 IP는 전송 계층에서 하나의 피어로 계산됩니다. 프록시에서 실제 사용자 IP별 입구 한도와 자체 연결, 헤더, 본문, 유휴 기한을 적용하고, 브라우저에는 필요한 정확한 Origin만 허용합니다. 직접 TLS는 비밀키 자체를 인수로 받지 않고 파일 경로를 받습니다.

단일 프로세스가 관리하는 동시성, 요청량 기본값은 [HTTP 정책](REMOTE-MCP.md)에 있습니다. 여러 복제본에서 공통 사용량을 제한하려면 프록시나 운영자 관리 게이트웨이에 전체 할당량이 필요합니다. 배포 시 일반 공개 조회 부하와 외부 TLS, 연결 해제, 재접속을 실제 네트워크에서 확인합니다.

## 개인 경로와 관측

공개 CLI는 개인 경로를 등록하지 않습니다. 별도 ASGI 애플리케이션에서 개인 경로를 활성화하려면 보호 리소스, 고정 발급자, 승인한 클라이언트와 검증 키, 계정 소유자의 연결, 준비된 개인 DB가 필요합니다. 사용자별 승인과 도구 scope를 실제 발급자의 합성 계정으로 먼저 확인합니다. 인증 정책의 외부 서비스 연동과 OAuth 클라이언트 등록은 배포자가 관리합니다. [개인 경로 계약](REMOTE-MCP.md)

기본 서버는 HTTP 접근 로그를 끕니다. 프로세스 상태와 응답 코드, 처리 시간을 제외한 요청 헤더, 쿼리, 본문, 내부 신원 키, Bearer, 검증 키는 수집하지 않습니다. ASGI를 직접 마운트하거나 TLS 프록시, APM을 붙일 경우에도 해당 계층에서 같은 로그 정책을 적용합니다. 교체 가능한 검증 키는 애플리케이션 설정 외부에서 관리하고 SDK 상태 재초기화를 위해 계획한 재시작 시 적용합니다.

## 정지, 동결과 복구

배포 전 `chiron-core --data-dir ./chiron-http-data ops-backup ./chiron-before-update`로 새 경로에 공개 백업을 생성합니다. 개인 데이터를 백업할 때는 운영자의 명시적 범위 설정과 보관 권한이 필요합니다. 검토 환경에서는 먼저 DB를 준비하고 `CHIRON_FREEZE=1`을 적용합니다. HTTP 공개 읽기는 유지되고 원격 개인 변경과 새 스키마 적용은 차단됩니다. [보안 정책](../SECURITY.md)

종료 신호를 보내면 Uvicorn이 진행 중 요청에 최대 30초의 정상 종료 시간을 제공하고 SDK session manager를 닫습니다. 재기동 후 `/readyz`, SDK 초기화, 근거, 이력, 재접속을 다시 확인합니다. 이전 버전으로 복구할 때는 이전 wheel 및 그 버전과 호환되는 검증 백업을 별도 경로에 준비해 확인한 뒤 트래픽을 전환합니다. 현재 DB와 복원본을 분리해 기존 아카이브를 보존합니다.

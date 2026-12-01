# PROJECT CHIRON v0.3.1 공개 알파 검증

제품 소스는 `13a8d814a75d58b34c5c038f580eb86c543a6747`이다. 2026년 12월 2일 01:32:05 KST에 MacBook Air M1에서 작업을 시작했다. 시작 시 GitHub main은 `cc2b4fd`로, rc6 제품 `5f52167`과 실장비 준비 PR #11을 포함했다. 팀원 독립 정답과 실제 사용자 DB는 열지 않았다. [릴리스 노트와 파일별 SHA-256](../../docs/RELEASE-0.3.1.md)

## 제품에서 달라진 점

rc6를 새로 설치하고 설치용 합성 공고 한 건만 두면 장학금 검색, 개인 추천 두 모드, 장학금 추가 확인 목록에 같은 예시가 각각 한 건 나타났다. 알파에서는 네 결과가 모두 0건이다. 설치 진단용 일반 검색과 원문 근거 조회에서는 예시 한 건을 확인할 수 있고, 공개 공고를 확보하지 못한 범위도 응답에 표시한다. 자격 판정 알고리즘은 rc6 방식을 유지했다. [수정 전후 입력과 결과](installer-example.json), [M01~M17 알고리즘 및 검증 대안](../../docs/modules/public-alpha-engine-audit.md)

## 품질 및 데이터

| 시험 | 대상과 원자료 |
|---|---|
| rc6 기준선 | 당시 제품을 새 환경에서 실행해 회귀, ID와 대표 URL, REST와 MCP를 검사했다. [Mac 장비](rc6-baseline-device.json), [기존 제품 업데이트](rc6-baseline-update.json), [합성 개발 자료](rc6-baseline-panels.json) |
| 알파 | 태그 대상 제품의 전체 소스 시험과 실제 설치 환경 시험을 각각 기록한다. [소스 시험](product-suite.json), [설치와 런처](prepublication-install.json), [고정 제품과 배포 파일 지문](frozen-product.json) |
| 사용자 데이터 | 공개 rc2와 공개 rc6에서 시작한 합성 개인 메모리, 버전, 권한, 복원 및 설정 보존을 대조했다. 내부 rc6에 남은 218개 ID와 URL, 218개 필드 관측과 221개 변경 이력도 따로 확인했다. [rc2 업데이트](upgrade-from-rc2.json), [rc6 업데이트](upgrade-from-rc6.json), [내부 데이터 업데이트](upgrade-from-rc6-qa.json), [선택한 클라이언트만 업데이트](single-client-update.json) |
| 실제 앱 | Mac Codex 공개 도구 호출과 앱 재시작을 확인했다. Antigravity는 설치, 다시 시작한 CLI의 등록 목록까지 확인했다. [Codex](codex.json), [Antigravity](alternative-clients.json), [9개 환경의 L3 및 L4](matrix.json) |
| 공고 수집 | 외부 Inha MCP는 장학 목록 3건, 상세 1건, Opportunity Radar는 목록 10건, 상세 1건을 제공했다. 공개 ZIP에 추가한 실제 공고는 0건이다. [외부 MCP와 공공데이터 범위](source-observations.json), [공식 게시판과 장비별 절차](../../docs/LIVE-COLLECTION.md) |
| 패키지와 보안 | 공개와 내부 패키지를 각각 두 번 빌드했다. 공개 ZIP의 파일 152개, 의존 wheel 30개의 해시와 라이선스, 개인 DB 및 비밀 패턴을 검사했다. [두 빌드 결과](distribution.json), [아카이브 검사](archive-audit.json), [의존성 공지 대조](dependency-audit.json) |

## 알고리즘과 독립 평가

기존 개발 표본 36판정에서는 적격 6명을 모두 찾았다. 별도의 신규 개발 표본 52판정에서는 규칙 결과가 30건 일치했고 적격 12명 중 3명을 찾았다. 잘못된 적격 확정은 0/40, 하이브리드 추가 개선은 0/52였다. 알파에서 사용한 모델 응답은 rc6 때의 실제 응답을 재생했다. 이번 재생에서 새로 호출한 모델은 0회다. 같은 표본의 과거 모델 단독 결과는 적격 12/12, 잘못된 적격 2/40이었다. 사람의 적격 여부를 판단하는 독립 성능은 아직 측정하지 않았다. [알파 재실행 결과와 입력 지문](development-panels.json), [엔진별 코드와 시험](module-review.json)

독립 정답은 평가 담당자가 보관한다. rc2 규칙, 알파 규칙, 모델 단독, 하이브리드에 같은 공고와 첨부 파일을 전달하고 예측 봉인 후 채점한다. 합성 자료 리허설에서는 규칙을 실행하고 모델이 필요한 두 비교군에 모의 응답을 넣어 절차만 확인했다. [실험 절차와 팀원 명령](../../benchmarks/scholarship/PUBLIC-ALPHA-INDEPENDENT.md), [리허설과 변경 감지](independent-procedure.json)

## 다른 장비에서 이어갈 일

1. Ryzen Windows에서 공식 게시판 한 곳의 DNS와 robots 확인부터 상세 저장 및 MCP 조회까지 실행한다.
2. MSI PS63 Windows에서 새 설치와 데이터 보존을 검사하고 Ubuntu VM에서 같은 제품의 Linux 전용 검사를 수행한다. 각 시스템에서 해당 Python ABI용 의존성을 받는다.
3. 평가 담당자는 입력과 채점기를 사전에 고정하고 독립 장학 공고 20건의 네 가지 예측이 봉인된 후에 정답으로 채점한다.
4. 실제 앱과 허가된 계정에서 자연어 도구 선택을 측정하고, 빌더가 공개되면 공식 규격으로 Streamable HTTP 시연을 검증한다.

[장비별 요청과 명령](../../docs/DEVICE-VERIFICATION.md), [팀 내부 키트의 무결성](device-kit.json), [장기 로드맵](../../ROADMAP.md)

## GitHub 통합과 배포

[PR #12](https://github.com/jhchoi0309/Project-CHIRON/pull/12)가 1차 검증 커밋 `9915c43`을 main `10c349a`에 통합했다. 제품 커밋 `13a8d81`로 만든 알파는 2026년 12월 2일 01:51:12 KST에 공개됐다. GitHub의 새 태그는 그 제품 커밋을 가리킨다. 기존 rc2 태그는 `3a542a6`에 남아 있다. 공개용 열 개 파일의 이름, 크기, SHA-256을 초안과 공개 상태에서 확인했다. [제품 및 검사 커밋의 품질 게이트](prepublication-integration.json), [GitHub 게시 기록](github-publication.json), [다운로드 페이지](https://github.com/jhchoi0309/Project-CHIRON/releases/tag/v0.3.1)

공개 설치 ZIP은 9,577,386바이트다. 게시 후 열 개 파일 전체를 새로 내려받아 GitHub가 보고한 해시, 보관한 두 빌드와 대조했다. 설치 ZIP의 내부 파일 152개도 일치했다. [다운로드 파일, 바이트, 해시와 공개 주소](postpublication-distribution.json)

제품 태그에서 실행한 설치 관리자가 같은 ZIP을 다시 내려받아 새 환경에 설치하는 데 9.444초가 걸렸다. 이는 다운로드 시간을 제외한 한 번의 측정이다. 두 스킬을 등록하고 로컬 진단을 통과했다. 다시 설치해도 설정이 동일했고 재시작한 Codex 프로세스가 한글 공고 검색, 상세, 근거에서 같은 합성 공고 ID를 읽었다. [공식 다운로드 경로 확인](published-downloads.json), [새 설치와 재시작](published-install.json)

공개 rc2에서 게시한 v0.3.1로 기존 Codex 연결 하나만 업데이트하는 데 11.249초가 걸렸다. 기존 설정이 바이트 단위로 같았고 스킬 두 개, MCP 일곱 도구와 재접속을 확인했다. 별도 합성 개인 DB를 둔 업데이트는 11.324초가 걸렸고 설치 수명주기 31/31, 개인 기록과 권한 8/8 검사를 통과했다. [게시본으로 재실행한 업데이트](published-update.json)

## 문서와 구조도

기존 main과 비교한 Markdown 변경 수, 저장소 전체의 내부 링크, 설치 명령 예시와 구문 검사를 별도 파일로 남겼다. Mac에 PowerShell이 없어 해당 예시의 구문 검사는 Windows 실기로 넘겼다. [문서 검사 범위](documentation.json), [Mermaid 원본](../../docs/architecture/system.mmd), [SVG](../../docs/architecture/system.svg), [고해상도 PNG](../../docs/architecture/system.png)

## 저장소 링크로 시작한 독립 설치

사전 프로젝트 설명 없이 저장소 링크와 한국어 요청 한 문장을 받은 에이전트가 01:51:51부터 01:56:23 KST까지 4분 32초 만에 설치를 마쳤다. 기본 Python 3.15 대신 동봉 wheel을 쓸 수 있는 CPython 3.14.7을 골랐다. 이 익명 환경에서 Python의 TLS 인증서 검증은 실패했다. 시스템 인증서를 검증하는 curl로 공개 파일을 받고 태그의 검증기로 내부 152개 파일과 해시를 확인했다. Codex에서 두 스킬이 활성화됐고, 앱을 다시 시작해 공개 도구 7종을 총 14회 호출했다. 모델의 자연어 도구 선택은 시험하지 않았다. [독립 설치 원본](blind-install.json), [설치 문제 해결](../../docs/TROUBLESHOOTING.md)

게시 후 검증 커밋은 `14b3144`다. 이 커밋에서 통합 시험 556개 중 554개가 통과하고 다른 OS 전용 2개를 생략했다. 제품과 검증 자료의 원격 병합 결과는 [PR #13](https://github.com/jhchoi0309/Project-CHIRON/pull/13)에서 확인할 수 있다.

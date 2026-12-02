# v0.3.3 복원 기록

2026년 12월 2일, Mac 문서 폴더의 `Project CHIRON/checkpoints/intelligence-033/CHIRON-v0.3.3-4a309ec.bundle`에 원본 5,091,857바이트를 저장했다. 저장한 파일의 SHA-256은 `7198575d737baad5757d275bdad42d8d44b8e7993685a6e0d323b2d95baed396`이다. 같은 이름의 임시 사본은 `0fdbf3f`에서 끝나고 해시도 달라 복원에 사용하지 않았다.

저장한 번들을 새 저장소로 복제했다. `git bundle verify`에서 완전한 이력을 확인했고 `git fsck --full --strict`를 통과했다. `git merge-base --is-ancestor`로 두 구간을 각각 검사했다.

| 용도 | Git 커밋 |
|---|---|
| 0.3.2 제품 | `7a23d3e95772a2e22136f342083484d20dd66a17` |
| 0.3.2 검증 | `951d887eadee9b90a6a8ff8401e2c6f641de1a65` |
| 0.3.3 복원 | `4a309ec02f716b93a61a86dbe97a0361c30fe9fb` |

## 복원 시점에서 확인한 항목

- macOS arm64, CPython 3.14.7에서 [전체 개발 회귀](baseline-dev.json) 653개 중 651개 통과. Linux 확장 속성과 Windows DACL은 해당 플랫폼에서 실행해야 한다.
- [설치 검증](baseline-package.json)에서 두 번 빌드한 wheel과 ZIP의 바이트가 일치했다. 별도 환경에 오프라인 설치하고 0.3.1과 0.3.2에서 업그레이드했다. 합성 데이터를 채운 0.3.2의 기존 행, 승인된 초안과 개인 DB가 보존됐다.
- [권한 검증](baseline-permissions.json)에서 소유자, 읽기 전용 권한, 철회된 키, 다른 계정의 격리를 대조했다. [프로세스 내부 HTTP](baseline-asgi.json)는 통과했다. [실제 TCP](baseline-tcp.json)는 로컬 포트 바인딩에서 운영체제가 EPERM을 반환했다.
- 기존 문서 150개와 내부 링크 1,634개를 검사했다. PowerShell 예제 14개는 실행기 부재로 구문 검사를 생략했다. 원격 기준 이후 중간 커밋을 포함한 신규 Git blob 270개에서 저장소가 검사하는 민감정보 패턴은 발견되지 않았다.
- 고정한 Ruff 0.16.10에서 린트 2건, 포맷 불일치 13개 파일을 재현했다. 작업 브랜치에서 수정하고, PR 통합 명령에도 포맷 검사를 추가했다. 이전 배포 소스와 측정 JSON은 각 커밋에서 확인할 수 있다.

GitHub에서 읽은 [복원 당시 원격 main](https://github.com/jhchoi0309/Project-CHIRON/commit/966489024e0f5d098838cb825de0829ece8d6045)과 비교하면 복원한 커밋은 12개 앞서고 뒤처진 커밋은 없다. 확인 당시 열린 PR은 0개였다. 일반 Git 전송에서는 github.com의 DNS 해석이 실패했다.

## 통합 제품 검증

`508712a`에서 [전체 로컬 게이트](gate-508712a.json)와 [재현 빌드 및 설치](package-508712a.json)를 통과했다. 검사한 후속 제품의 커밋은 `e30de5397edc4e880916cae0d1213fd9db4a34a2`이고 Git 트리는 `aa201c63302845716c2fb217f0d719f72f277903`이다. 다음 표는 같은 Mac에서 이 커밋을 검사한 결과다.

| 검사 | 결과 |
|---|---|
| 전체 Ruff와 개발 회귀 | Ruff 0.16.10 린트 및 포맷 통과. CPython 3.14.7에서 666개 중 664개 통과, Windows DACL과 Linux 확장 속성 2개 생략. [게이트 결과](integrated/integration.json) |
| 선택 의존성이 없는 설치 | CPython 3.12에서 666개 중 623개 통과. 선택 의존성 또는 해당 OS가 필요한 43개 생략. 예기치 않은 생략은 0개. [코어 회귀](integrated/core.json) |
| 민감정보와 Git | 원격 기준 이후 신규 blob 393개, 현재 트리 1,098개 경로와 고유 blob 1,085개에서 저장소 검사 패턴에 해당하는 항목 0건. Git 무결성 검사 통과. [전체 트리 검사](integrated/head-scan.json) |
| 문서 | 문서 159개, 내부 링크 1,715개 통과. PowerShell 예제 14개 구문 검사와 외부 링크 접속 확인은 미실행. [문서 집계](integrated/integration.json) |
| 패키징 및 데이터 이전 | 두 번 만든 wheel과 ZIP이 각각 바이트 단위로 일치했다. 공개 ZIP 168개 항목과 포함된 wheel, 오프라인 설치, 0.3.1 및 0.3.2에서의 업그레이드, 개인 DB와 승인한 초안 보존을 확인했다. [설치 기록과 파일 해시](integrated/package.json) |
| 전송 | [프로세스 내부 HTTP](integrated/asgi.json)는 클라이언트 2개, 조회 도구 7개, 고유 공고 218건을 확인했다. [TCP](integrated/tcp.json)는 포트 바인딩에서 EPERM을 반환했다. |

피드 오류의 기술 후보 분류, 고정 표본에서의 파서 비교와 거절한 출처의 재발견 방지는 [기술 검토 기록](../technology/routing-smoke/README.md)에 있다. 검토한 defusedxml 0.7.1에서 성능 개선이 관측되지 않아 기존 파서를 유지했다.

## 체크포인트 재검증

`CHIRON-v0.3.3-0310085.bundle`을 별도 저장소에 복원해 `7a23d3e → 951d887 → 4a309ec → 508712a → e30de53 → 0310085` 순서와 Git 객체 무결성을 확인했다. 번들의 SHA-256은 `7060caab08c5edc376539432cb340354a79d1436957b9d648d303475cc728e36`이다. [복원 기록](checkpoint-0310085/restore.json)

복원한 커밋에서 Ruff 0.16.10 린트와 포맷 검사를 통과했다. Mac 개발 회귀 666개 중 664개가 통과했고 Windows DACL과 Linux 확장 속성 시험 2개는 생략했다. 문서 160개와 내부 링크 1,731개를 검사했다. 원격 기준 `9664890` 이후 신규 blob 407개와 복원한 트리의 1,110개 경로에서 검사 대상 민감정보가 검출된 항목은 0건이었다. [전체 게이트](checkpoint-0310085/integration.json), [문서 인벤토리](checkpoint-0310085/documents.json), [현재 트리 검사](checkpoint-0310085/head-scan.json)

두 번 빌드한 wheel과 ZIP은 각각 바이트 단위로 일치했다. 오프라인 설치와 0.3.1 및 0.3.2에서의 업그레이드를 실행해 합성 데이터와 승인된 초안의 보존을 확인했다. [패키지 해시와 설치 결과](checkpoint-0310085/package.json)

## GitHub 병합과 원본 이력 복원

[PR #17](https://github.com/jhchoi0309/Project-CHIRON/pull/17)의 병합 커밋 `ea25946`에는 [PR #16](https://github.com/jhchoi0309/Project-CHIRON/pull/16)의 코드 검토본 `503ede72`과 세 번들이 들어 있다. 검토본의 파일 트리는 문서를 갱신한 원본 `94fcca7`과 같다. 원본 46개 커밋의 부모 관계는 [최신 번들](../../../checkpoints/v0.3.3/README.md#복원)에서 복원할 수 있다.

GitHub에서 내려받은 세 번들의 SHA-256이 각각 저장한 원본과 일치했다. 다운로드한 최초 번들을 별도 저장소에 복원해 `7a23d3e`, `951d887`, `4a309ec`와 Git 객체 무결성을 확인했다. 원본 `94fcca7`의 Mac 회귀는 666개 중 664개 통과, 운영체제 전용 2개 생략이었다. [번들별 SHA-256](../../../checkpoints/v0.3.3/SHA256SUMS.txt), [최종 품질 검사](../../../checkpoints/v0.3.3/integration-94fcca7.json), [최신 번들 복원 결과](../../../checkpoints/v0.3.3/restore-94fcca7.json)

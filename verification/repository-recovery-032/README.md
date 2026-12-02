# v0.3.2rc1 저장소 복구

2026년 12월 2일 기존 Git 작업 사본과 원래 bundle을 보존하고 별도 저장소를 만들었다. 복구 당시 원격 main의 커밋 `a757a39` 및 공개 태그를 먼저 가져온 뒤 새 개발 커밋이 없는 것을 확인했다. `CHIRON-prebuilder-153916f.bundle`에서 다섯 커밋을 복구하고 `git fsck --full --strict`와 제품 및 체크포인트 트리 대조를 통과했다. [bundle SHA-256, 선행 커밋과 트리](restoration.json)

| 대상 | 확인한 결과 |
|---|---|
| 공개 v0.3.1 | GitHub 태그 객체 `f322c98`이 기존 제품 `13a8d81`을 가리킨다. |
| 0.3.2rc1 제품 | `4766e26`. 보관한 ZIP과 wheel의 바이트 수 및 SHA-256이 제품 설치 검증 기록과 일치했다. [패키지 검증](../prebuilder-oss/package/receipt.json) |
| 개발 체크포인트 | `153916f`. 별도 저장소에서 Mac 전체 회귀 593개 중 591개 통과, OS 전용 2개 생략, 실패 0개. 문서 131개, 내부 링크 1,430개, 새 Git blob 165개를 검사했다. [게이트 원본](checkpoint-gate.json) |
| 외부 기술 | 9개 후보와 각 배포판의 라이선스, 버전, 파일 지문 및 실험 상태는 고정한 원본에 있다. [후보 목록](../prebuilder-oss/catalog/README.md), [실물 대조 12건](../prebuilder-oss/catalog/local-artifacts.json) |
| 원격 상태 | 복구 시점의 GitHub main은 `a757a39`다. 원격 개발 브랜치와 열린 PR은 확인되지 않았다. [GitHub 관측 기록](remote.json) |

## 설치 환경과 자료 보존

M1의 별도 CPython 3.14.7 환경 두 곳에 보관한 v0.3.1과 0.3.2rc1을 각각 오프라인으로 설치했다. 두 환경에서 `pip check`가 통과했다. pip와 제품을 포함해 설치한 배포판은 각각 32개였고 CHIRON 자체의 버전만 달랐다. 합성 계정으로 공고, 프로필, 확인 경험, 작업 상태가 이전된 것을 확인했다. 공개 DB 스키마는 7에서 8로 이동했고 개인 DB는 3을 유지했다. 기존 읽기 전용 권한은 쓰기를 거절했고 다른 계정은 개인 자료를 조회할 수 없었다. [실제 설치 목록 및 버전 차이](installed-comparison.json)

## 전송과 인증 진단

기본 Git 환경의 fetch와 push 대상은 같은 공식 HTTPS 주소다. 시스템 DNS가 `github.com`과 `api.github.com`을 해석하지 못했고 `git ls-remote`는 종료 코드 128을 반환했다. TCP 연결, TLS 협상, Git 서버 인증은 이 경로에서 시험할 수 없었다. GitHub CLI에 활성 계정 설정은 있다. 네트워크가 막힌 상태에서 표시된 인증 오류만으로 기존 토큰의 만료 여부를 확정할 수 없다.

별도 GitHub 연결로 읽은 저장소의 계정 권한은 `push=true`, `admin=true`였다. 이미 공개된 파일과 같은 blob의 쓰기 요청은 `403 Resource not accessible by integration`으로 거부됐다. 어느 설치 권한이나 정책이 거부했는지는 응답에 없다. GitHub가 명시한 해당 API의 저장소 권한은 Contents 쓰기다. [GitHub API 명세](https://docs.github.com/en/rest/git/blobs#create-a-blob)

당시 정리한 전송 복구 절차는 다음과 같다. 공식 Git HTTPS와 GitHub CLI를 이용할 수 있으면 저장소의 통합 게이트로 같은 이력을 push하고 PR을 병합할 수 있다. 우선 `git ls-remote origin refs/heads/main`으로 전송을, `gh api --hostname github.com user --silent`로 인증을 확인한다. 인증 요청에 401이 돌아온 경우에만 계정 소유자가 `gh auth login --hostname github.com --web`으로 로그인한다. 원격 main이 새 커밋을 받았다면 그 이력을 포함한 뒤 전체 게이트를 다시 실행한다. [통합과 병합 검증 절차](../../CONTRIBUTING.md)

이후 [PR #15](https://github.com/jhchoi0309/Project-CHIRON/pull/15)에서 복구한 개발 이력을 main에 병합했다. 후속 v0.3.2와 v0.3.3의 원본 커밋은 [보존 번들](../../checkpoints/v0.3.3/README.md)에서 확인할 수 있다.

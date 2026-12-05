# v0.4.1rc2 배포 파일 검증

제품 커밋은 `f0e4316eaa57af48cae036535847cb187d0e6f5b`, Git 트리는 `ecc904dda54dd17b5855d6a5b54065e68e53c776`이다. PR #32에서 복구한 원본과 운영체제별 수정이 이 커밋의 부모 `2249c99`에 들어 있다. rc2는 GitHub Release나 태그로 게시하지 않았다. 설치 키트는 별도로 보관하며 일반 설치 채널은 v0.4.0을 사용한다. [제품 소스](https://github.com/jhchoi0309/Project-CHIRON/commit/f0e4316eaa57af48cae036535847cb187d0e6f5b), [후보 설치 안내](../../docs/RELEASE-0.4.1rc2.md)

## 패키지 지문

같은 제품을 새 저장소 두 곳에서 빌드했다. 설치 ZIP, Python wheel, 클라이언트 및 설치 스킬 묶음 7개, 소스 ZIP, SBOM 3개, `identity.json`, `SHA256SUMS`가 각각 바이트 단위로 일치했다. 합계는 15개다. 설치 ZIP에는 합성 공고 1건과 macOS arm64 CPython 3.14용 오프라인 의존성이 들어 있다. [15개 파일의 지문](build.json), [실물 파일과 영수증의 무결성 대조](integrity.json), [빌드 절차와 입력](BUILD.md)

| 파일 | SHA-256 |
| --- | --- |
| `project-chiron-v0.4.1rc2.zip` | `f7840acb64c7bc6b9e3899d1b38ce24d8b367652fa0b60eff2361c88ae02ce49` |
| `project_chiron-0.4.1rc2-py3-none-any.whl` | `36ba8b3b33f8b184a42b5e44f9f4a2cc5afeaeecf4c9afb1b956f1a7bf2a6b2b` |
| `project-chiron-0.4.1rc2-source.zip` | `eaeee8179c087a492c645e9a3157026eda3a3fbde37f0e97d9ba8377909ec94b` |
| `SHA256SUMS` | `e4dcb54c97fb84cd188ec36969a0b8b2c6d58169141aa324c9fbd0804c6d170e` |

## 제품 회귀와 설치 시험

제품 소스를 대상으로 한 macOS 회귀 검사에서는 846건 중 843건이 통과했다. Linux 확장 속성 1건과 Windows DACL 2건은 해당 운영체제 전용이라 생략했다. 실패와 예상 밖의 생략은 0건이었다. [제품 검사 원본](product-gate.json)

로컬 Mac arm64, CPython 3.14.7에서 위 ZIP의 매니페스트 파일 204개를 검증했다. 격리된 사용자 폴더에서 후보 새 설치, v0.4.0 설치, 후보로 업데이트, 복원 후 v0.4.0 실행을 차례로 확인했다. 네 단계마다 공개 stdio 도구 7개를 호출했으며 ‘장학’ 검색 결과가 재연결 후에도 같았다. [로컬 macOS 설치 결과](local-macos.json)

### 운영체제별 동일 ZIP 시험

GitHub Actions 실행 47499962123에서 한 번 업로드한 설치 ZIP을 세 운영체제가 각각 받아 검증했다. 세 곳 모두 제품 커밋과 ZIP 지문이 일치했고 네 설치 단계에서 공개 stdio 도구 7개 호출, 두 세션의 재연결, 같은 합성 공고의 ‘장학’ 검색을 확인했다. 세 환경 모두 Python 3.14.10과 MCP 프로토콜 `2025-11-25`를 사용했다. [공통 ZIP 검증](canonical.json), [실행별 작업과 원본 로그](https://github.com/jhchoi0309/Project-CHIRON/actions/runs/47499962123)

| 네이티브 환경 | 의존성 준비 | 설치 및 복원 | 의존성 지문 |
| --- | --- | --- | --- |
| macOS 15 arm64 | ZIP에 동봉한 wheel 30개 | [통과](native-macos.json) | [Mac 잠금 목록](wheelhouse-macos.json) |
| Windows Server 2025 x64 | Windows용 wheel 31개를 별도 준비 | [통과](native-windows.json) | [Windows 잠금 목록](wheelhouse-windows.json) |
| Ubuntu 24.04 x64 | Linux용 wheel 30개를 별도 준비 | [통과](native-linux.json) | [Linux 잠금 목록](wheelhouse-linux.json) |

### 개인 자료와 복원

로컬 Mac과 세 네이티브 환경에서 설치 프로그램이 기존 개인 DB 파일을 그대로 두었는지 확인한 뒤 스키마 7을 9로 명시적으로 이전했다. 기존 개인 테이블 17개의 정의와 행, 파일 및 폴더 5곳의 접근 권한, 키 파일 3개가 보존됐다. Windows에서는 DACL을, macOS와 Linux에서는 POSIX 권한을 비교했다. 기존 쓰기 클라이언트에서는 소유자가 승인한 뒤 자격 도구 5개를 쓸 수 있었고, 추가 승인 없는 읽기 클라이언트에서는 0개였다. 이전 후 v0.4.0으로 바로 되돌리는 요청은 거부됐다. 이전 직전 백업을 빈 폴더에 복원한 뒤 v0.4.0에서 이전 테이블과 행, 클라이언트 등록, 합성 지원서 상태와 포트폴리오 원본 지문을 확인했다. [설치와 권한을 확인하는 코드](lifecycle.py), [로컬 관측값](local-macos.json)

합성 지원 파일 8개를 백업 후 원래 버전에서 다시 읽은 시험은 rc1 원본 `8d0470f`의 Mac 기록이다. rc2 설치 시험은 같은 8개 문서를 생성하거나 다시 열지 않았다. 실제 클라이언트 앱 화면에서의 사용자 승인과 모델의 도구 선택은 별도 검증이 필요하다. [rc1의 8개 파일 복원 기록](../final-041/package/lifecycle.json)

## 재현과 이전 결과

검증 코드 커밋 `bc240a4edcd4fe151867c05748bfd7929af2c1da`에서 [빌드 절차](BUILD.md)를 실행한다. Git에서 원본을 별도 폴더로 복원하려면 기존 저장소에서 `git worktree add --detach ../chiron-041rc2-product f0e4316eaa57af48cae036535847cb187d0e6f5b`를 실행한다. `git -C ../chiron-041rc2-product rev-parse 'HEAD^{tree}'`의 출력은 위 제품 트리와 같아야 한다. 제품을 빌드할 때에는 검증 코드가 있는 저장소에서 위의 전체 제품 SHA를 지정한다. 설치 시험에는 원래 v0.4.0 ZIP, 검증할 rc2 ZIP과 현재 운영체제의 MCP wheel 및 잠금 파일을 준비한다. 위 표의 잠금 목록에서 운영체제와 Python 버전을 맞춘 뒤 아래 대문자 경로와 지문을 실제 값으로 바꾼다. 결과는 별도 JSON 파일에 기록한다.

```sh
python verification/distribution-041rc2/lifecycle.py --baseline V040_ZIP --candidate RC2_ZIP --sha256 f7840acb64c7bc6b9e3899d1b38ce24d8b367652fa0b60eff2361c88ae02ce49 --commit f0e4316eaa57af48cae036535847cb187d0e6f5b --wheelhouse NATIVE_WHEELS --lock-sha256 LOCK_SHA256 --output RESULT.json
```

rc1 원본 `8d0470f`의 설치 ZIP 지문은 `78b92695afa7476e1684dc211cfb0e64aba9017d1ba678896f702551ae1c5fc9`다. 최초 Windows 전체 검사에서는 실패 4건과 오류 11건을 기록했다. 복구 후 `cb2eaf9`에서 macOS 15, Windows Server 2025, Ubuntu 24.04의 core와 개발 의존성 시험, HTTP 소켓, Ruff 및 관리형 설치를 포함한 7단계가 모두 통과했다. 이 세 운영체제의 전체 회귀는 해당 복구 소스에서 실행했다. [원래 실패와 중간 결과](../final-041/README.md), [복구 소스 운영체제별 7단계](https://github.com/jhchoi0309/Project-CHIRON/actions/runs/47497787892)

개발 공고 10건에서 판정 일치 44/70, 유보 65/70, 정형 조건 회수 27/37, 마감 탐지 8/10, 의미 검증 채택 0/5를 관측했다. 별도 공식 공고 9건은 전체 본문 6/9, 발췌 7/9에서 접수 상태가 일치했고, 접수 중 또는 예정 5건의 마감 오판은 0건이었다. 앞서 제품 `6955a42`를 동결한 뒤 사전등록한 같은 게시 양식의 공고 2건에서는 각각 2/2, 마감 오판 0/2였다. rc2를 패키징하면서 공고를 재채점하거나 모델을 다시 호출하지 않았다. 실제 지원자의 자격 판정 정확도와 독립 조건부 자격 성능은 미측정이다. [개발 공고 9건](../final-041/generalization/README.md), [동결 후 공고 2건](../final-041/prospective/README.md), [의미 검증 결과와 한계](../final-041/README.md)

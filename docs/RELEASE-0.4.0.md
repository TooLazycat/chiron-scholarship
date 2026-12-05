# v0.4.0 Public Alpha

공통 포트폴리오에서 사용자가 확인한 사실을 골라 기업별 이력서, 자기소개서, 경험 및 직무기술서, 포트폴리오를 PDF와 DOCX로 만드는 로컬 제품이다. 공식 공고 URL이나 공고문을 승인된 개인 클라이언트에 주면 지원 자격, 생성 파일과 검토 화면을 확인할 수 있다. 사용자 동의, 실제 사이트 입력과 최종 제출은 사용자가 맡는다. [지원 준비 안내](https://github.com/jhchoi0309/Project-CHIRON/blob/main/docs/APPLICATION-COPILOT.md)

공개 태그가 가리키는 제품 커밋은 `2d0d301e5824c28f29a71bdca9a28aa5c5d37fca`이다. 설치 ZIP의 SHA-256은 `48afe7629ca176fc3a0d6c5fd8c0f2b2ce9f0de3b0a54864bb0b95e9a56b75b4`다. 같은 공식 공고 본문을 사용한 비교에서 회사와 직무를 모두 확인한 파일은 RC1 0/8, v0.4.0 8/8이었다. 팀의 개발 공고 70개 판정은 RC1과 같았고 정형 조건 회수는 16/37에서 22/37로 늘었다. [공식 공고 시험](https://github.com/jhchoi0309/Project-CHIRON/tree/77006cbc37b6302b40cf3111bc9eaef018da322e/verification/copilot-040/final-client), [자격 및 보완 추론 결과](https://github.com/jhchoi0309/Project-CHIRON/tree/77006cbc37b6302b40cf3111bc9eaef018da322e/verification/copilot-040/final-eligibility)

## 설치본 선택

2026년 12월 5일 12시 52분(KST)에 GitHub 사전 릴리스를 게시했다. 첨부 16개는 설치 ZIP, Python wheel, 소스 ZIP, 클라이언트 패키지 7개, SBOM 3개와 검증 목록 3개다. `SHA256SUMS`는 동결한 빌드 디렉터리, `SHA256SUMS.github`는 GitHub에서 받은 파일명을 기준으로 한다. 파일 크기와 SHA-256은 `checksums.json`에서도 확인할 수 있다. 일반 설치에는 `project-chiron-v0.4.0.zip`을 선택한다. 내려받은 파일의 SHA-256을 확인하고 ZIP 안의 제품 커밋을 태그와 대조한다. [GitHub 릴리스와 다운로드](https://github.com/jhchoi0309/Project-CHIRON/releases/tag/v0.4.0), [설치 안내](INSTALLATION.md), [v0.3.3에서 업데이트](UPDATE-AND-UNINSTALL.md)

배포 파일은 제품 커밋 `2d0d301`에서 검증한 바이트로 고정했다. 당시 소스와 설치 스킬에는 게시 전 안내 및 이전 기본 태그가 남아 있다. 고정 태그 체크아웃에서는 `python scripts/fetch_release.py --tag v0.4.0 --output-dir ./chiron-download`를 사용한다. 이후의 설치 채널 및 검증 기록은 저장소의 `main`에서 관리한다.

서류를 출력하려면 전용 가상환경에 wheel과 `application-documents`를 설치한다. 로컬 AI 연결에는 `mcp`도 필요하다. Python 3.12 이상과 한글 글꼴을 준비한 뒤 설치 ZIP을 푼 `project-chiron` 폴더에서 실행한다. 아래 예는 패키지 저장소에서 추가 의존성을 내려받는다.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install './dist/project_chiron-0.4.0-py3-none-any.whl[mcp,application-documents]'
.venv/bin/python -m chiron --version
```

Windows PowerShell에서는 다음과 같이 실행한다.

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install '.\dist\project_chiron-0.4.0-py3-none-any.whl[mcp,application-documents]'
.\.venv\Scripts\python.exe -m chiron --version
```

개인 클라이언트의 로컬 stdio 연결은 위 가상환경에서 실행한다. 기존 공개 연결과 구별되는 이름을 쓰고 서류 준비나 윤문에 필요한 권한만 부여한다. 같은 데이터 폴더를 사용하면 기존 포트폴리오를 이어서 쓸 수 있다. macOS arm64 CPython 3.14용 설치 ZIP에는 공개 MCP용 오프라인 의존성이 들어 있다. 서류 출력 의존성은 별도로 설치한다. [개인 연결과 권한](https://github.com/jhchoi0309/Project-CHIRON/blob/main/docs/NATIVE-AI-CONNECTION.md)

## 게시 후 검증

GitHub에서 첨부 16개를 다시 받아 대조했다. 배포 전 보존한 제품 파일 13개의 해시와 설치 ZIP 내부 파일 195개의 무결성을 확인했다. macOS arm64에서 다운로드본으로 합성 포트폴리오의 PDF와 DOCX 8개를 새로 만들고 작업을 재개했다. v0.3.3 계정은 개인 DB 스키마 3에서 7로 이관하고 권한을 대조했다. RC1 계정에서 데이터베이스 17개 표와 기존 산출물 8개를 따로 대조했다. [첨부별 해시](../verification/copilot-040/public-release/github-download.json), [신규 설치 과업](../verification/copilot-040/public-release/fresh-installed-application.json), [v0.3.3 업데이트](../verification/copilot-040/public-release/upgrade-from-v033.json), [RC1 자료 보존](../verification/copilot-040/public-release/upgrade-from-rc1.json)

공개 wheel을 Windows, Ubuntu, macOS의 GitHub 실행기에서 각각 설치했다. 세 환경 모두 v0.3.3의 기존 권한 검사 8개와 합성 지원 과업 두 건을 통과했다. 과업별로 지원자에게 제출을 남겼으며 자동 제출 이벤트는 0건이었다. [운영체제별 다운로드본 검증](../verification/copilot-040/public-release/ci-native.json)

## 검토할 항목

공고를 읽지 못하거나 필수 조건의 원문 또는 첨부가 부족할 때는 해당 조건이 미확인으로 남는다. 채용 요건과 사용자의 사실, 개인과 팀의 기여를 직접 대조한다. 문학적으로 다듬은 문장은 의미 보존을 자동 확인하기 어려울 수 있다. 사용자는 검토 화면에서 문서와 윤문 제안을 확인한 뒤 반영 여부를 정한다.

실제 사용자의 준비 시간과 수정량, 팀원이 관리하는 독립 정답의 적격 회수율은 미측정이다. 양식 입력 시험은 합성 페이지에서 진행하며, 이 제품의 공개 범위는 로컬 지원 준비와 검토까지다. [릴리스 파일과 검증 기록](https://github.com/jhchoi0309/Project-CHIRON/tree/77006cbc37b6302b40cf3111bc9eaef018da322e/verification/copilot-040/final-release)

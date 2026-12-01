# rc6 사전 릴리스 준비

2026년 12월 2일 확인한 GitHub의 공개 배포물은 `v0.3.0rc2` 사전 릴리스 한 건이다. 일반 설치와 업데이트는 이 공개본을 사용한다. rc6는 `5f521673f6cac8a7c589b3e29e54101fb37fbc8b`에 고정한 검증 후보다. 이번 작업의 결과는 로컬 업로드 준비 폴더와 검증 기록이다. [GitHub 관측 시각과 결과](../verification/rc6-validation/github-readonly.json), [공개 설치 경로](https://github.com/jhchoi0309/Project-CHIRON/releases/tag/v0.3.0rc2)

## 파일을 받을 사람과 용도

| 구분 | 공개 설치용 | 장비 검증용 QA |
|---|---|---|
| 출처와 대상 | 배포 담당자가 승인 후 공개할 `public/` | 담당자가 팀 장비로 별도 전달하는 `qa/` |
| 초기 자료 | 합성 장학금 1건 | 기존 공고 218건에 대한 ID와 URL 대조용 |
| 설치 ZIP의 SHA-256 | `97852f3d82d4cb478012ead9722793dae440085055a6bffd862988219817fb48` | `1e53af9131f7f3591df4e9f6e215c154afc623462c285fa89c1c9e169ec75bfb` |
| Python wheel의 SHA-256 | `27e4e0875c518aecd5761e97e847460ba8da05fc420704b024ef4b72380839d5` | `592c67d0a2b88b98652a79ed8c91cc8d81489e3c37d4fe6150650acab6742788` |

양쪽 ZIP의 이름은 모두 `project-chiron-v0.3.0rc6.zip`이다. wheel도 같은 이름이다. 전달할 때 상위 폴더와 SHA-256을 함께 확인한다. CHIRON wheel은 `py3-none-any`이며, 두 ZIP 안에 들어 있는 오프라인 의존성은 macOS arm64용 CPython 3.14 한 종류다. Windows와 Ubuntu에서 오프라인으로 검증하려면 **QA wheel**과 해당 장비의 Python ABI, 운영체제, CPU에 맞는 의존성을 별도로 준비한다. [장비별 실행 명령](DEVICE-VERIFICATION.md), [공개용과 QA용 파일별 SHA-256](../verification/v030rc6/distribution.json)

## 검증하고 업로드 준비 폴더 만들기

배포 담당자가 관리하는 두 원본 폴더를 같은 상위 경로 아래 `public/`과 `qa/`로 둔다. 아래 명령은 검증 도구가 있는 체크아웃에서 실행한다. 예시에서는 입력 상위 경로가 `../rc6-kits`, 새 출력 경로가 `../rc6-prerelease`다. Python 3.12 이상을 사용한다.

```sh
python -I -B scripts/stage_rc6_prerelease.py --kits ../rc6-kits --output ../rc6-prerelease
```

도구는 두 원본의 파일명, 크기, SHA-256, 제품 커밋과 ZIP 내부 파일 목록을 대조한다. 공개 ZIP 안의 152개 파일, QA ZIP 안의 780개 파일을 검사했다. QA ZIP 내부에는 배포 유형 필드가 없어 고정 QA 체크섬과 내부 파일 지문을 사용한다. 공개 ZIP은 배포 유형도 `public-synthetic`이어야 한다. 입력 지문이 다르거나 출력 경로에 기존 자료가 있으면 중단한다. 원본을 수정하지 않고, 검증이 끝나면 공개용 파일만 복사한다. [재실행 코드](../scripts/stage_rc6_prerelease.py), [동결 후보의 실물 검사 결과](../verification/rc6-validation/prerelease-staging.json)

생성되는 `assets/`에는 공개 설치 ZIP, wheel, OpenAI, Codex, Claude Code, Claude Desktop, Gemini CLI, Antigravity, 설치 스킬 패키지와 `checksums.json`이 있다. 첨부 대상은 모두 10개다. 배포 본문으로 쓸 `release-notes.md`는 `assets/` 바깥에 둔다. 체크섬 파일의 SHA-256은 `e4892e15e6726a8f2faffbf507fbcf3056787db2189061e4216283ce14968b2d`이다. [릴리스 본문 원본](../verification/rc6-validation/prerelease-notes.md), [공개 ZIP 내용 검사](../verification/v030rc6/public-release-content.json)

## 공개를 승인받은 뒤 확인할 항목

게시 승인을 받을 때는 태그 `v0.3.0rc6`, 태그가 가리킬 위 **제품 커밋**, 사전 릴리스 표시, 공개용 첨부 10개와 설치 기본값을 함께 확인한다. `scripts/fetch_release.py`는 신뢰한 checkout의 `pyproject.toml`에서 버전을 읽고 같은 이름의 태그를 요청한다. ZIP의 제품 커밋과 태그가 가리키는 커밋이 달라지면 설치 검사가 실패한다. GitHub의 검증 도구 병합 커밋과 제품 커밋은 용도가 다르다.

현재의 일반 설치 절차는 게시된 정식판을 먼저 찾고, 사전 릴리스만 있을 때에는 대상 버전과 검증 범위를 사용자에게 알린다. rc6까지 공개하면 사전 릴리스 선택지가 두 개가 된다. 계속 rc2를 기본으로 유지할 때는 일반 설치 안내를 rc2에 고정하고, rc6를 요청한 사용자에게만 rc6 태그를 전달한다. 이미 설치한 사용자의 자동 전환 여부와 게시 행위는 별개다. [버전 선택 절차](UPDATE-AND-UNINSTALL.md), [태그와 패키지 검사 코드](../scripts/fetch_release.py)

승인 후 실제로 게시했을 때에는 GitHub에서 받은 각 파일의 SHA-256을 이번 목록과 다시 대조하고 태그가 제품 커밋을 가리키는지 확인한다. 그 시점의 게시 시각, URL, 첨부 수와 새 설치 결과는 별도 검증 기록으로 남긴다.

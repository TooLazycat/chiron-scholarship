# v0.4.0 Public Alpha 출시 후보

공통 포트폴리오에서 사용자가 확인한 사실을 골라 기업별 이력서, 자기소개서, 경험 및 직무기술서, 포트폴리오를 PDF와 DOCX로 만드는 로컬 제품이다. 공식 공고 URL이나 공고문을 승인된 개인 클라이언트에 주면 지원 자격, 생성 파일과 검토 화면을 확인할 수 있다. 사용자 동의, 실제 사이트 입력과 최종 제출은 사용자가 맡는다. [지원 준비 안내](https://github.com/jhchoi0309/Project-CHIRON/blob/main/docs/APPLICATION-COPILOT.md)

검증한 제품 커밋은 `2d0d301e5824c28f29a71bdca9a28aa5c5d37fca`이다. 설치 ZIP의 SHA-256은 `48afe7629ca176fc3a0d6c5fd8c0f2b2ce9f0de3b0a54864bb0b95e9a56b75b4`다. 같은 공식 공고 본문을 사용한 비교에서 회사와 직무를 모두 확인한 파일은 RC1 0/8, 이 후보 8/8이었다. 팀의 개발 공고 70개 판정은 RC1과 같았고 정형 조건 회수는 16/37에서 22/37로 늘었다. [공식 공고 시험](https://github.com/jhchoi0309/Project-CHIRON/tree/main/verification/copilot-040/final-client), [자격 및 보완 추론 결과](https://github.com/jhchoi0309/Project-CHIRON/tree/main/verification/copilot-040/final-eligibility)

## 설치본 선택

이 후보의 패키지 버전은 `0.4.0`이다. 공개 태그와 배포 승인을 기다리는 동안 일반 업데이트는 기존 v0.3.3을 받는다. 공개 조회용 설치 ZIP과 클라이언트 패키지는 기존 설치 방식을 따른다. 검증 기록의 `SHA256SUMS`에서 해당 파일의 SHA-256을 대조한 후 설치한다. [기존 공개 알파](https://github.com/jhchoi0309/Project-CHIRON/releases/tag/v0.3.3)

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

## 검토할 항목

공고를 읽지 못하거나 필수 조건의 원문 또는 첨부가 부족할 때는 해당 조건이 미확인으로 남는다. 채용 요건과 사용자의 사실, 개인과 팀의 기여를 직접 대조한다. 문학적으로 다듬은 문장은 의미 보존을 자동 확인하기 어려울 수 있다. 사용자는 검토 화면에서 문서와 윤문 제안을 확인한 뒤 반영 여부를 정한다.

실제 사용자의 준비 시간과 수정량, 팀원이 관리하는 독립 정답의 적격 회수율은 미측정이다. 양식 입력 시험은 합성 페이지에서 진행하며, 이 제품의 공개 범위는 로컬 지원 준비와 검토까지다. [릴리스 파일과 검증 기록](https://github.com/jhchoi0309/Project-CHIRON/tree/main/verification/copilot-040/final-release)

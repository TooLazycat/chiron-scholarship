# 공통 포트폴리오에서 기업별 지원서 만들기

`0.4.0.dev0`은 개인 컴퓨터에서 실행하는 개발판이다. 같은 포트폴리오에서 직무마다 다른 경험을 골라 이력서, 자기소개서, 경험 및 직무기술서, 직무별 포트폴리오를 만든다. 현재 일반 설치와 업데이트 대상은 [v0.3.3 Public Alpha](RELEASE-0.3.3.md)다.

## 빈 데이터 폴더에서 시작하기

개발 브랜치 체크아웃과 Python 3.12 이상을 준비한다. 다음 명령은 macOS 또는 Linux의 가상환경에서만 패키지를 설치한다. 서류 출력을 쓰려면 `application-documents`, 오프라인 양식 시험에는 `application-browser`와 해당 버전의 브라우저가 필요하다. 표준 설치는 임베딩 모델과 브라우저를 내려받지 않는다.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install '.[application-documents,application-browser]'
python -m playwright install chromium
chiron-core copilot --help
```

Windows PowerShell에서는 같은 체크아웃에서 다음과 같이 준비한다.

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install ".[application-documents,application-browser]"
.\.venv\Scripts\python.exe -m playwright install chromium
.\.venv\Scripts\chiron-core.exe copilot --help
```

새 개인 작업은 Git 체크아웃과 분리한다. 아래 예시는 합성 기록용 새 폴더를 만들고, 생성된 로컬 소유자 토큰 파일의 경로만 환경변수에 지정한다. 각 명령의 JSON 응답에는 원문과 개인 데이터가 담길 수 있다. [실제 개인 저장소의 경로와 권한](LOCAL-MEMORY.md)

```sh
data="$(mktemp -d)"
chiron-core --data-dir "$data" local-init
export CHIRON_TOKEN_FILE="$data/local-owner.token"
chiron-core --data-dir "$data" copilot inventory
```

## 1. 자료를 등록하고 원문을 확인한다

`import`는 PDF, DOCX, Markdown, TXT, HWPX, XLSX를 읽는다. 자료 종류에는 이력서, 자기소개서, 직무 및 경력기술서, 포트폴리오, 보고서, 수상, 자격, 활동 기록 등이 있다. 원본 바이트와 SHA-256, 판본, 추출 위치를 개인 SQLite에 보관한다. `link`는 GitHub 같은 공개 HTTPS 주소 자체를 기록한다. 링크만으로 프로젝트 소유권이나 활동 내용을 입증할 수 없다.

```sh
chiron-core --data-dir "$data" copilot import portfolio.md --kind portfolio --source-id common
chiron-core --data-dir "$data" copilot source common
chiron-core --data-dir "$data" copilot inventory
```

자료에 ‘역할’, ‘행동’, ‘개인 성과’, ‘팀 성과’, ‘기간’처럼 의미가 분명한 항목명이 있으면 추출한 후보부터 살펴본다. 원문에 있지만 올바른 필드에 배정되지 않은 사실은 `propose`에서 해당 줄의 위치와 인용을 지정한다. `inventory`에 나온 사실 ID, 현재 버전과 인용을 확인하고 `review`한다. 아래의 `FACT_ID`와 `REVISION`은 응답에서 읽은 값으로 바꾼다.

```sh
chiron-core --data-dir "$data" copilot review FACT_ID user_confirmed --expected-version REVISION
```

역량을 짐작한 제안, 철회한 사실, 현행 원본에서 확인되지 않은 값은 작성 근거로 쓸 수 없다. 같은 경험의 수치나 활동 기간이 다르면 두 문서의 인용을 나란히 확인한다. 잘못된 후보는 `review FACT_ID revoked --expected-version REVISION`으로 철회한다. 수정한 원본을 다시 등록할 때는 같은 `--source-id`와 현재 원본의 `--expected-version`을 사용한다. 다른 지원서가 의존하는 과거 원본은 이전 판본으로 남는다.

## 2. 공고를 읽고 직무에 맞는 파일을 만든다

공개 공고를 검색해 저장된 공고 ID를 `start --opportunity-id`로 넘기거나, 사용자가 읽은 채용 공고와 지원 안내를 UTF-8 텍스트로 준비한다. 공고에서 가져온 기업명, 모집 직무, 업무, 필수 자격, 우대, 요구 역량, 채용 절차, 마감, 제출 서류와 공식 경로를 원문과 확인한다. 표제와 항목을 읽지 못하거나 공고와 양식이 충돌하면 출력에 남은 검토 사유를 살핀다.

다음 예시는 가상 기업을 위한 연습이다. 실제 공고에는 `--synthetic`을 쓰지 않는다.

```sh
chiron-core --data-dir "$data" copilot start sample-job --notice notice.txt --form-text instructions.txt --synthetic
chiron-core --data-dir "$data" copilot analyze sample-job
chiron-core --data-dir "$data" copilot select sample-job
chiron-core --data-dir "$data" copilot generate sample-job
chiron-core --data-dir "$data" copilot verify sample-job
```

자주 쓰는 준비 단계는 `copilot prepare-packet 새작업ID --notice notice.txt --form-text instructions.txt`로 함께 실행할 수 있다. 합성 공고에는 같은 명령에 `--synthetic`을 붙인다. 자료 확인과 문서 검증에서 보류한 점은 작업의 결과로 남는다.

선택 결과에는 문항별 경험과 근거가 남는다. 입력에 지원 자격이 충분히 드러나지 않으면 사용자가 공고와 증빙을 확인해야 한다. 회사 안내를 확인하고 사실에 해당하는 근거를 제시할 수 있을 때에만 `verify --eligibility-note`로 판단을 보충한다. 블라인드 규정의 수동 확인 역시 모든 출력 파일을 해당 규정과 대조한 뒤 기록한다.

생성 결과의 `packet.directory`에 서류 네 종류의 DOCX와 PDF, 파일 검사용 매니페스트가 들어간다. 같은 공고의 새 출력은 다음 버전 폴더를 사용한다. 사용자 서식은 JSON의 본문 크기, 여백, 강조색, 문단 간격이나 DOCX에서 읽은 해당 스타일을 사용한다. 회사 양식의 고정 표, 이미지와 모든 페이지 배치 재현은 별도 확인이 필요하다. 한글 PDF를 만들 때는 필요한 문자를 포함하고 PDF 삽입이 허용된 로컬 글꼴을 사용한다. 출력 후 DOCX와 PDF에서 다시 읽은 텍스트와 파일 지문을 확인한다.

## 3. 양식을 작성하고 제출 전에 멈춘다

`inspect-form`은 **로컬 HTML 파일**의 입력 항목과 스키마 지문을 보여 준다. 매핑 JSON의 키에는 HTML 필드 이름을, 값에는 확인한 사실 ID, 문항 ID, 생성 파일 또는 직접 지정한 값을 넣는다. 아래 예시는 합성 양식의 바인딩이다.

```json
{
  "display": {"value": "합성 지원자"},
  "track": {"value": "regular"},
  "essay1": {"question": "q1"},
  "essay2": {"question": "q2"},
  "resume": {"document": "resume", "format": "pdf"}
}
```

```sh
chiron-core --data-dir "$data" copilot inspect-form form.html
chiron-core --data-dir "$data" copilot fill sample-job form.html mapping.json --expected-schema SCHEMA_SHA256
chiron-core --data-dir "$data" copilot review-form sample-job form.html "$data/application-review.html"
chiron-core --data-dir "$data" copilot ready sample-job
chiron-core --data-dir "$data" copilot status sample-job
```

`SCHEMA_SHA256`에는 `inspect-form`의 `schema_sha256` 값을 넣는다. 일부 필드만 끝냈다면 `save-form`으로 로컬 매핑을 저장하고 `resume-form`에서 같은 양식의 지문을 대조한다. `review-form`은 지원자가 볼 새 로컬 HTML 파일을 만든다. 사이트 저장이나 업로드 권한을 요청하지 않는다. 실제 사이트의 네트워크 전송, CAPTCHA와 로그인, 개인정보 동의, 전자서명과 제출은 이 흐름에서 수행하지 않는다. [외부 ATS의 제공 조건](ATS-COMPATIBILITY.md)

| 상태 | 사용자가 확인할 내용 |
| --- | --- |
| `DISCOVERED`, `ELIGIBILITY_REVIEW`, `REQUIREMENTS_ANALYZED` | 공고 판본을 기록하고 자격과 문항을 조사한 상태 |
| `MATERIALS_SELECTED`, `DOCUMENTS_GENERATED` | 선택한 경험과 파일 생성 결과 |
| `VERIFICATION_REQUIRED`, `DOCUMENTS_VERIFIED` | 누락, 충돌, 분량, 금지 항목과 의존하는 사실의 현재 버전 |
| `FORM_FILLED`, `READY_FOR_USER_SUBMISSION` | 양식에 입력한 값과 첨부를 다시 읽은 결과. 합성 작업의 준비 완료는 연습 결과로 기록 |
| `SUBMITTED_CONFIRMED` | 사용자가 명시적으로 확인한 기록. 연습 과정을 실제 기업의 접수 실적으로 집계하지 않음 |

`status`는 저장된 이력과 현재 검토 사유를 함께 돌려준다. 공고를 정정하면 `update-notice`로 판본을 갱신한다. 사실 철회나 원본 변경 후에는 영향을 받은 자료의 경험 선정, 서류와 입력값을 다시 확인한다. 비합성 작업에서 로컬 모의 입력만으로 실제 사이트의 준비 완료를 확정할 수 없다. 본인이 공식 지원 페이지에 직접 작성한 뒤 모든 항목과 첨부를 모의 입력 결과와 대조했다면 `attest-form 작업ID --source-url 공식지원URL --reviewed`로 그 검토를 기록할 수 있다. CHIRON은 이때 사이트를 열거나 입력하지 않는다. 이후 `ready`로 남은 조건을 확인한 뒤, **직접 제출한 사실을 확인한 경우에만** `confirm-submission 작업ID --confirm`으로 기록한다.

## 등록부터 다시 실행할 합성 예제

전체 소스 체크아웃에 있는 [두 직무 과업](../verification/copilot-040/tasks.json)은 지원자, 기업과 공고가 모두 가상이다. 실행기는 임시 소유자와 데이터 폴더를 만들고 작업을 재개한 뒤 문항별 경험, 파일 원문과 양식 재검증 결과를 기록한다. 앞서 문서와 브라우저 선택 기능을 설치한 가상환경에서 실행한다. 결과 경로에는 아직 없는 파일을 지정한다.

```sh
python verification/copilot-040/evaluate.py --output "$data/synthetic-evaluation.json" --require-pass
```

결과에서 브라우저 실행 실패는 문서 검증과 별도로 표시된다. 사용할 수 있는 실제 브라우저 없이 `FORM_FILLED`를 재현했다고 판정할 수 없다. [실행기](../verification/copilot-040/evaluate.py), [개발 비교 자료](../BENCHMARK.md)

## 저장과 복구

원본, 확인 이력과 작업 상태는 개인 SQLite에, 출력 파일은 데이터 디렉터리의 `application-packets` 아래에 둔다. 열어 본 검토용 HTML과 별도로 복사한 파일은 사용자가 정한 위치에 있다. 로컬 내보내기는 선택된 기록을 내보낸다. 모든 원본과 지원 이력 보존에는 개인 DB를 포함한 전체 백업과 출력 파일을 같이 관리한다. 다른 경로에 복원했다면 저장된 파일 경로를 확인하고 필요한 서류를 다시 생성한다. 계정 삭제가 DB의 관련 행을 정리해도 이미 출력한 지원 파일, 별도 백업과 검토용 HTML은 해당 위치에 남는다. [백업과 복구](OPERATIONS.md), [출력과 권한](../SECURITY.md)

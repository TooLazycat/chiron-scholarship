# 공통 포트폴리오에서 기업별 지원서 만들기

v0.4.0 Public Alpha는 개인 컴퓨터에서 실행한다. 실제 사용자는 기존 데이터 폴더에 포트폴리오를 등록한 뒤 공식 채용 공고 URL을 제공한다. [개인 자료로 처음 지원 준비하기](OWNER-APPLICATION-PILOT.md) 같은 포트폴리오에서 직무마다 다른 경험을 골라 이력서, 자기소개서, 경험 및 직무기술서, 직무별 포트폴리오를 만든다. [공개판 설치 파일과 옵션](RELEASE-0.4.0.md)

## 소스 체크아웃에서 합성 양식 시험하기

실제 지원 서류를 준비할 때에는 공개 wheel의 서류 출력 옵션을 설치하고 개인 포트폴리오를 등록한다. 네 종류의 지원 서류를 생성하고 로컬에서 검토하는 데에는 브라우저 설치가 필요하지 않다. [공개 wheel 설치](RELEASE-0.4.0.md), [개인 포트폴리오로 시작하기](OWNER-APPLICATION-PILOT.md)

아래 명령은 개발자가 합성 양식 입력까지 재현할 때 사용한다. 저장소 체크아웃과 Python 3.12 이상을 준비한다. macOS 또는 Linux에서는 가상환경에 문서 출력과 양식 시험 패키지를 설치한 뒤 Chromium을 준비한다.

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

## 승인한 AI 클라이언트에 한 번에 요청하기

공통 포트폴리오의 사실을 확인한 뒤, 지원 서류 준비와 윤문을 허용한 개인 로컬 클라이언트에 공고를 제공한다. 예를 들어 “이 공고에 맞춰 이력서, 자기소개서, 경험기술서와 포트폴리오를 준비해 줘. 네 문서에서 내가 확인한 구절을 이 세션에 공유해도 돼. 윤문 제안과 원문을 비교해서 보여 줘. 파일 반영과 제출은 내가 할게”라고 요청할 수 있다. 서류 생성과 검증이 끝나면 반환된 로컬 검토 화면에서 네 종류의 파일을 열고, 윤문 제안은 검토 결과를 읽은 뒤 반영한다. 이 요청을 지원 작업이 없는 새 합성 계정에서 실행해 파일 여덟 개와 사용자 검토로 남은 제안 아홉 개를 확인했다. [개인 연결과 권한](NATIVE-AI-CONNECTION.md), [한 요청의 도구 호출과 파일 대조](../verification/copilot-040/workflow-study/end-to-end-94a33c3.json)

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

포트폴리오 등록과 사실 확인을 마쳤다면 아래 명령으로 지원을 준비한다. 같은 공고를 다시 지정하면 기존 지원 ID를 찾는다. 중단된 작업은 결과에 표시된 ID만으로 이어갈 수 있다.

```sh
chiron-core --data-dir "$data" copilot prepare --notice notice.txt --form-text instructions.txt
chiron-core --data-dir "$data" copilot prepare 지원ID
```

공식 상세 URL로 시작할 때는 `--source-url`, 저장한 공고에는 `--opportunity-id`, 합성 공고에는 `--synthetic`을 쓴다. 결과의 `documents`에 생성한 파일 경로가 있고 `review_file`에 소유자용 HTML 검토 화면이 있다. 화면에서 자격 확인 질문, 작성한 서류, 공고에 적힌 입력 및 첨부 요건을 읽을 수 있다. 내용을 바꾸지 않고 재개하면 같은 파일을 돌려준다. 근거를 철회하거나 프로필을 고치면 영향받은 서류를 새 판본으로 만든다. 공고가 정정되어 보관한 추가 안내문과 맞는지 알 수 없을 때는 사용자가 원문을 대조하도록 멈춘다.

`MATERIALS_SELECTED`에서 문서 생성 옵션이나 글꼴을 요구하면 해당 항목을 준비한 뒤 같은 ID로 재개한다. `DOCUMENTS_VERIFIED`는 서류 검증을 마친 상태다. 외부 양식의 입력, 첨부와 최종 제출은 검토 화면에서 실행되지 않는다. 기존 `copilot prepare-packet 지원ID`도 같은 흐름을 사용하며 로컬 소유자에게 종전처럼 상세 기록을 반환한다.

공고 URL만 있다면 `copilot start 지원ID --source-url 공식공고URL`로 시작한다. 저장소에 같은 공고가 있으면 저장된 판본을 사용한다. 처음 보는 주소에서는 공개 HTTPS 본문을 읽는다. 한 페이지에 여러 공고가 있거나 로그인 뒤에 본문이 있는 경우에는 사용자가 보유한 공고 문서를 사용한다. 읽지 못한 첨부가 자격 판단에 필요하면 검토 사유가 남는다. 지원 서류는 먼저 작성할 수 있다.

개인 조건은 공고에서 요구할 때 필요한 항목만 입력한다. 예를 들어 TOEIC 점수가 필요한 지원자는 로컬 JSON 파일에 `{"language_score":{"TOEIC":785}}`처럼 확인한 점수를 적을 수 있다. 아래 예시는 합성 점수다. `set-eligibility-profile`은 전체 교체이므로 계속 사용할 항목을 함께 넣는다. 기존 설정은 `eligibility-profile`에서 필드 이름과 버전으로 확인한다.

```sh
chiron-core --data-dir "$data" copilot eligibility-profile
chiron-core --data-dir "$data" copilot set-eligibility-profile declarations.json --expected-version 0 --confirm
chiron-core --data-dir "$data" copilot assess 저장된공고ID
chiron-core --data-dir "$data" recommend --mode eligibility --use-owner-context
```

국적과 장애 등록 여부는 각각 별도의 `--consent citizenship`, `--consent disability_registered`가 필요하다. 선언을 철회하려면 해당 항목을 뺀 파일로 새 버전을 저장한다. 이미 작성한 지원서는 자격을 다시 확인해야 한다. GPA, 백분위와 100점 기준 점수는 해당 척도 그대로 입력한다. [개인 저장소와 권한](LOCAL-MEMORY.md)

선택 결과에는 문항별 경험과 근거가 남는다. 자격에 관해 확인한 내용은 `verify --eligibility-note`로 기록할 수 있다. 메모를 남겨도 해결되지 않은 필수 조건은 계속 검토 대상으로 남는다. 블라인드 규정의 수동 확인은 출력 파일을 회사 규정과 대조한 뒤 기록한다.

생성 결과의 `packet.directory`에 서류 네 종류의 DOCX와 PDF, 파일 검사용 매니페스트가 들어간다. 같은 공고의 새 출력은 다음 버전 폴더를 사용한다. 사용자 서식은 JSON의 본문 크기, 여백, 강조색, 문단 간격이나 DOCX에서 읽은 해당 스타일을 사용한다. 회사 양식의 고정 표, 이미지와 모든 페이지 배치 재현은 별도 확인이 필요하다. 한글 PDF를 만들 때는 필요한 문자를 포함하고 PDF 삽입이 허용된 로컬 글꼴을 사용한다. 출력 후 DOCX와 PDF에서 다시 읽은 텍스트와 파일 지문을 확인한다.

공고 검색이나 추천에서 고른 항목은 `start --opportunity-id ID`로 연결한다. 공고의 회사와 직무를 확인할 자료가 부족하면 채용 안내와 양식 설명을 추가한다. 공고가 정정되면 해당 지원서의 자료를 다시 검토한다.

### 개발판에서 학과 추천을 받은 뒤 지원서 검토하기

저장된 공고로 시작한 지원서에서는 같은 기회의 필수 추천과 남은 준비 항목을 확인할 수 있다. 추천을 받은 뒤 해당 항목을 갱신하면 판정을 다시 확인한다. 증빙을 철회하거나 원문이 바뀌면 관련 서류는 다시 검토한다. 개인 자격 기록 조회 권한과 지원서 작성 권한은 각각 설정한다. [기록 및 공고별 재판정](QUALIFICATION-READINESS.md)

### 자격을 확인하는 동안 공고에서 준비할 항목 찾기

공고 본문을 UTF-8 텍스트로 저장한 뒤 다음 명령을 실행한다. 원본에 표시할 공식 주소를 알고 있으면 `--source-url`로 함께 기록할 수 있다.

```sh
chiron-core copilot inspect-conditions notice.txt
```

`observations`에서 인용문과 줄 번호를 읽는다. `topics`와 `qualifiers`에는 어느 구절에서 서류, 학업 성적, 예외, 선택 제출, 선발 단계 등을 찾았는지 표시한다. `review_actions`와 `scope_checks`에서 다음 확인 사항을 읽을 수 있다. 가령 1차 선발자에게만 증빙을 요구하는 줄은 서류와 선발 단계가 함께 표시된다. 복사본의 SHA-256과 원문 위치로 같은 줄을 다시 찾을 수 있다. 여러 줄에 걸친 예외와 첨부 원문은 직접 확인한다. 개인 프로필, 자격 판정과 지원서 진행 상태는 별도의 `assess` 및 지원 준비 절차에서 관리한다. [공개 개발 공고 10건의 원문 위치 검사](../verification/copilot-040/real-eligibility/source-review.md)

### 문장 표현을 다듬으려면

문서를 생성한 뒤 로컬 편집 클라이언트로 넘길 문항을 고른다. 다음 명령은 자기소개서 첫 문항의 확인된 행동, 상황, 과제와 개인 또는 팀 성과 중 실제 답변에 들어간 구절만 새 파일에 담는다. 이력서, 경험기술서, 포트폴리오는 각각 `--kind resume`, `--kind experience`, `--kind portfolio`로 고를 수 있다. 이름과 연락처 필드, 다른 문항, 전체 포트폴리오는 넘겨주지 않는다. 선택한 경험의 서술 자체에 식별 정보가 들어갈 수 있으므로 파일을 열 환경은 소유자가 정한다.

```sh
chiron-core --data-dir "$data" copilot polish-handoff sample-job "$data/polish-q1.json" --kind cover_letter --question q1
```

신뢰하는 로컬 편집 에이전트에서 `im-poet`를 선택해 해당 파일을 연다. 편집 에이전트는 문항과 근거 구절을 읽고, `proposal_template`을 복사한 뒤 `edits`에 변경한 구절의 `id`와 `text`만 넣어 `proposal.json`을 만든다. CHIRON은 자료를 외부 모델에 전송하거나 편집기를 자동 설치하지 않는다.

```sh
chiron-core --data-dir "$data" copilot apply-polish sample-job "$data/proposal.json" --confirm
chiron-core --data-dir "$data" copilot verify sample-job
```

사용자가 수정한 문구를 확인하면 CHIRON이 원문과 같은 주장인지 정해진 한국어 표현 규칙으로 대조한다. 예를 들어 ‘점검표를 사용하여 파형 표본 12건을 검토하였습니다’는 ‘점검표를 사용해 파형 표본 12건을 검토했습니다’로 바꿀 수 있다. 숫자, 기간, 인용, 부정, 개인과 팀의 기여를 바꾸거나 규칙으로 동등성을 확인할 수 없는 재서술은 반영을 보류한다. 사실 자체를 정정하려면 해당 포트폴리오의 근거부터 갱신한다. 새 버전으로 만든 문서와 답변은 다시 검증한 뒤 양식에 연결한다. [합성 자료의 실제 윤문과 결과 파일 판독](../verification/copilot-040/polish-receipt.json)

## 3. 양식을 작성하고 제출 전에 멈춘다

`inspect-form`은 **로컬 HTML 파일**의 입력 항목과 스키마 지문을 보여 준다. 매핑 JSON의 키에는 HTML 필드 이름을, 값에는 확인한 사실 ID, 문항 ID, 생성 파일 또는 직접 지정한 값을 넣는다. 아래 예시는 합성 양식의 바인딩이다.

먼저 `copilot suggest-form 지원ID form.html`을 실행하면 확인한 사실, 문항과 생성 파일에서 대응하는 항목을 찾는다. 선택지가 모호하거나 확인된 근거가 없는 항목은 직접 검토할 수 있도록 남긴다. `fill`에 매핑 파일을 생략하면 같은 제안을 사용한다. 항목을 보완할 때는 결과의 `mapping` 객체를 아래 형식으로 저장한다.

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

# 장학금 평가 입력과 정답지

미게시 v0.3.2 또는 v0.3.2rc1과 공개 알파의 비교에는 [20건 독립 평가 인계서](../../verification/032-next/independent/README.md)를 사용하세요. 공개 알파 v0.3.1의 평가 대상과 팀원별 명령은 [독립 평가 실행서](PUBLIC-ALPHA-INDEPENDENT.md)에 있습니다. 팀원 보관 장학금 20건의 정답은 채점 담당자가 관리합니다. 운영자와 정답 담당자의 실행 순서, 두 잠금 지문과 채점 분모는 [rc6 독립 평가 실행서](RC6-INDEPENDENT.md)에 있습니다. 당시 네 방법과 합성 측정값을 다시 확인할 때는 [rc4 평가 기록](RC4-INDEPENDENT.md)을 사용하세요.

## 같은 응답으로 단독 추출과 하이브리드를 비교하기

4개 합성 공고의 고정 입력, 실제 모델 응답, 증거와 명령은 [호스트 모델 실험](HOST-STUDY.md)에 있습니다. 실공고의 연락처를 제거한 원본은 체크아웃에 포함하지 않습니다.

팀원은 실제 공개 모집 공고 30건과 정답지를 만듭니다. 개발 및 오류 수정용 10건만 먼저 공유하고 독립 평가 20건의 정답은 따로 관리하세요. 독립 입력의 공식 원문은 넘겨도 됩니다. 개발에서는 정답을 읽지 않고 코드와 입력의 해시를 먼저 고정합니다. 그 뒤 팀원이 예측 파일을 받아 정답으로 채점합니다.

## 공고와 입력 구성

대학, 공공기관, 민간 및 지역재단의 공식 출처에서 신청이 있는 사업을 고릅니다. 본문형, PDF, HWPX 또는 HWP, 표와 각주, 복합 자격, 중복 수혜, 정정 자료가 평가에 들어가야 합니다. 서로 다른 발표 날짜와 접수 기간, 마감 시각, 지급 시점을 기록합니다. 실제 학생의 서류나 계정 자료는 쓰지 않습니다.

입력의 `id`, `official_url`, `title`, `body`를 공고마다 저장합니다. `content_type`을 가지며 텍스트의 기본 형식은 `text/plain`입니다. 허용된 첨부물은 `attachments`에 `filename`, `url`, `bytes_b64`로 입력합니다. `synthetic_profiles`에 재학생, 휴학생, 상하 학년, 다른 성적과 지원구간, 누락 항목 및 수혜 이력이 다른 가상 사용자를 둡니다. [예시 입력](inputs.example.json)

## 정답 검수

`gold.schema.json`의 `fields`에 예상 값과 정확한 원문 문구, 본문 위치 또는 첨부의 페이지와 표를 적습니다. 첨부를 근거로 삼았다면 `attachment`에 입력의 파일명을 넣습니다. 원문에서 해당 항목이 적용되지 않을 때만 `null`을 사용합니다. 검토가 불가능한 항목은 정답에 포함하지 말고 별도 검증 범위 기록에 남기세요. 접근 실패는 원문 조회 분모에서 유지합니다.

명시한 지원 대상과 선발 결과를 구별합니다. 예외, 기준일, 정정, 본문과 첨부 사이의 충돌을 채점 전에 합의합니다. `decisions`에는 합성 사용자 이름을 기준으로 다섯 상태 중 하나를 기록합니다. 주요 상황이 별도 프로그램이라면 공고 전체의 마감 필드와 프로그램별 필드를 각각 확인합니다. [정답 스키마](gold.schema.json), [예시 정답](gold.example.json)

## 실행

```sh
python benchmarks/scholarship/evaluate.py predict --input benchmarks/scholarship/inputs.example.json --output predictions.json
python benchmarks/scholarship/evaluate.py score --predictions predictions.json --gold benchmarks/scholarship/gold.example.json --output score.json
```

채점기는 `jsonschema`를 사용합니다. 비교 실험에는 `predict --engine-root "rc2 체크아웃"`을 추가해 같은 원문과 합성 사용자로 각 버전의 예측을 만듭니다. 예측 파일에 커밋과 입력 SHA-256이 남습니다. 채점한 결과에는 적용 가능한 공고 수, 반환한 필드 수, 일치한 값과 근거 수, 잘못된 적격 판정과 적격 누락이 기록됩니다. 본문이 입력된 시점부터 돌리는 평가이므로 수집률, 실제 모집 상태, 사용자 시간 절감과 모델 비용은 따로 측정합니다. 파일에 제시한 값이 합성인지, 개발용인지, 독립 평가인지 구분합니다.

## rc3 평가 전에 고정할 것

정답 담당자는 한 공고의 ID와 공식 URL을 한 번씩만 사용합니다. 기존 정답 형식 `chiron.scholarship-gold/1`을 그대로 씁니다. `null`은 해당 항목이 적용되지 않는 경우입니다. 원문에 정보가 있으나 첨부를 확보하지 못했거나, 원문 자체가 모호하거나, 검토 범위를 벗어났다면 그 필드를 정답에서 빼고 공고 ID, 필드명, 누락 사유를 별도 검수표에 적으세요. 각 공고의 `decisions`에 합성 사용자 전원의 판정을 적습니다. 미확인 판정과 부적격 판정은 서로 다른 정답입니다.

다음 명령은 학생의 실제 정보와 네트워크를 사용하지 않습니다. 첫 명령은 입력의 구조와 SHA-256을 출력합니다. `--gold`를 붙이는 명령은 개발 예시나 정답 담당자의 환경에서만 실행하세요.

```sh
python benchmarks/scholarship/evaluate.py validate --input benchmarks/scholarship/inputs.example.json
python benchmarks/scholarship/evaluate.py validate --input benchmarks/scholarship/inputs.example.json --gold benchmarks/scholarship/gold.example.json
```

팀원은 독립 입력 20건의 SHA-256을 정답과 함께 보관합니다. 예측자는 같은 입력, 커밋, 모델 설정과 프롬프트를 고정한 후 예측 파일만 전달합니다. 정답 담당자가 `score` 또는 `compare`에 `--input`과 `--gold-input-sha256`을 함께 지정합니다. 채점기는 원문 입력과 예측 파일, 정답 담당자가 보관한 해시를 대조하고 공고 ID, URL, 합성 사용자 목록을 확인합니다. 예측에서 사라진 공고도 채점 분모에 남습니다. 같은 ID와 URL을 가진 공고의 원문이 나중에 수정됐다면 새 입력 파일로 다시 평가하세요. 비교 결과에는 정답 파일과 채점기 파일의 해시가 남습니다.

평가 도구는 입력 파일을 한 번 읽고 그 바이트로 예측과 해시 계산을 수행합니다. 비교 실험에서도 모든 방법에 같은 입력과 정답을 사용합니다. 실행 도중 팀원이 같은 경로의 파일을 교체하면 새 파일은 다음 실행부터 쓰입니다.

## 네 방식으로 비교하기

| 방법 | 예측 입력과 실행 |
| --- | --- |
| A, rc2 | 같은 스크립트의 `predict --engine-root <rc2-checkout>`을 사용합니다. 비교 시 rc2 태그의 커밋과 엔진의 미커밋 변경 유무를 확인합니다. |
| B, 현재 규칙 | 같은 입력으로 현재 checkout에서 `predict`를 실행합니다. |
| C, 모델 단독 | 승인된 모델이 작성한 필드와 가상 사용자 판정을 파일로 받아 `predict --method llm --recording <파일>`로 재생합니다. 모델의 주장은 채점 대상이며 실제 사용자 자격으로 저장하지 않습니다. |
| D, 규칙과 모델 | 같은 입력으로 `predict --method hybrid --recording <파일>`을 실행합니다. 모델 제안은 엔진의 원문 근거 검사를 거치며, 충돌이 있으면 적격으로 확정하지 않습니다. |

기존 예측 파일의 이름을 각 방법에 맞춰 전달하세요. 아래 명령은 실제 모델 기록을 제공하지 않았으므로 C와 D를 `NOT_TESTED`로 남깁니다. 예측과 채점은 서로 다른 프로세스에서 실행합니다. 결과는 새 파일명에만 씁니다.

```sh
python benchmarks/scholarship/evaluate.py predict --input benchmarks/scholarship/development.synthetic.inputs.json --engine-root ../chiron-rc2-tag --output rc2-predictions.json
python benchmarks/scholarship/evaluate.py predict --input benchmarks/scholarship/development.synthetic.inputs.json --output rules-predictions.json
python benchmarks/scholarship/evaluate.py compare --input benchmarks/scholarship/development.synthetic.inputs.json --gold benchmarks/scholarship/development.synthetic.gold.json --rc2 rc2-predictions.json --rules rules-predictions.json --output comparison.json
```

[합성 개발 입력](development.synthetic.inputs.json)에는 공고 3건과 프로필 3개가 있습니다. [합성 정답](development.synthetic.gold.json)은 필수 조건 일부가 확인돼도 원문 전체의 자격 목록이 완전한지 알 수 없으면 `NEEDS_VERIFICATION`을 기대합니다. [이전 한 건짜리 예시](gold.example.json)도 그대로 사용할 수 있습니다. 두 예시 모두 실제 장학금 평가에서는 제외합니다.

모델 기록 파일은 `chiron.scholarship-recording/1`을 사용합니다. `input_sha256`, `model`, `prompt_sha256`, `settings`, `usage`와 공고 ID별 `records`가 필요합니다. `provenance`는 `host_model`, `provider_api`, `synthetic_response` 중 하나입니다. 각 기록에 원문의 `official_url`을 넣습니다. C는 필드별 `value`, `url`, `quote`, `locator`가 든 `fields`와 프로필별 `decisions`가 필요합니다. D의 `proposal` 형식은 [추출 계약](EXTRACTION-CONTRACT.md)을 따릅니다. 보완을 요청하지 않은 공고는 `proposal: null`로 남깁니다. [모델 단독 합성 응답 예시](recording.example.json)

모델과 파라미터, 제공한 본문 및 첨부 범위, 반복 횟수를 기록하세요. 두 모델 비교군을 함께 제공하면 모델명, 프롬프트 해시, 설정과 응답 출처가 같은지도 표시합니다. `usage`에는 실제로 측정한 `model_calls`, `input_tokens`, `output_tokens`, `cost_usd`를 적습니다. 알 수 없는 값은 `null`입니다. 재생 시간에는 이전 모델 요청에 걸린 시간이 포함되지 않습니다. 합성 응답으로 확인한 것은 처리 경로뿐입니다.

## 지표 읽기

기존 `fields`와 `eligibility`의 엄격 일치 집계를 유지합니다. 조건 제공률은 `applicable_returned / applicable`, 반환 정확도는 `correct / returned`입니다. 분모가 0이면 수치를 산출하지 않습니다. `diagnostics_rc3`는 다음 보조 집계를 제공합니다.

- AND와 OR 내부의 조건 순서와 같은 순간을 나타내는 시간대 차이를 정규화합니다. NOT의 범위, 다른 연산자와 날짜만 명시된 값은 구별합니다.
- 같은 문서와 위치에서 한 인용이 다른 인용 안에 들어가는 경우를 따로 셉니다. 원문의 의미와 조건 전체가 맞았는지는 엄격한 값과 근거 지표를 함께 봅니다.
- 복합 조건에서 같은 연산자 경로와 값을 가진 하위 조건의 개수를 셉니다. 일부 일치로 전체 조건이 맞았다고 판정하지 않습니다.
- 미확인 또는 충돌을 적격으로 안내한 횟수, 적용 대상이 아닌 필드에 값을 반환한 횟수, 미확인 판정과 누락된 판정 수를 분리합니다.
- 첨부 원본을 받은 경우 시도한 파일 수와 텍스트를 읽은 파일 수를 셉니다. 표의 조건과 각주가 맞게 연결됐는지는 필드와 근거에서 채점합니다. 수집 발견율, 실시간 상태, 사용자 작업 시간은 보관한 원문 재생에서 측정할 수 없습니다.

보완 답변을 작성할 때는 규칙 예측에 `--emit-tasks`를 추가하세요. 각 공고의 `extraction_task`에 심사할 발췌문, 항목 ID와 버전 지문이 들어갑니다. 모델에 보낼 자료는 허용된 공개 원문으로 한정하세요. 동일한 모델이 C와 D에서 서로 다른 자료를 읽었다면 추출 방식만 바꾼 실험이라고 해석할 수 없습니다.

12월 1일 [개발 예측과 비교 결과](../../verification/v030rc3/scholarship/development.synthetic.comparison.json)에서는 규칙의 엄격 일치가 1/3에서 3/3으로, 가상 사용자 판정은 8/9에서 9/9로 바뀌었습니다. 이 자료에는 정답이 적격인 학생이 없습니다. 그래서 [별도 합성 공고](recall-v1.synthetic.inputs.json)와 [보충 정답](recall-v1.synthetic.gold.json)으로 적격 기회 누락을 따로 확인했습니다. [보충 패널 첫 측정](../../verification/v030rc3/scholarship/recall-v1.synthetic.comparison.json)에서 두 버전 모두 적격 1건을 미확인으로 답했습니다. 팀원이 관리하는 독립 20건은 두 측정에 쓰지 않았습니다.

보충 패널의 실패를 보고 엔진을 수정한 뒤 같은 정답으로 다시 실행했습니다. [사후 개발 회귀](../../verification/v030rc3/scholarship/post-fix-development/recall-v1.synthetic.comparison.json)에서 세 판정 중 정답 일치는 1건에서 3건으로, 적격 누락은 1/1에서 0/1로 바뀌었습니다. 이 값은 이미 살펴본 공고 한 건에서 얻었습니다. 각 실행의 `experiment_id`, 시각과 운영체제, 엔진 및 평가 코드 지문, 모델 설정, 호출과 비용은 결과 JSON에 남깁니다. `--experiment-id`를 직접 지정하면 한 비교에 속한 예측 파일들이 같은 식별자를 사용해야 합니다.

## 인하대학교 장학 공지의 본문 재생

[공식 관측 자료](development-observations.rc3.json)에서 인하대학교 MCP로 확보한 11건을 모두 골랐습니다. 연락처를 가린 본문으로 개발 버전과 rc2를 비교했습니다. MCP 응답은 11건 모두 제목과 한 줄짜리 본문을 따로 전달했습니다. 평가 입력에는 제목 뒤에 줄바꿈 하나와 받은 본문을 넣었습니다. 원래 웹페이지의 문단과 첨부파일은 이 입력에 없습니다.

두 버전 모두 관측 자료에 마감이 있는 공고 11건 중 1건에서 마감을 돌려줬습니다. 그 한 값은 원문과 같은 시각이었습니다. 원문 정답은 KST, 예측은 UTC여서 엄격 문자열 일치는 0/1입니다. 자격을 돌려준 공고는 0/11로 반환 정확도는 계산할 수 없습니다. [개발용 원문 재생의 집계와 지문](../../verification/v030rc3/scholarship/inha-connector-development.json)

같은 형식으로 재현하려면 팀이 문서별 `id`, `official_url`, `title`, `body`를 갖춘 로컬 JSON 배열을 준비하고 `python benchmarks/scholarship/prepare_observation_replay.py --captures <local-file> --output-dir <new-local-dir>`를 실행하세요. 새 폴더에 생긴 `input.json`과 `gold.json`을 위 네 방식 비교 절차에 그대로 사용합니다. 원문과 원시 예측은 저장소 밖에 보관합니다. 같은 URL의 공고가 수정되거나 MCP의 텍스트 변환 방식이 바뀌면 입력 지문이 달라집니다. 이 측정은 팀원의 독립 평가 자료, 실제 CHIRON 수집, 완전한 공식 HTML의 성능을 대표하지 않습니다.

## 제목 검색과 추천 누락 재현

아래 두 실험은 개발용입니다. 첫 실험은 합성 사용자와 공식 주소 형태의 테스트 공고를 임시 DB에 넣고, 어떤 ID가 DB에서 개인 MCP 응답까지 가는지 기록합니다. 두 번째 실험은 과거 공고 218건의 제목만 사용하며 개인 메모리에 접근하지 않습니다. 개발 체크아웃 루트에서 실행하세요.

```sh
python benchmarks/scholarship/recommendation_trace.py --engine-root .
python benchmarks/scholarship/title_retrieval.py --engine-root . --repetitions 20
```

동일한 재현 스크립트의 `--engine-root`에 rc2 소스 체크아웃을 지정하면 변경 전 동작을 측정할 수 있습니다. 추천 경로 시험에는 MCP SDK가 필요합니다. 제목 검색은 사전 선정한 질의 14개를 같은 제목 집합에서 실행해 ID, 검색 시간과 SQLite 할당 용량을 기록합니다. FTS5를 사용할 수 없는 Python에서는 해당 방식이 `UNSUPPORTED`로 표시됩니다. 적합도 정답이 없는 질의에서 결과 수는 공고 발견율이나 추천 정확도로 해석할 수 없습니다. [추천 경로 측정](../../verification/v030rc3/recommendation.json), [제목 검색 결과](../../verification/v030rc3/title-retrieval.json)

## 한 문단으로 들어온 장학 공지의 수정 후 측정

같은 인하대 공고 11건의 개발 자료로 번호가 붙은 항목을 나누도록 수정한 뒤 다시 측정했습니다. 마감일은 1/11건에서 7/11건, 시작일은 1/5건에서 5/5건으로 늘었습니다. 반환한 마감 7건과 시작 5건의 날짜 또는 시각이 정답과 맞았습니다. 시간대 표기를 포함한 엄격 문자열 일치는 각각 3/7, 4/5입니다. 연도를 두 자리로만 적은 공고 3건과 항목의 경계를 찾지 못한 공고 1건에서는 마감을 보류했습니다.

지원 자격은 0/11건에서 10/11건으로 늘었습니다. 열 개 발췌 모두 사전에 고른 원문 구절을 포함했습니다. 정답지에는 짧은 구절을, 엔진은 자격 항목 전체를 기록해 엄격 문자열 일치는 0/10입니다. 금액은 정답이 있는 다섯 건 중 두 건에서 단위가 붙은 문구로 돌려줬으며 엄격 일치는 0/2입니다. 이 자료로 조건 전체의 구조화 정확도나 학생별 적격 여부는 평가할 수 없습니다. [수정 후 개발 자료 재평가](../../verification/v030rc3/scholarship/inha-connector-post-fix-development.json)

같은 입력을 임시 공개 DB에 적재하고 별도 MCP 프로세스에서 재조회하려면 아래 명령을 실행하세요. 등록된 공고 11건의 ID와 URL을 확인하고 DB와 MCP의 원문 근거가 같은지 대조합니다. 개별 발췌의 기준 위치는 MCP가 전달한 텍스트를 공백 정규화한 뒤의 문자 범위입니다. 원문과 연락처를 가린 예측 파일은 결과에 싣지 않습니다.

```sh
python benchmarks/scholarship/verify_observation_storage.py --input <local-dir>/input.json
```

최종 제품 커밋에서 [본문 재생과 원래 MCP 날짜 필드를 함께 넣은 결과](../../verification/v030rc3/scholarship/product/inha-connector.replay.json)도 기록했습니다. 원래 MCP가 46131번 공고의 11월 5일 접수 시작을 마감일로 전달했습니다. 본문에는 접수가 11월 18일 24시에 끝난다고 적혀 있습니다. rc3는 서로 다른 두 값을 보존하고 이 공고의 접수 기간을 충돌로 표시합니다. 조회한 11건 모두 SQLite의 근거와 MCP 응답이 일치했습니다. 같은 검증에 원래 MCP의 날짜 필드를 포함하려면 `verify_observation_storage.py`에 `--date-metadata <local-date-metadata.json>`를 추가하세요.

[최종 제품의 합성 개발 자료](../../verification/v030rc3/scholarship/product/development.synthetic.comparison.json)와 [적격 누락 보충 자료](../../verification/v030rc3/scholarship/product/recall-v1.synthetic.comparison.json)는 같은 입력을 제품 커밋에 다시 적용한 결과입니다.

# 장학금 평가 입력과 정답지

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

# RC6 장학금 독립 평가 실행서

이 절차는 동결한 rc6 제품 `5f521673f6cac8a7c589b3e29e54101fb37fbc8b`가 공식 공고 20건에서 지원 자격을 얼마나 정확히 판단하는지 측정한다. 공고 10건은 팀이 개발용으로 사용할 수 있다. 최종 20건의 정답은 별도 담당자가 보관한다. 현재 독립 성능은 **미측정**이다. 팀원의 입력과 정답을 기다리는 동안 합성 자료로 절차를 연습할 수 있다. [rc6 개발 표본 결과](../../verification/v030rc6/experiment/README.md), [과거 rc4 평가 절차](RC4-INDEPENDENT.md)

## 두 담당자가 주고받을 파일

| 시점 | 정답 담당자 | 예측 담당자 |
|---|---|---|
| 표본을 고를 때 | 개발 자료와 URL, 공고 ID, 원문 지문, 정정 관계를 대조하고 중복을 분리한다. 공고의 접수 기간, 공통 요건, 프로그램과 예외 범위를 확인한다. | 개발에 쓰인 자료의 출처와 버전을 제공한다. |
| 예측 전 | 공개 입력 `inputs.json`과 비공개 정답 파일의 SHA-256만 전달한다. 정답 원본은 별도 경로에 보관한다. | 실험 도구, 두 제품, 프롬프트와 모델 설정을 잠근 뒤 `lock.json`의 지문을 돌려준다. |
| 예측 후 | 예측 묶음의 지문을 전달받아 별도로 보관한다. | 네 방식의 실제 실행 여부, 원시 응답과 실행 기록을 보관한다. 예측 지문을 넘긴 시각을 기록한다. |
| 채점 | 예측을 고정한 뒤 개인 환경에서 정답을 연다. 실패와 판단 유보까지 포함한 집계만 공유한다. | 독립 정답에 접근하지 않는다. 결과를 보고 바꾼 제품은 새 표본으로 평가한다. |

해시는 파일 바이트를 식별한다. 언제 누가 전달했는지, 실제 모델이 답했는지는 담당자의 별도 인수 기록과 세션 기록으로 남긴다. 원문, 첨부, 학생 자료, 정답과 원시 응답은 저장소 밖의 팀 승인 경로에 둔다. 공고에 실린 개인 연락처와 실제 지원자 정보는 모델에 보내기 전에 제외한다. 이 처리는 입력을 잠그기 전에 끝내고 문서 위치도 그 판본을 기준으로 달아야 한다.

## 독립 입력과 정답 준비

- 공고마다 `id`, `official_url`, `title`, `body`, 원문의 `content_type`을 기록한다. HTML과 텍스트 본문을 구분한다. 평가에 쓸 첨부는 파일명, 공식 URL, 원본 바이트를 담은 `bytes_b64`로 고정한다. 확보하지 못한 첨부, 읽을 수 없는 표, 정정 전후의 적용 범위는 검수표에 적는다. 네 방식 모두 같은 판본과 합성 프로필을 사용한다. [입력 예시](inputs.example.json)
- 정답은 기존 `chiron.scholarship-gold/1` 형식을 사용한다. `partition`은 `independent`로 지정한다. 모든 공고에 모든 합성 프로필의 판정을 적는다. 코호트 전체에 적격, 부적격, 확인 필요, 공식 근거 충돌이 각각 있어야 한다. 특정 프로필의 학점이나 지원구간을 모르면 확인 필요의 사유가 된다. 공고 자체의 자격 범위가 불완전한 경우와 구분한다. [기존 정답 스키마](gold.schema.json), [작성 예시](gold.example.json)
- 필드 정답에 `value`, `quote`, `locator`를 쓴다. 첨부 근거에는 입력의 파일명을 `attachment`에 적는다. `fields.requirements_complete`에는 해당 공고의 **필수 조건 범위를 모두 확인할 수 있는지** 불리언 값과 원문 근거를 넣는다. 누락된 첨부를 참조하는 공고라면 본문에서 첨부를 가리키는 위치가 불완전성의 근거가 될 수 있다. 정답을 판단할 수 없는 항목은 빠진 이유를 별도로 남긴다. `null`은 해당 사항이 없을 때 사용한다. 완전성 정답을 매길 수 있는 공고를 포함한다.
- 학기, 프로그램, 정정 범위와 기준일을 정답에 보존한다. 예를 들어 마감 시각을 밝히지 않은 공고에 23시 59분을 추가하지 않는다. 빈 항목은 추측으로 채우지 않는다. 독립 입력을 전달한 뒤 내용, 코드, 프롬프트, 설정, 채점 기준이 달라지면 기존 실험 ID 아래 수치를 합치지 않는다.

## 예측 담당자 실행

아래 명령은 macOS 또는 Linux의 저장소 루트에서 Python 3.12 이상과 검증된 평가 의존성을 갖춘 상태에서 실행한다. Python 명령은 해당 가상환경을 가리켜야 한다. 두 체크아웃과 실행 폴더는 이미 사용 중인 설치와 분리한다. 출력에는 새 경로를 사용한다. 승인된 독립 입력이 준비된 경우에만 이 절의 `independent`를 선택한다.

```sh
bench=benchmarks/scholarship
rc2=../chiron-rc2-evaluation
rc6=../chiron-rc6-evaluation
git worktree add --detach "$rc2" 3a542a6292ec788a05c3b5a1be05a11e50616dc4
git worktree add --detach "$rc6" 5f521673f6cac8a7c589b3e29e54101fb37fbc8b
study_dir=$(mktemp -d)
run="$study_dir/run"
config="$study_dir/model-settings.json"
cp "$bench/rc6-independent/model-settings.example.json" "$config"
```

같은 제품의 깨끗한 체크아웃이 이미 있으면 기존 경로를 사용한다. `study_dir`은 예측 담당자 전용 작업 폴더다. 장기 보관할 때는 승인된 저장소 밖의 빈 폴더로 지정한다. 설정 파일에는 C와 D에 실제로 사용할 승인된 호스트, 화면에 표시된 모델과 추론 설정을 적는다. 확인할 수 없는 모델 스냅샷과 샘플링 변수는 `null`로 둔다. 승인된 계정과 같은 모델을 확보하기 전에는 실제 모델 실행을 보류한다. 유료 API 권한은 이 절차에 포함하지 않는다.

`$INPUT`은 정답 담당자로부터 받은 입력의 경로, `$GOLD_SHA`는 별도로 받은 64자리 소문자 SHA-256이다. 예측 담당자는 정답 파일 경로를 받지 않는다. 예를 들어 아래 명령에서 잠금을 만든 뒤, `$LOCK_SHA`는 **정답 담당자가 예측 전에 보관한 값**을 사용한다.

```sh
gate="$bench/rc6_gate.py"
python -I "$gate" freeze --partition independent --experiment scholarship-rc6-independent-01 \
  --input "$INPUT" --gold-sha256 "$GOLD_SHA" --model-config "$config" \
  --rc2 "$rc2" --rc6 "$rc6" --run "$run"
python -I "$gate" predict --input "$INPUT" --run "$run" --lock-sha256 "$LOCK_SHA" \
  --rc2 "$rc2" --rc6 "$rc6"
```

| 방법 | 제품과 입력 | 판정 주체 |
|---|---|---|
| A | rc2 규칙, 입력의 본문과 첨부 | rc2와 합성 프로필 |
| B | rc6 규칙, 같은 입력 | rc6와 같은 합성 프로필 |
| C | 새 모델 세션에 [C 프롬프트](rc6-independent/neutral-prompt.md)와 `C-request.json`만 제공 | 모델이 각 합성 프로필을 직접 판정 |
| D | C와 같은 모델의 별도 세션에 [D 프롬프트](rc6-independent/hybrid-prompt.md)와 `D-request.json`만 제공 | 모델은 요청된 공개 원문의 조건만 제안하고 rc6가 검증한 뒤 같은 합성 프로필을 판정 |

C와 D는 각 공고에서 같은 원문과 같은 첨부 텍스트에 접근한다. D는 rc6가 요청한 공고만 받으며 합성 프로필도 전달받지 않는다. 원문에 없는 파일을 웹에서 다시 내려받거나, 분석 도중 OCR을 추가하거나, C에 규칙 엔진의 단서를 전달하면 비교가 달라진다. 모델 세션에는 반대편 응답, 정답, 이전 개발 대화를 제공하지 않는다. 실제 모델을 한 번만 실행하고 원시 JSON 바이트를 그대로 저장한다. 모델이 잘못된 JSON이나 설명을 반환하면 실패 기록과 원본을 보존한다. 사람이 고친 응답으로 대체하지 않는다.

`record`는 이미 받은 원시 응답을 가져오는 명령이다. 모델 호출은 실행 담당자가 승인된 호스트에서 직접 수행한다. 실제 제공자 세션을 열 권한이 없으면 예측 결과와 실행 기록을 만들어 넣지 않는다. 모델 응답 원본과 별도로 C와 D의 실행 기록 JSON을 각각 준비한다. 아래는 필드와 값의 예시이며 실제 영수증에는 본인이 확인한 모델명, 공통 설정 전체, 실제 세션 ID와 파일 지문을 넣는다.

```json
{
  "provenance": "host_model",
  "model": "실행한 호스트의 모델 표시명",
  "settings": {
    "host": "승인된 호스트 이름",
    "routed_model_snapshot": null,
    "reasoning_effort": null,
    "temperature": null,
    "seed": null,
    "repetitions": 1,
    "source_scope": "locked notice bodies and shared decoded attachment scope",
    "external_tools": false
  },
  "session_id": "개인정보를 제외한 고유 세션 식별자",
  "request_sha256": "해당 요청 파일의 SHA-256",
  "prompt_sha256": "해당 프롬프트 파일의 SHA-256",
  "response_sha256": "원시 응답 파일의 SHA-256",
  "usage": {"model_calls": null, "input_tokens": null, "output_tokens": null, "cost_usd": null},
  "elapsed_seconds": null
}
```

실제 제공자 API를 사용할 별도 승인이 있다면 `provenance`는 `provider_api`다. 설정은 잠근 JSON과 같아야 한다. `elapsed_seconds`는 원본 응답을 얻은 시간이다. 토큰, 비용, 제공자 내부 호출 횟수를 알 수 없으면 `null`로 남긴다. 각 파일 지문은 다음 방식으로 계산할 수 있다. Windows에서도 Python으로 동일한 파일 바이트를 해시한다.

```sh
python -c 'import hashlib, pathlib, sys; print(hashlib.sha256(pathlib.Path(sys.argv[1]).read_bytes()).hexdigest())' "$run/C-request.json"
```

실제 세션이 실행된 방법만 아래 `record` 명령에 포함한다. D에 요청된 공고가 0개이면 모델을 호출하지 않는다. 이 경우 제품이 보완을 생략한 D와 모델을 사용할 수 없어 미실행인 D를 구분한다. `C-response.json`과 `D-response.json`, 각각의 `receipt.json`은 예측 담당자 전용 작업 폴더에 저장한 파일이다.

```sh
python -I "$gate" record --arm C --input "$INPUT" --run "$run" --lock-sha256 "$LOCK_SHA" \
  --rc6 "$rc6" --response "$study_dir/C-response.json" --receipt "$study_dir/C-receipt.json"
python -I "$gate" record --arm D --input "$INPUT" --run "$run" --lock-sha256 "$LOCK_SHA" \
  --rc6 "$rc6" --response "$study_dir/D-response.json" --receipt "$study_dir/D-receipt.json"
python -I "$gate" seal --input "$INPUT" --run "$run" --lock-sha256 "$LOCK_SHA"
```

마지막 명령은 `predictions.lock.json`을 만든다. 예측 담당자는 점수를 보기 전에 출력한 SHA-256을 정답 담당자에게 별도 전달하고 예측 묶음을 인계한다. 정답이 열린 뒤 받은 새 해시로 기존 값을 바꾸지 않는다.

## 정답 담당자 채점

아래 명령은 정답 보관자의 별도 환경에서 실행한다. 잠금을 만든 도구와 같은 소스, Python, SQLite, PDF 파서 버전을 사용한다. 플랫폼이 달라도 이 세 버전이 다르면 실행이 중단되므로 입력 인수 때 `lock.json`의 `runtime`을 먼저 대조한다. `$INPUT`과 `$GOLD`는 보관자가 관리하는 원본, `$RUN`은 전달받은 예측 묶음, `$LOCK_SHA`와 `$PREDICTIONS_SHA`는 **각 단계에서 미리 받아 보관한 해시**다. 결과 파일도 저장소 밖의 새 경로로 지정한다.

```sh
python -I benchmarks/scholarship/rc6_score.py --input "$INPUT" --gold "$GOLD" --run "$RUN" \
  --lock-sha256 "$LOCK_SHA" --predictions-sha256 "$PREDICTIONS_SHA" --output "$REPORT"
```

| 지표 | 분자 / 분모 |
|---|---|
| 적격 재현율 | 적격으로 반환한 적격 쌍 / 실제 적격인 공고와 프로필 쌍 |
| 잘못된 적격 확정 | 적격으로 반환한 나머지 쌍 / 정답이 적격이 아닌 모든 쌍 |
| 잘못된 부적격 확정 | 부적격으로 반환한 나머지 쌍 / 정답이 부적격이 아닌 모든 쌍 |
| 유보율 | 확인 필요 또는 근거 충돌로 반환한 쌍 / 모든 공고와 프로필 쌍 |
| 원문 근거 | 반환한 채점 대상 필드와 정답이 있는 필드를 각각 분모로 삼는다. 정답의 인용 및 위치와 정확히 같고 해당 출처에서 인용을 재확인한 필드를 센다. 같은 의미라도 인용 범위가 다르면 엄격 근거 점수를 얻지 못한다. |
| 조건 완전성 | 실제로 모든 필수 조건을 확인했는지에 대한 판정 일치 / 완전성 정답이 있는 공고. 평가 대상 중 답한 비율, 전체 공고 중 완전성 정답이 있는 비율, 불완전한 공고를 완전하다고 응답한 비율도 기록한다. |

정답이 `NOT_APPLICABLE`인 쌍도 두 오확정률의 분모에 들어간다. 응답이 누락된 쌍은 판정 정확도 분모에 남는다. 표본 누락과 `NEEDS_VERIFICATION` 응답은 별도 기록한다. 분모가 0이면 비율은 `null`로 둔다. 원문 인용이 일치해도 논리 범위가 틀릴 수 있으므로 필드 근거, 조건 트리와 개인별 판정을 함께 본다. 20건의 결과로 전국 장학금 전체의 지원 가능성이나 수혜 확률을 추정하지 않는다.

## 지금 실행할 수 있는 범위

독립 정답이 도착하기 전에는 저장소의 합성 자료로 잠금, A/B 예측, C/D 응답 수입, 봉인과 채점 절차를 확인한다. 이 실행에서는 입력과 정답 모두 합성 파일로 바꾸고 `--partition synthetic`과 별도 실험 ID를 사용한다. 실제 모델을 쓰지 않은 응답은 `synthetic_response`로 기록한다. 독립 평가에는 이 출처를 쓰지 않는다. 팀원 원문, 정답, 승인 모델이나 장비가 필요한 단계는 대기 중으로 남기고 측정값을 채워 넣지 않는다.

아래 예행연습은 앞에서 준비한 깨끗한 두 제품 체크아웃을 사용한다. 모델 호출 없이 A/B와 봉인, 채점까지 진행한다. C나 요청된 D가 미실행으로 남는지 담당자가 직접 확인할 수 있다. [합성 공고](gate.synthetic.inputs.json), [합성 정답과 완전성 근거](rc6-independent/smoke.synthetic.gold.json)

```sh
demo=$(mktemp -d)
bench=benchmarks/scholarship
gate="$bench/rc6_gate.py"
input="$bench/gate.synthetic.inputs.json"
gold="$bench/rc6-independent/smoke.synthetic.gold.json"
goldsha=$(python -c 'import hashlib, pathlib, sys; print(hashlib.sha256(pathlib.Path(sys.argv[1]).read_bytes()).hexdigest())' "$gold")
python -I "$gate" freeze --partition synthetic --experiment rehearsal-rc6-no-model \
  --input "$input" --gold-sha256 "$goldsha" \
  --model-config "$bench/rc6-independent/model-settings.example.json" \
  --rc2 "$rc2" --rc6 "$rc6" --run "$demo/run" > "$demo/freeze-receipt.json"
locksha=$(python -c 'import json,sys; print(json.load(open(sys.argv[1]))["lock_sha256"])' "$demo/freeze-receipt.json")
python -I "$gate" predict --input "$input" --run "$demo/run" --lock-sha256 "$locksha" \
  --rc2 "$rc2" --rc6 "$rc6"
python -I "$gate" seal --input "$input" --run "$demo/run" --lock-sha256 "$locksha" > "$demo/seal-receipt.json"
predsha=$(python -c 'import json,sys; print(json.load(open(sys.argv[1]))["predictions_sha256"])' "$demo/seal-receipt.json")
python -I "$bench/rc6_score.py" --input "$input" --gold "$gold" --run "$demo/run" \
  --lock-sha256 "$locksha" --predictions-sha256 "$predsha" --output "$demo/score.json"
```

위 합성 명령을 실제로 실행하면 공고 3건에서 A와 B가 생성된다. D의 보완 요청은 0건이어서 규칙 결과를 재사용하고 C는 `NOT_TESTED`로 남았다. B의 완전성 라벨 3개가 채점됐다. 실제 모델, 팀원 공고의 독립 정확도와 실장비 검사는 이 명령으로 측정하지 않는다.

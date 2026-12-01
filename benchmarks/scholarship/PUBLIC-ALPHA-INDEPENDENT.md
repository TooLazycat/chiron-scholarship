# v0.3.1 장학금 독립 평가

정답 담당자는 개발용 10건과 분리한 20건을 보관한다. 공개 입력에는 공식 공고 본문, 확보한 첨부 바이트, 합성 학생만 넣는다. 담당자에게 정답 내용이 노출되면 그 사람은 예측을 작성하지 않는다. 개발 표본에 맞춰 바꾼 결과는 독립 점수에 포함할 수 없다. 팀 자료를 받기 전에는 아래의 합성 예행연습만 실행한다.

## 무엇을 고정하나

예측 전에 정답 담당자가 독립 정답 원본의 SHA-256을 별도 보관해 예측 담당자에게 전달한다. 예측 담당자는 공개 입력의 바이트, rc2와 v0.3.1의 제품 커밋과 소스, 두 프롬프트, 실제 모델과 설정, 채점 코드, Python과 PDF 파서 버전을 잠근다. 예측을 모두 낸 뒤 결과 묶음의 지문을 전달한다. 정답 보관자는 두 지문을 대조한 뒤 자신의 환경에서 채점한다. 입력, 정답, 예측 원본은 팀이 승인한 저장소 밖의 경로에 보관한다.

A는 rc2 규칙, B는 v0.3.1 규칙이다. C의 모델은 공개 문서와 합성 학생 프로필을 받아 직접 판정한다. D는 같은 모델의 별도 세션이 요청받은 공식 원문에서 자격을 보완하고 제품이 제안을 검증한 뒤 같은 학생을 판정한다. D에는 개인 프로필을 보내지 않는다. 새 모델 호출 권한이나 실행 기록이 없으면 C 및 미실행 D를 `NOT_TESTED`로 남긴다. D가 요청을 만들지 않은 경우 결과에는 `RULES_ONLY_NO_REQUEST`가 표시된다. 같은 원문이더라도 모델 호출, 사람이 만든 응답, 기존 응답 재생은 구분한다.

[입력과 팀원 정답 작성법](README.md), [JSON Schema](gold.schema.json), [추출 계약](EXTRACTION-CONTRACT.md), [C 프롬프트](rc6-independent/neutral-prompt.md), [D 프롬프트](rc6-independent/hybrid-prompt.md), [실행 기록 양식과 잠금 절차](RC6-INDEPENDENT.md).

## 검증용 체크아웃과 합성 연습

GitHub main의 검증 기록에서 배포한 제품 지문을 읽는다. QA 도구는 이 체크아웃에서 실행하고 엔진은 각각 별도의 디렉터리에 둔다. rc6의 당시 채점기와 기존 잠금 파일을 재현할 때는 [rc6 전용 검증 커밋](https://github.com/jhchoi0309/Project-CHIRON/tree/cc2b4fda073a9242999e139936ba585f33ad95ec)을 사용한다.

```sh
bench=benchmarks/scholarship
lab=$(mktemp -d)
rc2="$lab/product-rc2"
alpha="$lab/product-031"
alpha_sha=$(python3 -c "import json; print(json.load(open('verification/v031/frozen-product.json'))['product_commit'])")
git worktree add --detach "$rc2" 3a542a6292ec788a05c3b5a1be05a11e50616dc4
git worktree add --detach "$alpha" "$alpha_sha"
python3 -IB "$bench/rc6_rehearsal.py" --release 0.3.1 --rc2 "$rc2" --product "$alpha" --output "$lab/rehearsal.json"
```

합성 연습은 공고 4건, 합성 프로필 4개, 첨부 1개를 사용한다. 실제 모델을 호출하지 않고 보완 요청, 응답 영수증, SQLite 반영과 채점 거부 사례를 시험한다. 합성 자료의 입력 해시는 독립 공고 20건에 사용할 수 없다.

## 예측에서 채점까지

양쪽 담당자는 같은 검증 커밋, Python, SQLite, pypdf를 사용한다. `INPUT`은 지문을 고정할 공통 공개 입력, `GOLD_SHA`는 별도 전달받은 정답 지문, `CONFIG`는 예측 전에 정한 모델 설정 파일이다. [설정 예시](rc6-independent/model-settings.example.json)의 호스트, 모델과 설정을 실제 값으로 채운다. 아래 `LOCK_SHA`와 `PRED_SHA`는 담당자가 사전에 별도 보관한 지문이다. `C_RESPONSE`, `D_RESPONSE`와 각 영수증에는 실제 승인 모델의 원시 응답, 출처, 모델명, 요청 및 응답 해시, 실행 시간을 기록한다. 호스트가 알려주지 않은 비용과 토큰은 `null`로 둔다.

```sh
gate="$bench/rc6_gate.py"
run="$lab/independent"
python3 -IB "$gate" freeze --release 0.3.1 --partition independent --experiment scholarship-alpha-031 \
  --input "$INPUT" --gold-sha256 "$GOLD_SHA" --model-config "$CONFIG" --rc2 "$rc2" --product "$alpha" --run "$run"
python3 -IB "$gate" predict --input "$INPUT" --run "$run" --lock-sha256 "$LOCK_SHA" --rc2 "$rc2" --product "$alpha" > "$lab/run-timings.json"
```

예측 담당자는 `C-request.json`과 `D-request.json`을 두 세션으로 나눈다. 실제로 실행한 방법에 대해서만 아래의 `record` 명령을 사용한다. D의 요청이 비어 있다면 D의 결과는 규칙 판정에서 보존되며 모델 세션과 `record --arm D`가 필요하지 않다.

```sh
python3 -IB "$gate" record --arm C --input "$INPUT" --run "$run" --lock-sha256 "$LOCK_SHA" --product "$alpha" --response "$C_RESPONSE" --receipt "$C_RECEIPT"
python3 -IB "$gate" record --arm D --input "$INPUT" --run "$run" --lock-sha256 "$LOCK_SHA" --product "$alpha" --response "$D_RESPONSE" --receipt "$D_RECEIPT"
python3 -IB "$gate" seal --input "$INPUT" --run "$run" --lock-sha256 "$LOCK_SHA"
```

정답 보관자는 봉인 뒤에만 다음 명령을 실행한다. `GOLD`는 자신의 정답 원본, `REPORT`는 기존 파일과 겹치지 않는 새 경로다.

```sh
python3 -IB "$bench/rc6_score.py" --input "$INPUT" --gold "$GOLD" --run "$run" \
  --lock-sha256 "$LOCK_SHA" --predictions-sha256 "$PRED_SHA" --output "$REPORT"
```

필드 제공률, 필수 조건 회수율과 전체 조건 트리 일치율, 최종 판정 일치율, 적격 재현율, 잘못된 적격 및 부적격 확정률, 판단 유보율, 원문 인용과 위치, 조건 완전성을 각각 집계한다. 분모가 비어 있으면 결과는 `null`이다. 모델에 사용한 시간, 호출 수, 토큰과 비용은 해당 방식의 영수증에서 가져온다. A와 B의 각 제품 재생 시간은 예측 단계가 출력한 `run-timings.json`에 초 단위로 기록된다. 이 시간에는 각 제품의 원문 처리와 격리 프로세스 시작이 포함된다. 모델 호출 시간과 전체 사용자 과업 시간은 별도로 남긴다. 실행을 마친 담당자는 정답, 원문, 개인 자료를 제외한 집계와 해시만 공유한다.

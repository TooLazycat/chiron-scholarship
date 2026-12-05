# 별도 튜닝 20건 인수와 합성 예행연습

2026년 12월 5일 확인한 팀원 PR #21의 head는 `353b7c2`이고 댓글은 0건이었다. 이슈 #31에는 개발 측 검토 요청 1건이 있었다. 두 기록과 작업공간에서는 **튜닝 20건 전용 입력, 프로필, 정답, 출처 계열 대조 영수증**의 인계 경로나 지문을 확인할 수 없었다. 실제 튜닝 점수는 미측정이다. [팀원 PR](https://github.com/jhchoi0309/Project-CHIRON/pull/21), [규약 이슈](https://github.com/jhchoi0309/Project-CHIRON/issues/31), [기존 자료 구분과 지문](../../eligibility-generalization/metrics/partitions.json)

## 실제 자료를 받는 형식

튜닝 예측에 사용할 파일은 `manifest.json`, `inputs.json`, `profiles.json`이다. `gold.json`은 예측 파일의 SHA-256을 기록한 뒤 채점 단계에서만 연다. [합성 파일 묶음](synthetic/manifest.json)에서 각 JSON의 형태를 확인할 수 있다. 실제 자료는 네 파일의 `partition`에 `tuning`을 쓴다. 보관자가 전달한 매니페스트 SHA-256을 별도 경로에서 확인한다.

| 파일 | 확인할 항목 |
| --- | --- |
| 매니페스트 | 공개 가능한 튜닝 공고 ID 20개와 `families`의 같은 ID, 원문, 프로필, 튜닝 정답 파일 원본의 SHA-256, 허용 정책, 추출기. `product`에는 깨끗한 후보에서 `product_identity()`가 출력하는 커밋, 트리와 실행 코드 지문을 넣는다. |
| 출처 계열 확인 | 매니페스트 `custodian_family_check`에 `custodian`, `receipt_sha256`, `overlap_count`와 `disjoint_from`을 둔다. 보관자가 자신의 환경에서 개발, 과거 독립 및 신규 독립 계열과 튜닝 계열을 대조해 서면 영수증 지문을 제공한다. 개발 측 검사는 개발판의 공개 ID 및 알려진 사업 묶음과의 중복도 확인한다. 타 분할의 구성원이나 독립 정답은 전달 대상에서 제외한다. |
| 원문 | `body`에는 실제로 보관한 본문 텍스트를 담고 같은 텍스트의 UTF-8 바이트로 `body_sha256`을 계산한다. 공고와 첨부마다 오프셋을 포함한 관측 시각을 기록한다. 첨부가 없으면 빈 목록, 확보를 시도했으나 실패하면 사유와 실제 시각, 확보했으면 원본 바이트와 지문을 넣는다. `applicant_group`에는 평가할 지원자 그룹을 미리 지정하고 따로 지정할 그룹이 없으면 `null`로 둔다. |
| 수집 기록 | `source.scan`이 있으면 실제 URL, 본문 지문과 확인 시각이 본문 입력과 일치해야 한다. 기존 스캔의 상태와 목록 확인 결과를 임시 SQLite 저장소에서 재생한다. 수집 기록을 확보하지 못했다면 이 필드를 비운다. 기준 시각은 `as_of`, 수집 시각은 `observed_at`에 각각 기록한다. |
| 프로필 | 공고별 프로필 ID, 합성 또는 적법하게 전달받은 평가 필드와 실제 관측 시각을 기록한다. 기준 시각보다 늦은 관측과 프로필 관측 뒤에 갱신된 사실은 접수할 수 없다. |
| 튜닝 정답 | 원문 파일 지문, 모든 등록 사례의 필수 자격 판정, 출처에 적용되는 그룹, 완전한 국소 논리식과 예외의 적용 경로를 기록한다. 식을 확정할 수 없으면 `null`로 둔다. 독립 자료의 사례나 정답을 이 파일에 포함하지 않는다. |

`disjoint_from`의 세 값은 `development`, `historical_independent`, `new_independent`이다. 체크섬은 받은 파일이 보관자가 확인한 바이트와 같은지 검사한다. 비공개 자료 간 중복 검토의 근거는 보관자 영수증이다. 정정본, 같은 차수의 전재본과 파생 프로필이 차지하는 계열까지 보관자가 확인해야 한다.

## 실행과 채점

저장소 루트에서 `PACKET`을 전달 폴더로, `OUT`을 새 출력 폴더로 지정한다. `MANIFEST_SHA`는 별도로 확인한 매니페스트 지문이다. 아래는 튜닝 후보의 `scoped_necessity` 정책을 실행하는 예다. `off`는 제품의 기본 정책이고 `publisher_proof`는 별도로 등록할 수 있다. 정책별 예측은 각각 새 파일에 기록한다.

```sh
python scripts/research_tuning.py predict --partition tuning --policy scoped_necessity --manifest "$PACKET/manifest.json" --manifest-sha256 "$MANIFEST_SHA" --inputs "$PACKET/inputs.json" --profiles "$PACKET/profiles.json" --output "$OUT/predictions.json"
```

예측을 봉인해 보관하고 그 파일의 지문을 `PREDICTIONS_SHA`에 지정한 뒤 같은 제품 체크아웃에서 채점한다. 매니페스트 재등록이나 제품 변경이 필요하면 새 실행을 만든다.

```sh
python scripts/research_tuning.py score --partition tuning --policy scoped_necessity --manifest "$PACKET/manifest.json" --manifest-sha256 "$MANIFEST_SHA" --inputs "$PACKET/inputs.json" --profiles "$PACKET/profiles.json" --predictions "$OUT/predictions.json" --predictions-sha256 "$PREDICTIONS_SHA" --gold "$PACKET/gold.json" --output "$OUT/scores.json"
```

## 무엇을 측정했는가

합성 공고 4건에 프로필을 3개씩 등록했다. 세 공고는 그룹을 명시한 AND, OR, NOT과 특정 항목의 예외를 제시한다. 한 공고는 예외를 적은 첨부를 확보하지 못한 상황이다. 시간과 스캔은 모두 이 모의 자료의 설정이다. 합성 원문, 프로필과 정답의 지문을 매니페스트에 넣은 뒤 깨끗한 제품 커밋 `c1635ee0f12cc0b4561c873a9328d3c7073b3d89`에서 세 정책을 각각 실행했다. 실행 중 외부 모델 호출은 0회였다.

- **조건과 구조**는 `research_relation_review`가 원문에서 확인한 식을 채점한다. 그룹, 종류, 값이 일치하는 정형 조건을 중복 횟수까지 일대일로 대응한다. 전체 식 비교에서는 AND와 OR의 형제 순서만 정규화한다. AND, OR, NOT이 등장한 공고별 분모는 서로 겹칠 수 있다.
- **예외 적용**은 특정 원문 조항의 경로, 면제 조건 경로, 각 경로가 가리키는 식과 그룹이 맞는지 따로 센다. 조건을 맞혔더라도 다른 항목에 예외를 붙이면 해당 연결은 오답이다. 미확정 식에 대한 적절한 보류도 별도로 센다.
- **최종 자격**은 각 정책의 `assess_readiness`가 반환한 `decision`을 기준으로 한다. `scoped_necessity`는 원문 추출 단계에서 `capture_necessity=True`를 쓴다. 관계 검증기의 국소 논리식은 최종 자격 판정에 주입하지 않는다. 응답 누락은 분모에 남기고, 보류 응답과 따로 집계한다.

세 정책 모두 조건 정밀도와 재현율은 각각 7/7, 전체 논리식은 3/3, 예외 적용 정밀도와 재현율은 각각 1/1, 첨부가 없는 공고의 구조 보류는 1/1이었다. 최종 자격은 모두 6/12, 보류는 12/12였다. 실제 적격 4건과 부적격 2건은 한 건도 확정하지 못했다. 이 수치는 지정된 형태의 합성 공고에 한한다. [예측 전 등록 파일](synthetic/manifest.json), [동결 제품 예측과 채점 파일의 지문](rehearsal.json)

합성 시험을 재현하려면 `PACKET`에 `verification/scoped-eligibility/tuning/synthetic`, `MANIFEST_SHA`에 `8313f4f3663d22a76dafb21254b3bcee4a6403126fa798959f8a547bb6af1c40`을 지정한다. 위 두 명령에서 `--partition synthetic`을 사용하고 각 정책에 서로 다른 `OUT` 폴더를 쓴다. `rehearsal.json`의 `runs`에서 정책별 예측과 채점 파일의 SHA-256을 대조할 수 있다.

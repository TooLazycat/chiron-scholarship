# v0.3.2 개발판과 rc1 장학금 20건 독립 평가

**2026년 12월 2일 기준 독립 성능은 미측정이다.** 이번 작업에서 팀이 승인한 공고 20건의 공개 입력과 보관자가 미리 기록한 정답 SHA-256을 전달받지 않았다. 독립 공고 예측과 채점은 각각 0건이다. 적격 재현율과 잘못된 적격 확정률의 분모는 아직 없다.

| 방식 | 이번 독립 평가에서 고정한 대상 |
| --- | --- |
| A | 공개 v0.3.1 규칙 엔진 `13a8d814a75d58b34c5c038f580eb86c543a6747` |
| B | 실행 전에 아래 표에서 선택한 제품의 규칙 엔진 |
| C | 사전 등록한 모델이 공식 원문과 합성 프로필을 받아 내린 판정 |
| D | 같은 모델의 별도 세션이 공식 원문에서 제안한 조건을 B와 같은 제품에서 검증한 뒤 내린 판정 |

| `--release` | B와 D의 제품 커밋 | 합성 시험 영수증 |
| --- | --- | --- |
| `0.3.2` | `7a23d3e95772a2e22136f342083484d20dd66a17` (미게시 개발판) | [v0.3.2 합성 시험](synthetic-rehearsal-032.json) |
| `0.3.2rc1` | `4766e2651990b545e2f86dfc4ce0f5f84f72d6ec` | [rc1 합성 시험 원본](synthetic-rehearsal.json) |

rc1 제품 커밋과 병합 커밋 `9664890`의 `src/chiron` 트리는 `02ff1f27033fd4c8bea20b6c915417c566d6a345`로 같다. 미게시 0.3.2의 소스 트리는 `74035f6532a3aca2124911e110939782ace59d78`다. 실제 평가에서는 예측 전에 사용할 버전을 정하고 실험 ID와 함께 고정한다.

## 이번에 실행한 합성 시험

macOS arm64에서 공개 합성 공고 4건에 입력 크기를 검사할 16건을 더했다. 각 공고에 합성 프로필 4개를 적용했고 전체 첨부는 1개였다. A와 B는 동결된 두 제품에서 실행했다. C와 D는 합성 응답을 사용했다. 모델 호출은 0회였다. 모델을 제외하고 다시 봉인한 실행에서는 A와 B만 측정됐고 C와 D는 `NOT_TESTED`였다.

두 제품 비교에는 같은 합성 입력과 정답을 사용했다. 제품별로 두 번 실행했을 때 입력, 정답, 실험 잠금과 봉인 예측의 SHA-256이 각각 일치했다. rc1 최초 영수증을 재현할 때는 당시 검증 도구가 들어 있는 `13f8dfa` 체크아웃에서 `--release 0.3.2rc1`을 사용한다. 입력 변경, 다른 요청의 모델 영수증, 봉인 후 예측 변경, 다른 정답 지문도 각각 거부했다. 사전 검사는 공고가 19건이나 21건인 입력, 중복 ID와 URL, 공고에 섞인 정답 필드, 손상된 첨부 인코딩을 거부했다. [입력 검사 테스트](../../../tests/test_rc6_independent_gate.py)

## 두 제품 준비

[원본 이력 복원 절차](../../../checkpoints/v0.3.3/README.md#복원)에 따라 만든 저장소에서 v0.3.2 제품 커밋 `7a23d3e`를 체크아웃할 수 있다. 아래 명령은 복원한 저장소 루트에서 실행한다. `python`은 평가용 환경을 가리킨다. 합성 시험의 버전은 Python 3.14.7, SQLite 3.50.4, pypdf 7.2.0, jsonschema 4.26.0이다. 예측과 채점은 같은 검증 도구 판본을 사용하며, 원문 위치는 지정한 제품 체크아웃의 파서로 확인한다.

```sh
bench=benchmarks/scholarship
gate="$bench/rc6_gate.py"
lab=$(mktemp -d)
alpha="$lab/alpha"
candidate="$lab/candidate"
release=0.3.2
revision=7a23d3e95772a2e22136f342083484d20dd66a17
git worktree add --detach "$alpha" 13a8d814a75d58b34c5c038f580eb86c543a6747
git worktree add --detach "$candidate" "$revision"
python -IB "$bench/rc6_rehearsal.py" --release "$release" --baseline "$alpha" --product "$candidate" \
  --output "$lab/synthetic-rehearsal.json"
```

rc1을 선택할 때는 위 표의 `release`와 `revision` 조합을 사용한다. 다른 제품을 가리키는 체크아웃을 넘기면 동결 단계에서 중단한다.

## 예측 담당자 인계

정답 보관자가 개발 표본과의 출처 중복, 같은 사업의 정정 공고 및 개인정보 제거를 확인한다. 보관자는 공식 원문과 확보한 첨부, 합성 프로필을 담은 `INPUT`과 정답 원본의 SHA-256인 `GOLD_SHA`만 전달한다. 정답 원본은 보관자에게 남긴다. `RUN`은 팀이 승인한 저장소 밖의 새 디렉터리 경로다. [입력 형식](../../../benchmarks/scholarship/README.md)

다음 명령은 20건의 입력 형식, 고유 ID와 URL, 첨부 바이트를 검사한다. 출력된 SHA-256을 보관자의 입력 원본과 대조한다. 모델을 쓰지 않는 비교는 `--rules-only`로 고정한다. 승인된 모델도 평가할 때는 같은 명령의 `--rules-only` 자리에 `--model-config "$CONFIG"`를 넣어 실제 모델과 설정을 등록한다. [설정 양식](../../../benchmarks/scholarship/rc6-independent/model-settings.example.json)

```sh
python -IB "$gate" preflight --input "$INPUT"
python -IB "$gate" freeze --release "$release" --partition independent --experiment "scholarship-${release}-01" \
  --input "$INPUT" --gold-sha256 "$GOLD_SHA" --rules-only --baseline "$alpha" --product "$candidate" --run "$RUN"
```

보관자가 예측 전에 `lock_sha256`을 보관하고, 해당 값을 `LOCK_SHA`로 돌려준다. 예측 담당자는 다음 명령을 실행한다.

```sh
python -IB "$gate" predict --input "$INPUT" --baseline "$alpha" --product "$candidate" --run "$RUN" --lock-sha256 "$LOCK_SHA"
```

모델을 등록한 실행은 봉인 전에 C와 D의 요청을 각각 별도 세션에서 처리하고 `record`로 실제 응답과 영수증을 저장한다. D에 보낼 요청이 없으면 제품 규칙의 판정을 보존한다. 모델 입력과 영수증 작성 명령은 [기존 실행서](../../../benchmarks/scholarship/PUBLIC-ALPHA-INDEPENDENT.md)의 `record` 예시를 따르되 `--product`에는 선택한 제품 체크아웃을 지정한다.

```sh
python -IB "$gate" seal --input "$INPUT" --product "$candidate" --run "$RUN" --lock-sha256 "$LOCK_SHA"
```

예측 담당자는 `RUN` 묶음을 인계하고, 보관자는 별도 전달받은 `predictions_sha256`과 인수 시각을 기록한다. 보관자만 아래 채점을 실행한다. `GOLD`는 보관자의 사전 확정 정답, `PRED_SHA`는 채점 전에 별도 보관한 예측 지문, `REPORT`는 새 출력 파일이다. 팀에는 분자와 분모가 있는 집계, 실제 실행한 방식, 입력과 예측 지문만 공유한다. [정답 작성 및 인계 기준](../../../benchmarks/scholarship/RC6-INDEPENDENT.md)

```sh
python -IB "$bench/rc6_score.py" --input "$INPUT" --gold "$GOLD" --product "$candidate" --run "$RUN" \
  --lock-sha256 "$LOCK_SHA" --predictions-sha256 "$PRED_SHA" --output "$REPORT"
```

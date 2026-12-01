# RC4 장학금 독립 평가

팀원은 실제 공고 30건 중 개발용 10건을 개발자에게 전달하고 독립용 20건의 정답을 따로 보관합니다. 현재 팀원 독립 표본의 성능은 미측정입니다. 아래 두 합성 표본은 채점 절차와 적격 누락을 점검한 개발 실험입니다.

## 팀원과 개발자가 고정할 자료

1. 정답 담당자가 공식 URL, 공고 ID, 원문, 첨부 파일 바이트, 파일명, 수집 시점과 합성 프로필을 확정합니다. 정정본과 같은 공고의 사본은 한쪽 분할에만 둡니다. 누락된 첨부와 접근 실패는 검수표에 따로 기록합니다.
2. 같은 프로필을 공고마다 채점합니다. 독립 20건 전체에는 실제로 적격인 조합, 부적격인 조합, 추가 확인이 필요한 조합, 같은 사업에 적용되는 원문이 충돌하는 조합이 각각 있어야 합니다. 기간·프로그램·정정 여부를 대조하고 충돌이 풀리면 해당 정답을 고칩니다. 예측을 시작하기 전에 이 과정을 마칩니다.
3. 정답 담당자는 정답에 필수 조건 트리, 원문 인용과 위치, 사용자별 판정을 기록합니다. 원문 위치는 본문 줄, 표의 행과 셀, 첨부의 페이지나 줄까지 식별해야 합니다. 판정할 수 없는 필드는 생략하고 사유를 검수표에 남깁니다. `null`은 해당 사항이 없을 때만 씁니다. 개발자에게는 공개 입력 파일과 정답 파일의 SHA-256만 전달합니다. 정답 본문은 예측에 접근할 수 없는 담당자가 보관합니다. [정답 예시](gold.example.json) · [추출 계약](EXTRACTION-CONTRACT.md)
4. 모델명과 설정, 공고·첨부 범위, 합성 프로필, 프롬프트 두 개와 평가기를 고정합니다. C에는 전문과 첨부의 모든 텍스트 및 위치만 제공합니다. D에는 같은 내용과 규칙 엔진이 골라낸 인용 후보·역할을 제공합니다. A/B는 각각 rc2와 rc4의 규칙만 실행합니다. 모델이 새 공고를 웹에서 탐색하는 과업은 별도 실험입니다.
5. 예측 전 공통 잠금 파일과 C의 무단서 입력을 확인한 잠금 파일을 만들고 해시를 정답 담당자에게 전달합니다. C와 D는 같은 모델을 사용하되 분리된 세션에서 한 번씩 응답을 받아 원본을 각각 보관합니다. 두 세션 모두 다른 방법의 답이나 정답을 볼 수 없습니다. D는 모델 제안에 RC4의 요청 조건·원문 검증·결정론적 판정을 적용합니다. 재생 시간과 모델 응답 취득 시간은 구분해 기록합니다.

## 실행

아래 명령은 저장소 루트에서 실행합니다. 최초 한 번 `git worktree add --detach ../chiron-rc2-panel 3a542a6292ec788a05c3b5a1be05a11e50616dc4`와 `git worktree add --detach ../chiron-rc4-panel 1069369ab65fe3def0ab51fe616a759306e65278`로 제품 소스를 준비합니다. 분석 환경에는 CHIRON 개발 의존성과 공고 형식에 필요한 첨부 파서를 설치합니다. 정답 담당자는 실제 PC 밖으로 개인 자료를 복사하지 않고 합성 프로필을 사용합니다.

다음은 macOS·Linux 셸 예시입니다. 빈 출력 폴더를 만들고 입력을 `inputs.json`으로 준비합니다. `GOLD_SHA`에는 담당자가 전달한 해시를 넣습니다. 내부 비교용 잠금은 RC4 소스와 이 평가기가 함께 있는 체크아웃에서 생성·검증합니다.

```sh
bench=benchmarks/scholarship
out=$(mktemp -d)
model_config="$bench/rc4-model-config.example.json"
prompt="$bench/host-study-prompt.md"
python "$bench/prepare_host_packet.py" inputs.json > "$out/request.json"
python "$bench/rc4_gate.py" freeze --partition independent --experiment scholarship-rc4-blind-1 --input inputs.json --gold-sha256 "$GOLD_SHA" --prompt "$prompt" --packet "$out/request.json" --model-config "$model_config" --output "$out/lock.json"
python "$bench/neutral_packet.py" inputs.json "$out/C-request.json"
base_sha=$(python -c 'import hashlib,sys; print(hashlib.sha256(open(sys.argv[1],"rb").read()).hexdigest())' "$out/lock.json")
python "$bench/blind_gate.py" freeze --input inputs.json --base-lock "$out/lock.json" --base-sha256 "$base_sha" --packet "$out/C-request.json" --hybrid-packet "$out/request.json" --prompt "$bench/neutral-model-prompt.md" --output "$out/blind.lock.json"
python -c 'from pathlib import Path; import hashlib,sys; print(hashlib.sha256(Path(sys.argv[1]).read_bytes()).hexdigest())' "$out/blind.lock.json"
python "$bench/evaluate.py" predict --engine-root ../chiron-rc2-panel --method rules --experiment-id scholarship-rc4-blind-1 --input inputs.json --output "$out/A.json"
python "$bench/evaluate.py" predict --engine-root ../chiron-rc4-panel --method rules --experiment-id scholarship-rc4-blind-1 --input inputs.json --output "$out/B.json"
```

C 모델에는 [무단서 프롬프트](neutral-model-prompt.md)와 `C-request.json`만 주고, 원본 출력을 `C-response.json`에 저장합니다. D 모델에는 [보완 프롬프트](host-study-prompt.md)와 `request.json`만 주고 `D-response.json`으로 저장합니다. 각 `C-recording.json`과 `D-recording.json`의 `records`에는 해당 원본을 그대로 넣습니다. 두 기록에 개별 프롬프트 해시와 관측한 배치 횟수, 공통 입력 해시 및 모델 설정을 적습니다. 사용량과 비용을 확인할 수 없으면 `null`로 둡니다. [C 기록 예시](../../verification/rc4-quality/evaluation/unassisted/recording.json) · [D 기록 예시](../../verification/rc4-quality/evaluation/supplement.synthetic.recording.json)

```sh
python "$bench/evaluate.py" predict --engine-root ../chiron-rc4-panel --method llm --experiment-id scholarship-rc4-blind-1 --input inputs.json --recording "$out/C-recording.json" --output "$out/C.json"
python "$bench/evaluate.py" predict --engine-root ../chiron-rc4-panel --method hybrid --experiment-id scholarship-rc4-blind-1 --input inputs.json --recording "$out/D-recording.json" --output "$out/D.json"
```

정답 담당자만 마지막 명령을 실행합니다. `LOCK_SHA`는 예측 전에 따로 받은 `blind.lock.json`의 해시입니다. 잠금과 예측을 처음부터 다시 생성하면 실행 시간이 달라져 예측 파일 해시도 바뀝니다. 같은 측정값을 재채점하려면 보관한 원본 예측을 사용합니다.

```sh
python "$bench/blind_gate.py" compare --input inputs.json --gold independent.gold.json --base-lock "$out/lock.json" --lock "$out/blind.lock.json" --lock-sha256 "$LOCK_SHA" --c-recording "$out/C-recording.json" --c-response "$out/C-response.json" --d-recording "$out/D-recording.json" --d-response "$out/D-response.json" --a "$out/A.json" --b "$out/B.json" --c "$out/C.json" --d "$out/D.json" --output "$out/comparison.json"
```

Windows에서도 위 Python 명령에 같은 파일 인자를 넘깁니다. PowerShell에서만 쓰는 변수 선언은 `$bench = "benchmarks/scholarship"`처럼 작성하고 빈 출력 디렉터리를 직접 지정합니다. `Get-FileHash -Algorithm SHA256`으로 얻은 해시는 소문자 64자로 전달합니다. Windows PowerShell 5의 출력 리디렉션은 UTF-16일 수 있습니다. 요청 파일은 Python에서 `subprocess.check_output([sys.executable, "benchmarks/scholarship/prepare_host_packet.py", "inputs.json"])`로 받은 바이트를 `Path(...).write_bytes(...)`로 저장합니다.

계정이나 승인된 모델이 없을 때는 미측정 방법의 예측 및 녹화·응답 인자를 생략합니다. 보고서에는 해당 방법이 `NOT_TESTED`로 남습니다. 완전한 20건, 네 판정 유형, 동일한 원문과 프로필, 일치하는 녹화와 예측·제품·평가기 해시가 필요한 조건에서 어긋나면 채점을 중단합니다. 모델 출처는 실행자가 증빙합니다. 해시는 보관한 파일의 동일성을 검사합니다.

## 지표와 분모

기존 엄격 채점은 `historical_strict`에 그대로 두었습니다. 추가 지표에는 분자·분모·비율을 함께 기록하며 분모가 0이면 비율은 `null`입니다.

| 지표 | 분자 / 분모 |
|---|---|
| 원문 발췌율 | 지정된 본문 또는 첨부의 한 구간에서 반환 문구를 찾은 공고 / 지원 자격 발췌가 적용되는 공고 |
| 원문 위치 일치율 | 같은 문서의 정답 위치에서 반환값과 인용 전체를 확인한 건 / 발췌를 반환했고 위치 정답이 있는 건 |
| 엄격 문자열 일치율 | 반환 문구와 정답 전체가 같은 건 / 채점 범위에서 문구를 반환한 건 |
| 개별 필수 조건 재현율·정확도 | 일치한 원자 조건 수 / 정답 원자 조건 수 또는 반환한 원자 조건 수. 값·단위·기간·NOT 극성이 모두 같아야 하며 반복 조건은 출현 횟수까지 센다. |
| 전체 트리 정확도 | AND·OR 자식 순서만 정규화한 뒤 연산자·중첩·값이 같은 공고 / 전체 필수 트리 정답이 있는 공고 |
| 사용자별 정확도·적격 재현율 | 맞힌 판정 / 채점한 공고–프로필 쌍. 적격 재현율은 실제 적격 쌍 중 적격으로 반환한 비율이다. |
| 잘못된 적격·미확인 비율 | 부적격·확인 필요·근거 충돌을 적격으로 확정한 쌍 / 이 세 정답의 합. 미확인은 확인 필요·근거 충돌 응답 / 전체 쌍이다. 응답 누락은 별도로 센다. |

원문 위치는 줄이나 문단의 엄격 일치를 사용합니다. 공개 입력에 없는 파일·이미지·페이지의 내용을 확인한 것으로 세지 않습니다. 원자 조건을 전부 찾고 AND와 OR를 바꿔 쓴 경우 원자 점수와 트리 점수가 달라집니다. 적격 재현율의 단위는 제공된 공고와 프로필의 조합입니다. 대학 사이트 전체에서 공고를 발견하는 재현율은 별도 수집 시험이 필요합니다.

## 합성 및 보관 자료에서 확인한 범위

| 방법 | 기존 4공고×3프로필 판정 | 보완 3공고×4프로필 판정 | 보완 적격 재현 | 보완 잘못된 적격 | 보완 미확인 |
|---|---:|---:|---:|---:|---:|
| A · rc2 규칙 | 11/12 | 6/12 | 0/3 | 0/9 | 12/12 |
| B · rc4 규칙 | 12/12 | 10/12 | 1/3 | 0/9 | 8/12 |
| 이전 단서 제공 모델 응답 | 12/12 | 12/12 | 3/3 | 0/9 | 6/12 |
| C · 규칙 단서 없이 실행한 모델 | 미실행 | 11/12 | 3/3 | 0/9 | 5/12 |
| D · rc4 하이브리드 | 12/12 | 10/12 | 1/3 | 0/9 | 8/12 |

기존 표본에는 적격 정답이 없어 적격 재현율을 계산할 수 없습니다. 보완 표본에는 적격 3, 부적격 3, 확인 필요 2, 근거 충돌 4쌍과 본문·첨부가 충돌하는 공고 1건이 들어 있습니다. 동일 사업·동일 시점의 상충 규정은 출처 차원의 충돌로 표시하기로 예측 전에 결정했습니다. 확정할 수 없는 조건의 단일 정답 트리는 채점 범위에서 제외했습니다.

B·D는 두 공고의 원자 조건 3/3과 트리 2/2를 맞혔습니다. 그중 ‘재학생 또는 휴학생’ 공고의 OR 트리는 완전성 확인 단계에서 보류돼 두 적격자가 확인 필요로 남았습니다. D는 세 공고 모두 보완 요청을 생략했습니다. 이전 단서 제공 모델 응답은 보완 표본을 24.604초 동안 읽은 Work 세션에서 얻었고, D는 그 응답을 재사용했습니다. 별도 유료 API 호출은 0회이며 토큰 수·실제 모델 제공자 호출 수·비용은 계측할 수 없었습니다. 이 실험은 독립 성능이나 모델의 일반적 우위, 네이티브 클라이언트 L4를 입증하지 않습니다. [기존 패널 재채점](../../verification/rc4-quality/evaluation/previous.comparison.json) · [보완 패널 결과](../../verification/rc4-quality/evaluation/supplement.comparison.json) · [모델 실행 기록](../../verification/rc4-quality/evaluation/model-batch.json)

무단서 C는 이전 대화 이력을 받지 않은 Work 세션이 보완 표본을 17.319초 동안 읽고 예측한 결과입니다. 근거가 충돌하는 공고에서 졸업자를 부적격으로 판정해 사전 정답 1건과 달랐습니다. 양쪽 원문 모두 졸업자를 허용하지 않지만 이 실험은 같은 프로그램의 규정 충돌을 먼저 보고하도록 정답을 정했습니다. 모델에 그 정답이나 예측 사례를 알려주지 않았습니다. 기존 단서 제공 응답의 12/12와 비교한 차이에는 반복 1회의 모델 변동도 포함됩니다. 독립 표본의 비교는 두 잠금 파일을 예측 전에 완성한 뒤 실시합니다. 이 개발 재채점에서 입력·공통 프롬프트·정답은 이미 정해져 있었고 새 평가기 잠금은 별도로 보관했습니다. [무단서 모델 비교](../../verification/rc4-quality/evaluation/unassisted/comparison.json) · [원본 응답과 시간](../../verification/rc4-quality/evaluation/unassisted/batch.json)

이전 인하대 개발 공고 11건은 게시일 메타데이터를 적용하면 마감 11/11을 반환했고, 근거 상태는 VERIFIED 3건·PARTIAL 8건이었습니다. 본문만 쓴 결과는 7/11로 모두 PARTIAL입니다. 자격 발췌는 10/11, 반환 발췌의 원문 구간 확인은 10/10, 엄격 문자열 일치는 0/10입니다. 기존 자료에 전체 조건 트리와 개인별 판정 정답이 없어 그 정확도는 미측정입니다. [인하대 공고별 보관 기록](../../verification/v030rc4/inha-development-replay.json)

# 같은 원문에서 규칙, 실제 모델, 하이브리드 비교

합성 공고 4건과 별도의 인하대 개발 공고 2건을 사용했습니다. 합성 자료에는 근로 모집에 실제로 연결된 TXT 파일 1개와 확인용 가상 프로필 3개가 있습니다. 인하대 자료는 기존 11건의 ID를 정렬해 앞의 두 건을 택했고, 확보한 본문만 평가했습니다. 두 공고의 첨부 원본은 확보하지 못했습니다.

각 패널에서 ChatGPT Work의 GPT-6 기반 Codex가 고정한 원문과 인용 좌표를 읽고 JSON 한 배치를 직접 생성했습니다. 단독 추출 B는 그 필드와 판정을 그대로 채점합니다. 하이브리드 C는 동일 응답의 제안만 받아 원문과 대조하고 기존 규칙으로 자격을 계산합니다. 네 번째 합성 공고에서 첨부의 요건이 검토를 통과했습니다. 앞의 세 공고와 실제 두 공고에서는 규칙 엔진이 보완을 요청하지 않았습니다. 이 두 패널의 작업자는 추출할 때 정답과 이전 예측을 열지 않았습니다. 호스트가 표시한 모델 계열, 배치 처리 시간, 요청과 응답 지문을 남겼습니다. 정확한 라우팅 모델, 공급자 내부 호출 수, 토큰과 구독 비용은 관측할 수 없었습니다.

| 범위와 채점 단위 | 규칙 A | 실제 모델 B | 하이브리드 C |
|---|---:|---:|---:|
| 합성 필수 조건 트리 엄격 일치 | 4/4 | 4/4 | 4/4 |
| 합성 사용자 판단 일치 | 12/12 | 12/12 | 12/12 |
| 실제 2건에서 마감 제공 | 1/2 | 1/2 | 1/2 |
| 실제 반환 마감 중 동일한 시점 | 1/1 | 1/1 | 1/1 |
| 실제 반환 마감 중 문자열 엄격 일치 | 1/1 | 0/1 | 1/1 |
| 실제 공고 자격 발췌의 엄격 일치 | 0/2 | 0/2 | 0/2 |

모델이 반환한 UTC 시각과 기존 정답의 KST 시각이 같은 순간인지 별도로 대조했습니다. 실제 공고의 전체 필수 조건과 사용자 판정은 정답이 없습니다. 합성 사용자 판정 12개에는 정답이 적격인 사례가 없어 적격 기회 재현율을 이 시험에서 구할 수 없습니다. 실공고의 비교표는 세 방식 모두 요청받은 필드만 집계했습니다. 시급을 요청했지만 새 합성 근로 공고의 고정 정답에는 시급 항목이 없으므로 시급 추출 성능을 계산하지 않았습니다. 두 패널에서 하이브리드의 추가 이득은 관측하지 못했습니다.

## 합성 실험 재현

새 출력 폴더를 만든 뒤 저장된 모델 응답으로 채점 과정을 반복할 수 있습니다. 새 모델 실험에서는 새 배치 응답을 보관하고 재생 결과와 구별하세요. 아래 경로는 저장소 루트 기준입니다.

```sh
out=$(mktemp -d)
bench=benchmarks/scholarship
input="$bench/host-study.synthetic.inputs.json"
recording=verification/v030rc4/host-model/recording.json
python "$bench/prepare_host_packet.py" "$input" > "$out/request.json"
python "$bench/evaluate.py" predict --method rules --input "$input" --experiment-id rc4-host-study-synthetic --output "$out/rules.json"
for arm in llm hybrid; do
  python "$bench/evaluate.py" predict --method "$arm" --input "$input" --recording "$recording" --experiment-id rc4-host-study-synthetic --output "$out/$arm.json"
done
python "$bench/evaluate.py" compare --input "$input" --gold "$bench/host-study.synthetic.gold.json" --rules "$out/rules.json" --llm "$out/llm.json" --hybrid "$out/hybrid.json" --output "$out/comparison.json"
```

[프롬프트](host-study-prompt.md), [실험 지문과 시간](../../verification/v030rc4/host-model/experiment.json), [합성 결과](../../verification/v030rc4/host-model/synthetic-comparison.json), [실제 개발 공고 결과](../../verification/v030rc4/host-model/observed-comparison.json). 실제 원문 전체와 실공고 모델 응답은 저장소 밖에서 보관합니다.

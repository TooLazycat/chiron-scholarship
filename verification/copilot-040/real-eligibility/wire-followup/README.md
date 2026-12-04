# 보완 제안 스키마를 변경한 뒤의 모델 관측 D2

2026-12-04에 알려진 개발 공고의 보완 작업 5건을 새로운 Work Mode 모델 세션에 한 번에 전달했다. D1은 최초 실험의 하이브리드 D다. 같은 5개 작업에서 D2가 반환한 제안은 모두 종류별 필드 검사를 통과했다. 실제 자격 판정이 바뀐 쌍은 70개 중 0개였다. [사전등록](preregistration.json), [채점 결과](D2-scores.json)

| 첫 응답의 결과 | 최초 D1 | 후속 D2 |
| --- | ---: | ---: |
| 당시 모델에 제시한 JSON 스키마 통과 | 5/5 | 5/5 |
| 실제 엔진의 종류별 유효성 검사 통과 | 2/5 | 5/5 |
| 엔진이 근거를 독립 확인하여 채택 | 0/5 | 0/5 |
| 공고·프로필 판정 정답 | 39/70 | 39/70 |
| 팀의 원래 채점기에서 누락 판정한 조건 | 67/67 | 67/67 |

D2의 일곱 인용 중 네 곳에서 조건 해석을 반환했다. 네 해석 모두 엔진에서 원문 의미를 독립 확인할 수 없었고, 나머지 세 곳에서는 모델 자체가 판단을 유보했다. D2와 B, D2와 D1 각각에서 판정 개선·악화가 모두 0건이었다. 반환된 공고별 근거 필드도 10건 전부 같았다. 동일 표본에서 형식상 유효한 응답이 늘었지만, 이 한 번의 새 모델 응답으로 스키마 변경의 인과 효과나 기회 추천의 개선을 추정할 수 없다. [응답 원본](D2-raw.json), [관측 영수증](response-receipt.json)

D2 후보는 `deb3ce477c73554c78adce59bf9d2e0c2e119f3d`다. D1의 실험 드라이버, 지시문, 공고 본문 해시, 원문 인용과 작업 순서를 고정했다. D1에 제시한 패킷을 원래 해시로 재생한 뒤 모든 작업에서 `output_schema`만 달라졌음을 확인했다. 모델에는 정답과 이전 응답을 전달하지 않았다. 배포 모델 스냅샷, 추론 설정, 시드, 토큰 및 비용은 관측할 수 없었다. [같은 모델 지시문](../D-instructions.md), [D1에 실제 적용된 검증 결과](../D-validation.json), [두 스키마로 D1을 재생한 결과](../post-run-wire-replay.json)

다음 명령은 저장된 제품과 모델 응답으로 패킷의 SHA-256을 검증하고 팀의 원본 채점기를 실행한다. 설치된 개발 환경의 `jsonschema`를 사용한다. 모델 호출은 없다.

```sh
python verification/copilot-040/real-eligibility/wire-followup/replay.py --workdir /tmp/chiron-wire-followup --response verification/copilot-040/real-eligibility/wire-followup/D2-raw.json --output /tmp/chiron-wire-followup.json
cmp /tmp/chiron-wire-followup.json verification/copilot-040/real-eligibility/wire-followup/D2-scores.json
```

## 행정구역 판정을 반영한 제품 확인

최종 제품 `7fe10d73b2dfba644bbbfce0615ed1a69fb028f8`은 같은 보완 요청 5건을 원래 D2 패킷과 바이트 단위로 동일하게 발행했다. 이 커밋의 결정론적 B와 저장된 D1·D2 응답을 적용한 결과를 각각 해당 원래 실험과 비교했다. 세 비교 모두 판정 70개와 공고별 근거 필드 10건이 전부 일치했다. 팀 채점기의 D2 판정 정확도는 39/70, 조건 누락은 67/67이었다. [최종 제품 재생 영수증](final-region-replay.json)

```sh
python verification/copilot-040/real-eligibility/wire-followup/replay.py --workdir /tmp/chiron-wire-followup --region-commit 7fe10d73b2dfba644bbbfce0615ed1a69fb028f8 --response verification/copilot-040/real-eligibility/wire-followup/D2-raw.json --output /tmp/chiron-wire-region.json
cmp /tmp/chiron-wire-region.json verification/copilot-040/real-eligibility/wire-followup/final-region-replay.json
```

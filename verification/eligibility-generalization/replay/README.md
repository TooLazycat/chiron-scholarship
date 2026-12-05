# 개발 공고 10건의 판정 재현

같은 제품에서 공고 식별 정보를 평가기에 전달하면 44/70, 생략하면 39/70이었다. 인천대 인송장학금 2개 프로필과 충남대 인송장학금 3개 프로필에서만 결과가 바뀌었다. 제품은 원문 필수 조항을 사용할 때 공고 ID와 해당 조항에 붙은 원문 증명을 함께 확인한다. 과거 평가기의 기본 경로는 이 ID를 판정기에 넘기지 않아 5건을 모두 유보했다. [실행 기록](receipt.json)

## 엔진을 다시 실행한 결과

공개 개발 원문 10건과 합성 프로필 7개를 모든 실행에 그대로 사용했다. 70쌍 중 정답은 부적격 31개, 추가 확인 39개다. 8회 모두 잘못 확정한 적격과 부적격은 0건이었다.

| 제품과 정책 | 공고 식별 정보 생략 | 제품의 공고 식별 정보 전달 |
| --- | ---: | ---: |
| main `f9024f4` 기본값 | 39/70 | 44/70 |
| 팀원 실험 `dff9ae9` Off | 39/70 | 44/70 |
| 팀원 실험 `dff9ae9` Safe | 45/70 | 47/70 |
| 팀원 실험 `dff9ae9` Full | 51/70 | 52/70 |

같은 예측기와 채점기를 사용했다. `--product-notice-identity` 옵션은 공고 URL에서 만든 제품 키와 제목, 공식 URL을 판정기에 넘긴다. 다섯 쌍의 변동은 이 옵션 하나를 바꿔 확인했다. 옵션을 켠 main 결과의 공고별 예측 SHA-256은 `1b01ebd70419b3de7a7ad685264d14d420d17f25ee840dc158216ddf6ff7f193`으로, 보존한 공식 후보의 지문과 같다. 개발 기준 시각은 2026년 12월 4일 0시(한국 시각)다. 이 역사 평가 경로의 M08 자격 판정에는 현재 시각을 받는 인자가 없다. CLI가 기록한 실제 실행 시각은 점수 계산에서 제외한다. [보존된 후보 기록](../../final-041/baseline/candidate.json)

## 정책 시뮬레이션과 정답 조건식 실험

| 입력과 방법 | 일치 | 잘못된 부적격 |
| --- | ---: | ---: |
| P2. 엔진이 추출한 조건식에 팀원 정책 적용 | 64/70 | 0/39 |
| P3. P2에 기존 두 모델 기록에서 일치한 후보를 추가 | 63/70 | 2/39 |
| 오라클. 개발 정답 조건식을 넣고 P2로 평가 | 70/70 | 0/39 |

P2와 P3는 main의 공고 식별 정보 생략 실행에서 얻은 예측에 팀원의 고정 `policy.py`를 적용했다. P3은 같은 출처 구절에서 두 모델의 후보가 일치하고 숫자 및 종류 검사를 통과하면 추가 조건을 AND로 묶는 모의 정책이다. 숭실대 하나장학금에서 장애 당사자에게 적용되는 성적 면제 경로를 놓쳐 추가 확인이 정답인 두 쌍을 부적격으로 처리했다. 새 모델 호출은 0회이며 과거 응답의 요청 버전을 바꾸지 않았다. P2는 추출된 예외 값이 비어 있으면 진행하는데, 해당 값만으로 원문에 예외가 없다고 확인할 수 없다. Full 51/70과 P2 64/70은 판정 경로가 다르다. 독립 20건의 집계와 오라클은 정답 보관자 측 기록으로 남겨 뒀다. [팀원 시뮬레이션 코드](https://github.com/TooLazycat/chiron-scholarship/blob/dff9ae9f810b4a3cba9e3aeb4459e268e3fcc3df/verification/ineligible-gate-sim/policy.py)

## 재현 입력과 실행

아래 세 폴더를 준비한다. 개발 자료는 나열한 상대 경로의 파일만 가져오면 된다. 연구 스크립트는 파일별 SHA-256을 대조한 뒤 고정한 두 제품의 깨끗한 작업 트리에서 실행한다. 모든 프로필에 예측이 하나씩 있는지 확인하고 기존 채점기와 교차 검산한다.

| 폴더 | 고정한 커밋과 파일 |
| --- | --- |
| `main` | jhchoi0309/Project-CHIRON `f9024f41f2d3757095b15e35915ecac9878c7112` |
| `fork` | TooLazycat/chiron-scholarship `dff9ae9f810b4a3cba9e3aeb4459e268e3fcc3df` |
| `development` | 팀원 저장소의 `benchmarks/scholarship/real-notices/` 아래 파일. `5ca95c1548d5e4cb5c5f9648c507515739da7884`의 `development.real.inputs.json`, `development.real.gold.json`과 `353b7c280f986546dd7efb3a7dd5e2b8e9aee0a6`의 `candidate_verifier.py`, `blind-worker-2026-12-05/runA.recording.json`, `blind-worker-2026-12-05/runB.recording.json` |

```sh
python scripts/research_replay_eligibility.py --main /path/to/main --fork /path/to/fork --development /path/to/development --output replay.json
```

## 연구 후보의 기본 정책과 거절 증명 정책

후보 시험은 공고마다 원문을 한 번 추출해 같은 저장형 레코드와 같은 프로필을 두 번 평가한다. 두 실행 모두 `assess_readiness`에 한국 시각 2026년 12월 4일 0시를 전달한다. 원본 공고에는 ID, 제목, 공식 URL, 본문, 콘텐츠 형식이 있다. 첨부 원본, 원문을 관측한 시각과 해당 시각의 스캔 기록은 없다. 프로필의 학적, 학년, 소득과 성적 정보에도 학적을 확인한 시각이나 증빙 버전이 없다. `extract_detail(...).record.storage()`는 인용과 원문 해시를 돌려준다. 이 개발 원문으로 스캔 상태를 만들거나 평가일을 관측일로 채우지 않는다. 스크립트는 두 정책 평가 전후에 저장형 레코드의 해시를 확인한다.

```sh
python scripts/research_replay_candidate.py --engine /path/to/candidate --revision FULL_COMMIT_SHA --development /path/to/development --output candidate.json
```

최종 제품 후보 `de629d8`에서는 기본 정책이 44/70, 증명 정책이 39/70이었다. 인천대 2쌍과 충남대 3쌍의 올바른 부적격 판정을 증명 정책이 유보하면서 부적격 재현율이 5/31에서 0/31로 떨어졌다. 판단 유보는 65/70에서 70/70으로 늘었고, 잘못된 부적격은 두 정책 모두 0/39였다. 이 원문과 프로필로 발급한 거절 증명은 0개다. 학적 판본과 평가 학기 검사를 보강하기 전 `14062c5`에서도 같은 결과였다. [최종 후보 재현](candidate.json), [학적 판본 검사 전](candidate-14062c5.json), [같은 해의 미래 학기 제한 전](candidate-ed086ba.json)

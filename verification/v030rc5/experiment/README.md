# rc5 자격 판정 개발 실험

기존 회귀 표본에서 rc5는 재학생과 휴학생을 모두 찾아 적격 재현이 1/3에서 3/3으로 올랐다. 새 합성 표본에서는 실제 적격 6건 중 4건을 찾았다. 두 표본 모두 팀원의 독립 평가 20건과 분리했다.

| 표본 | 방법 | 판정 일치 | 적격 재현 | 잘못된 적격 확정 | 유보·충돌 |
|---|---|---:|---:|---:|---:|
| 기존 3개 공고 × 4명 | rc4 규칙 | 10/12 | 1/3 | 0/9 | 8/12 |
| 같은 표본 | rc5 규칙 | 12/12 | 3/3 | 0/9 | 6/12 |
| 같은 표본 | 실제 모델 단독, 기존 응답 재생 | 11/12 | 3/3 | 0/9 | 5/12 |
| 같은 표본 | rc5 하이브리드, 보완 요청 0/3 | 12/12 | 3/3 | 0/9 | 6/12 |
| 새 공고 9개 × 4명 | rc4 규칙 | 26/36 | 1/6 | 0/30 | 30/36 |
| 같은 표본 | rc5 규칙 | 29/36 | 4/6 | 0/30 | 27/36 |
| 같은 표본 | 실제 모델 단독 | 35/36 | 6/6 | 0/30 | 19/36 |
| 같은 표본 | rc5 하이브리드 | 29/36 | 4/6 | 0/30 | 27/36 |

적격 재현의 단위는 공고와 프로필 한 쌍이다. 잘못된 적격 확정의 분모는 정답이 부적격, 추가 확인, 근거 충돌인 쌍을 합친 수다. 마지막 열은 추가 확인과 근거 충돌을 합산한다. 실제 추천 목록에 실린 공고는 별도로 검사한다. [기존 회귀 결과](original.comparison.json) · [새 표본 결과와 혼동 행렬](development.comparison.json) · [추천 목록 검사](../recommendations-rc5.json)

## 실험 조건

새 표본은 닫힌 OR, 중첩 AND/OR, 미정 예외, 미확보 첨부, 공통·유형별 조건, 본문과 첨부의 충돌을 다룬다. 한 공고에는 실제 파서로 읽은 합성 TXT 하나가 있고, 다른 공고에서 언급한 파일은 입력에 없다. 공고 이름과 기관, 프로필, URL은 모두 가상이다. 정답 36개, 공고당 완전성, 보완 필요 유형, 개인정보 질문의 필요 여부를 예측 전에 해시로 고정했다. 새 표본의 필드별 발췌 정답은 비워 두었다. 여기서는 최종 판정과 출처 완전성, 질문 여부를 채점한다. [입력](development.inputs.json) · [판정 정답](development.gold.json) · [완전성·질문 기준](development.quality.json) · [사전 고정 기록](development.freeze.json)

두 제품에 같은 공고와 첨부, 프로필을 넣었다. 제품별 본문 추출과 첨부 파싱, 새 임시 SQLite 저장, 개인 판정 함수를 거친다. 하이브리드는 운영자용 검증에 통과한 제안만 해당 공고에 저장하고 DB에서 다시 읽어 판정한다. 결과 JSON의 `engine_checkout`은 실행 당시 체크아웃한 Git 커밋이다. `engine_uncommitted`와 `engine_source_sha256`에 당시 작업 트리의 변경 여부와 실제 실행한 Python 소스 지문을 함께 남겼다. `elapsed_seconds`는 CPU와 로컬 DB를 사용한 재생 시간이며, 실제 모델 세션 시간은 별도 기록이다. [평가 코드](../../../benchmarks/scholarship/adaptive_study.py)

## 보완이 도움이 된 범위

새 표본에서 출처 완전성 일치는 rc4 6/9, rc5 8/9였다. rc5가 개인 정보를 물어야 할 때 물었는지에 대한 일치는 35/36이었다. 질문이 필요한 4쌍 중 3쌍에 질문했고, 질문이 불필요한 32쌍에는 묻지 않았다. 질문 문장의 품질이나 실제 사용자가 답한 뒤의 해결률은 이번 지표의 범위 밖이다. rc4의 결과에는 이 질문 목록이 없어 해당 지표의 분모가 0이다.

rc5는 새 공고 9개 중 3개에 보완을 요청했다. 사전에 명확하고 단순하다고 분류한 출처에서는 0/2였다. 입력에 분석할 자료가 있는 복합 공고에서는 1/2, 추가 공식 발표를 기다려야 하는 등 외부 근거가 더 필요한 공고에서는 2/5였다. 실제 모델은 후자의 두 건에 규칙을 제안하지 않았다. 나머지 한 건에서는 번호로 나눈 재학·휴학의 선택 조건을 정확히 제안했지만, 검증기가 표제와 목록의 완전성을 입증하지 못했다. 따라서 개발 표본의 36개 판정 중 모델 보완으로 바뀐 결과는 0개였다. 적격 누락 2건과 개인 질문 누락 1건은 모두 이 공고에 남았다. 모델 단독의 오답 1건은 공식 문서끼리 충돌했는데도 졸업생에게 부적격을 확정한 사례다.

별도 작동 시험에서는 표제가 명시된 닫힌 목록을 사용했다. 같은 실제 모델의 OR 제안을 검증·저장한 뒤 재학생과 휴학생이 적격, 졸업생이 부적격으로 바뀌었다. 학적 미입력자는 추가 확인을 유지했다. 같은 응답에서 휴학 선택지만 연구자가 삭제한 음성 대조군은 `CONFLICTING_EVIDENCE`를 반환했고 DB 저장 건수는 0이었다. 이 한 공고는 위 성능표의 분모에 포함하지 않았다. [원문](review-control.inputs.json) · [실제 제안과 결과](control.rc5.json) · [의도적으로 축소한 제안](control.single-branch.json) · [거부 결과](control.single-branch.result.json)

## 실제 모델과 사용량

새 표본의 모델 단독 시험은 별도 Work 세션에서 원문 전체, 첨부 내용, 가상 프로필만 보고 한 배치로 수행했다. 9개 공고를 처리하는 데 60초가 걸렸다. 하이브리드 시험은 대화 이력을 공유하지 않은 별도 Work 세션에서 보완 대상으로 고른 개발 공고 3개와 작동 시험 1개를 한 배치로 처리해 8초가 걸렸다. 이 세션은 공고 원문과 근거 위치를 받았고 개인 프로필과 채점 기준은 전달받지 않았다. 실제 보완 제안은 원문 응답 그대로 제품 검증기에 넣었다. 기존 3건의 모델 단독 열에는 rc4 시험에서 보관한 원문 전용 응답을 사용했다. 모델 호출 조건과 입력 건수가 달라 두 시간을 제품 간 속도 비교에 사용하기 어렵다. 외부 유료 API 호출은 0회였고 공급자의 내부 요청 수, 토큰, 비용, 정확한 모델 스냅샷은 확인할 수 없다. [모델 단독 기록](neutral.batch.json) · [하이브리드 기록](hybrid.batch.json) · [모델 제안 원본](hybrid.response.json) · [기존 모델 기록](../../rc4-quality/evaluation/unassisted/batch.json)

## 같은 판정 재생하기

저장소 최상위에서 CHIRON의 평가 의존성이 설치된 Python으로 실행한다. rc4 소스가 이미 있다면 첫 명령을 생략하고 해당 경로를 사용한다. 출력은 새 파일에만 쓴다.

```sh
out=$(mktemp -d)
git worktree add --detach "$out/rc4" 1069369ab65fe3def0ab51fe616a759306e65278
study=benchmarks/scholarship/adaptive_study.py
panel=verification/v030rc5/experiment

python "$study" capture --engine-root "$out/rc4" --input "$panel/development.inputs.json" --output "$out/rc4.json"
python "$study" capture --engine-root . --input "$panel/development.inputs.json" --proposals "$panel/development.proposals.json" --output "$out/rc5.json"
python "$study" compare --input "$panel/development.inputs.json" --gold "$panel/development.gold.json" --quality "$panel/development.quality.json" --freeze "$panel/development.freeze.json" --baseline "$out/rc4.json" --candidate "$out/rc5.json" --model "$panel/neutral.recording.json" --output "$out/comparison.json"
```

새 보완 입력을 만들 때는 `capture`의 `--proposals`를 빼고 새 경로에 `--packet`을 지정한다. 이 파일과 [보완용 프롬프트](proposal-prompt.md)를 추출 담당자에게 전달한다. 정답, 비교 결과, 사용자 프로필을 보완 담당자에게 넘기지 않는다. 모델 단독 시험에는 [원문 전용 프롬프트](../../../benchmarks/scholarship/neutral-model-prompt.md)와 [가공 전 모델 입력](neutral.request.json)을 사용한다. 팀원이 관리하는 20건은 별도 [독립 평가 절차](../../../benchmarks/scholarship/RC4-INDEPENDENT.md)를 따른다.

# RC6 문서 구조·지원 자격 개발 실험

이 실험은 한 공고에 합성 사용자 네 명을 각각 대입했다. RC5에서 사용한 9개 공고 36판정은 회귀 자료다. 새로 작성한 13개 공고 52판정은 제품 수정 전인 2026년 12월 2일 00:30:28 KST에 입력, 판정 정답, 트리 및 인용 좌표를 고정했다. 두 표본 모두 개발 자료다. 팀원이 관리하는 독립 장학금 20건은 이 실험에 사용하지 않았다.

## 무엇을 비교했나

- A는 제품 커밋 `a8030068e379dba4885b11a1c6a3f74e0caa91e6`에서 추출한 규칙의 판정이다. B와 D는 같은 RC6 소스에서 나온다. 세 경로는 실제 수집 파서로 캡처를 읽어 빈 SQLite에 저장한 뒤 같은 네 프로필을 대조한다.
- C는 원문을 읽은 Work 모델의 판정이다. 새 표본에서는 모델이 상위 대화와 정답에 접근하지 않고 본문, 첨부 텍스트와 네 합성 프로필만 받았다. 이전 36판정에는 당시 보존한 실제 모델 응답을 같은 정답으로 재채점했다.
- D는 보완이 필요한 공고에 한해 다른 Work 모델 세션에 같은 공개 원문과 제품이 만든 과업을 보냈다. 모델은 원문과 후보 조건만 다루며 프로필을 받지 않는다. CHIRON이 검증과 SQLite 반영 여부를 결정하고 프로필별 판정을 다시 계산했다.
- 재시도 없이 신규 C 한 배치에 44초, D 한 배치에 12초가 걸렸다. 이는 단일 세션 관측값이다. 외부 유료 API 호출은 0회다. 공급자가 처리한 내부 호출 횟수, 세부 모델 스냅샷, 토큰과 비용은 관측할 수 없었다.

## 이전 9개 공고

| 지표 | RC5 규칙 | RC6 규칙 | 모델 단독 | RC6 하이브리드 |
|---|---:|---:|---:|---:|
| 최종 판정 일치 | 29/36 | 32/36 | 35/36 | 32/36 |
| 적격 회수 | 4/6 | 6/6 | 6/6 | 6/6 |
| 잘못된 적격 확정 | 0/30 | 0/30 | 0/30 | 0/30 |
| 잘못된 부적격 확정 | 0/26 | 0/26 | 1/26 | 0/26 |

RC6는 갈대 공고의 번호형 OR에서 재학생·휴학생 두 명을 적격으로, 졸업생 한 명을 부적격으로 판정했다. 나머지 오차는 기존에 부적격으로 표시한 단풍 공고 졸업생, 붓꽃 공고 휴학생·졸업생, 민트 공고 졸업생 총 4명에게 확인을 요청한 결과다. 단풍은 특별 선발과 제외 조항, 붓꽃은 거주 요건이 적힌 첨부, 민트는 유형별 자격 범위가 남아 있다. 적격 판정을 유보할 이유와 이미 확인한 필수 학적만으로 부적격을 확정할 수 있는지는 각각 검토해야 한다. 과거 정답을 보존했다. 이 9개 공고에서 RC6의 모델 보완 요청은 0건이다.

## 신규 13개 공고

| 지표 | RC5 규칙 | RC6 규칙 | 모델 단독 | RC6 하이브리드 |
|---|---:|---:|---:|---:|
| 최종 판정 일치 | 24/52 | 30/52 | 46/52 | 30/52 |
| 적격 회수 | 0/12 | 3/12 | 12/12 | 3/12 |
| 잘못된 적격 확정 | 0/40 | 0/40 | 2/40 | 0/40 |
| 잘못된 부적격 확정 | 0/36 | 0/36 | 0/36 | 0/36 |
| 정답이 확정된 단위 중 확인 필요로 유보 | 28/28 | 22/28 | 0/28 | 22/28 |
| 공고별 완전성 일치 | 5/13 | 7/13 | 13/13 | 7/13 |
| 전체 조건 트리 일치 | 0/8 | 2/8 | 5/8 | 2/8 |
| 논리 연산과 하위 조건 유형의 구조 일치 | 0/8 | 2/8 | 5/8 | 2/8 |
| 반환한 개별 조건의 정확도 | 0/9 | 4/11 | 14/17 | 4/11 |
| 개별 조건 회수 | 0/17 | 4/17 | 14/17 | 4/17 |
| 반환한 노드 근거 위치 일치 | 0/0 | 13/15 | 21/27 | 13/15 |
| 정답 노드 근거 위치 회수 | 0/24 | 13/24 | 21/24 | 13/24 |

완전성 검사는 각 공고의 전체 필수 조건이 닫혔는지를 묻는다. 완전한 트리 정답을 지정한 8건에서만 구조·개별 조건·근거 위치를 채점했다. AND/OR의 자식 순서는 무시하고 연산, 중첩, 개별 조건의 값과 기준 학기는 보존했다. 개별 조건 자체의 형식과 값을 채점할 때 연결 연산은 별도 항목에서 측정했다. 제품이 명시적으로 반환한 `unparsed` 조건은 반환 분모에 포함했다. 근거 좌표는 소스 판본·문서·조건 노드와 해당 인용의 실제 시작·끝을 대조했다. 더 긴 인용을 인정하는 범위는 정답 인용의 양끝을 포함하며 길이 차이가 16자 이내인 경우다. 해당 위치가 확인되지 않은 반환값도 정확도 분모에 남겼다. 분모가 0인 결과의 비율은 계산하지 않는다.

규칙은 은빛 공고의 OR와 호박 공고의 AND를 회수했다. 완전한 HTML 목록, 명시적 제외와 우대의 분리, 본문·첨부에 흩어진 조건, 정정 전후 범위 같은 사례에는 유보가 남았다. 모델 단독은 적격자 12명을 모두 찾았지만 세 번째 필수 항목과 추가 제출 조건을 확보하지 못한 비취 공고에서 2명을 적격으로 확정했다. 프로그램을 먼저 골라야 하는 부싯돌 공고에서는 네 명 모두 `NOT_APPLICABLE`을 반환했다. 고정 정답은 프로그램 선택 전 공고 전체를 묻는 범위에서 `NEEDS_VERIFICATION`이다.

## 모델 보완이 달라지게 한 판정

RC5는 신규 13건 모두에 보완을 요청했다. RC6는 4/13건을 요청했다. 미리 외부 자료가 필요한 것으로 분류한 3건의 요청은 3/3에서 0/3으로 줄었다. 한편 원문이 있는 중첩 목록을 외부 자료 필요로 분류한 삼나무 공고는 현재 라우팅의 한계다.

| 공고 | 실제 모델이 돌려준 내용 | 제품 반영 |
|---|---|---|
| 자작 | 재학생 또는 휴학생 | 단일 섹션이 `RULE_UNPARSED`로 남아 근거 노드 0개, 개별 제안과 공고 모두 `NEEDS_VERIFICATION` |
| 부싯돌 | 유형 표 머리글에서 공통 조건을 읽을 수 없어 null | `TABLE_SCOPE_UNRESOLVED`와 `SCOPE_UNCLEAR` 유지 |
| 산호 | 본문의 재학생과 첨부의 직전 학기 12학점 이상 | 첨부 12학점은 개별 `CORROBORATED`, 본문 학적은 `NEEDS_VERIFICATION`. 공고 범위에는 `EXCEPTION_UNRESOLVED` 유지 |
| 마노 | 정정 후 재학생만 허용 | 종전·정정 구간을 합친 제안의 근거가 `RULE_UNPARSED`이고 전체 범위가 `PARTIAL`로 유지 |

실제 응답의 제안 의미를 고정한 원문과 사후 대조했다. 반환한 값 4건의 의미가 원문에서 확인됐다. 개별 의미 대조에서 1/4건을 확인했고 3/4건을 유보했다. 공고에 저장된 값은 0/4였다. 머리글에서 판단을 유보한 1건은 별개다. 이 배치에 잘못된 비어 있지 않은 제안은 없어서 잘못된 제안 승인율은 0/0이다. 사용자 판정에서 B에서 D로 개선된 건수는 0/52다. 이 표본에서는 모델 보완을 추가하는 이득을 확인하지 못했다.

## 재현

[동결 지문](freeze.json), [중립 모델 입력 기록](neutral.batch.json), [보완 모델 입력 기록](hybrid.batch.json), [보완 제안 의미 대조](claim-adjudication.json)에서 단계별 원본을 연결한다. `python -I`로 실행해 외부의 `PYTHONPATH`나 설치된 다른 CHIRON 소스가 들어오는 일을 방지한다. 다음 예시는 저장소 루트에서 실행하며, `RC5`와 `RC6`에는 해당 제품 커밋을 체크아웃한 경로를 지정한다. `mktemp`는 기존 측정 기록을 덮어쓰지 않도록 새 출력 디렉터리를 만든다.

```sh
RUN=$(mktemp -d)
P=verification/v030rc6/experiment
OLD=verification/v030rc5/experiment
T=benchmarks/scholarship/rc6_study.py
python -I "$T" capture --engine "$RC5" --input "$P/development.inputs.json" --output "$RUN/rc5.json"
python -I "$T" capture --engine "$RC6" --input "$P/development.inputs.json" --packet "$RUN/new.requests.json" --proposals "$P/proposals.json" --output "$RUN/rc6.json"
python -I "$T" compare --input "$P/development.inputs.json" --gold "$P/development.gold.json" --structure "$P/structure.gold.json" --freeze "$P/freeze.json" --baseline "$RUN/rc5.json" --candidate "$RUN/rc6.json" --model "$P/neutral.response.json" --model-receipt "$P/neutral.batch.json" --proposals "$P/proposals.json" --adjudication "$P/claim-adjudication.json" --output "$RUN/comparison.json"
python -I "$T" capture --engine "$RC6" --input "$OLD/development.inputs.json" --proposals "$P/original.proposals.json" --output "$RUN/rc6.original.json"
python -I "$T" regression --input "$OLD/development.inputs.json" --gold "$OLD/development.gold.json" --baseline "$P/rc5.original.json" --candidate "$RUN/rc6.original.json" --model "$OLD/neutral.response.json" --model-receipt "$OLD/neutral.recording.json" --output "$RUN/original.comparison.json"
```

위 명령은 기록된 실제 모델 출력을 재생한다. 새로운 모델 실험을 하려면 판정 정답과 이전 응답을 공개하지 않은 세션에서 중립 요청과 보완 요청을 각각 전달하고, 원시 응답과 실행 지문을 새 경로에 기록한다.

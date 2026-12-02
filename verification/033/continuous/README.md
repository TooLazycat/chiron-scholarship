# M17 동일 입력의 제품 간 비교

제품별 예측기는 Git 커밋에서 소스와 설정을 추출해 새 임시 DB에 공개 자료와 합성 진단을 넣는다. 예측 과정에서는 정답 파일을 열지 않는다. 채점기는 입력과 정답을 각각 정규화하고 SHA-256을 계산한다. 두 실행의 입력, 시험 코드, 모델 호출 방식, 설정 및 환경이 일치해야 사례별 정정과 악화를 집계한다. 한쪽이라도 미실행한 사례는 분모에서 제외한다. 단일 프로세스 RSS는 호출한 하위 프로세스의 최대 메모리까지 합산한 값이 아니다.

[시험 입력](inputs.json), [개발 정답](gold.json), [재실행한 기준 예측](before-3d023ae.json), [신규 예측](after.json), [쌍별 채점 결과](comparison.json). 최초 [기준 예측](before.json)은 변경하지 않고 보존한다.

이번 쌍별 비교의 기준 제품은 `7a23d3e`, 후보는 `3d023ae`다. 두 합성 범위의 정답은 2/6에서 6/6으로 바뀌었고 악화는 0건이다. 주최 측 빌더와 팀 보관 정답 두 항목은 실행하지 않아 분모에서 제외했다. 이 결과에는 뒤이은 수집기 수정 `5a8a5d1`이 포함되지 않는다.

비교기 `14f53f6`은 실제 모델 호출과 응답 재생에 모델명, 버전, 비어 있지 않은 설정을 요구하고 두 실행의 값을 대조한다. 재생에는 응답 파일의 SHA-256도 요구해 각 실행 기록에 보존한다. 두 파일의 지문은 달라도 된다. 이는 제출한 지문의 형식과 설정 일치를 확인하는 절차다. 기록된 지문이 실제 응답 파일에서 계산됐는지, 모델 호출이 일어났는지 자체적으로 증명하지는 않는다. 모델 미사용 비교는 기존 형식을 유지한다. [회귀 사례](../../../tests/test_paired_evaluation.py)

변경 전에는 모델명이 없는 실제 호출과 재생, 서로 다른 모델 버전이 같은 조건의 비교로 통과했다. 변경 후 해당 입력을 거절했고 기존 모델 미사용 고정 비교는 수정 4건, 악화 0건, 미실행 2건으로 유지됐다. Mac Python 3.14.7과 MCP 환경에서 전체 653개 시험 중 651개 통과, 2개 생략, 실패 0개를 기록했다.

외부 도구로는 모델, 데이터와 파라미터 및 결과물을 기록하는 [MLflow 실험 추적](https://mlflow.org/docs/latest/ml/tracking)을 검토했다. 로컬 비교기의 입력 검증에 필요한 최소 변경을 우선 적용했으며 MLflow를 설치하거나 같은 입력에서 실행 성능을 비교하지 않았다.

```sh
python verification/033/continuous/observe.py 7a23d3e > /tmp/chiron-before.json
python verification/033/continuous/observe.py HEAD > /tmp/chiron-after.json
python benchmarks/evaluation/paired.py verification/033/continuous/inputs.json verification/033/continuous/gold.json /tmp/chiron-before.json /tmp/chiron-after.json
```

개발용 빌더 및 운영자 패널에 이 공통 비교기를 적용했다. 다른 엔진의 과거 평가 형식과 별도 표본은 해당 실험 원본을 보존했다. 팀원 장학금 20건과 주최 측 실제 빌더는 별도 미실행 항목이다.

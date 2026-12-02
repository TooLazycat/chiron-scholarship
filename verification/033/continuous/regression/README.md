# M17 알고리즘별 회귀 검사

같은 예측 두 벌을 앞뒤로 비교했다. `7a23d3e`에서 `508712a`로 바꾸면 실행한 6건에서 권고 검토 3건과 빌더 계약 1건이 개선됐다. 제품 순서를 바꾸면 기존 비교기도 악화 4건을 JSON에 적었지만 명령은 성공으로 종료했다. 새 옵션 `--check-regressions`는 정방향 비교에서 종료 코드 0, 역방향에서 1을 반환한다. 어느 알고리즘의 어떤 사례가 악화됐는지도 함께 기록한다. [정방향 결과](forward.json), [역방향 결과](reverse.json)

알고리즘 이름은 예측 전에 [입력](inputs.json)에 기록했다. 비교할 때 [이전 제품](v032.json)과 [복원 후 제품](recovered.json)의 입력과 예측기 지문을 대조한다. 점수에 쓴 정답은 [기존 개발용 정답](../gold.json)이다. 외부 빌더와 보관자 평가 두 항목은 양쪽에서 미실행이므로 6건의 분모에서 제외했다. 제품 순서를 되돌린 시험은 회귀 검출기의 동작을 확인하기 위한 것이다.

개선과 악화가 한 건씩 발생해 전체 정확도가 같아도 악화를 보고한다. 기존 관측이 사라지거나, 이름을 붙인 알고리즘에 비교 가능한 쌍이 하나도 없거나, 알고리즘을 전혀 지정하지 않으면 검사가 실패한다. 관측 실행기는 등록된 작업과 분류가 일치하는지 확인하고 각 사례에 별도 데이터 폴더를 사용한다. 응답 재생에서는 두 실행이 선언한 응답 지문도 일치해야 한다. 지문 계산은 예측 실행기가 담당한다. 실제 모델을 새로 호출한 비교에는 모델 응답의 변동도 포함되므로 보고서의 알고리즘 이름만으로 원인을 확정할 수 없다. [회귀 사례](../../../../tests/test_paired_evaluation.py)

[원본 이력 복원 절차](../../../../checkpoints/v0.3.3/README.md#복원)에 따라 만든 저장소 루트에서 실행한다. 같은 두 예측을 반대로 넣으면 회귀 검사의 실패 경로를 확인할 수 있다.

```sh
python verification/033/continuous/observe.py 7a23d3e --inputs verification/033/continuous/regression/inputs.json > /tmp/chiron-v032.json
python verification/033/continuous/observe.py 508712a --inputs verification/033/continuous/regression/inputs.json > /tmp/chiron-recovered.json
python benchmarks/evaluation/paired.py --check-regressions verification/033/continuous/regression/inputs.json verification/033/continuous/gold.json /tmp/chiron-v032.json /tmp/chiron-recovered.json
```

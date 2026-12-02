# M16 피드 오류와 거절한 후보 확인

`a905d4e`에서 합성 RSS 한 건을 중간에서 잘라 수집기에 넣고, 같은 임시 공개 DB에 미등록 오류 코드 한 건을 더 저장했다. 진단 모니터는 스캔 2개를 처리했고 RSS에 대해서만 `FEED_PARSE_FAILED`를 기록했다. 기본 카탈로그의 defusedxml 0.7.1에는 고정 공개 표본 비교를, feedparser 6.0.14에는 수동 검토를 배정했다. 계획에 나온 후보의 출처, 개정 지문, 버전, 라이선스, 대체 경로는 아래 결과에서 확인할 수 있다.

| 환경 | 고정 평가기의 결과 | 후속 조치 |
|---|---|---|
| defusedxml 미설치 | `CANDIDATE_UNAVAILABLE` | 평가 환경 확인 |
| 검토한 defusedxml 0.7.1 설치 | `NO_MEASURED_GAIN` | 기본 파서 유지 |

같은 임시 DB에서 운영자 검토로 defusedxml을 거절한 뒤, 해당 저장소와 새 저장소 이름을 포함하는 합성 GitHub 응답을 제공했다. 거절한 출처는 후보에 다시 들어가지 않았다. 새 이름은 검토할 메타데이터로만 남았다. 미등록 진단을 직접 요청한 경우 공급자 요청은 0건이었다. 두 환경 모두 외부 네트워크 요청과 설치는 0건이었다. 이번 비교는 새로운 피드 집합에서 일반 성능을 측정하지 않았다. [분류와 승인 절차](../../../../docs/modules/discovery-and-recovery-algorithms.md), [이전 실제 수집 경로 재생](../../../032-next/registry/README.md)

저장소 루트에서 `PYTHONPATH=src:. python3.12 verification/033/technology/routing-smoke/check.py`로 실행한다. 검토한 배포물이 있는 환경에서는 같은 명령의 Python 실행 파일만 교체한다. [재현 코드](check.py), [기본 환경](core.json), [검토한 파서가 있는 환경](with-reviewed-parser.json)

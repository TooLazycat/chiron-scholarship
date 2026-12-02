# M16 후보 평가와 권고 변경

운영자는 고정한 PyPA 권고 자료에서 설치 버전별 결과를 만든 뒤 `skill-advisory pypdf REPORT`로 로컬 공개 DB에 반영한다. 후속 변경은 직전 개정을 `--previous`에 지정한다. 평가 중에 권고가 바뀌면 기존 결과는 `SUPERSEDED`로 남는다. 영향이 확인됐거나 조사 범위가 불명확한 권고가 있으면 해당 후보의 무인 비교와 운영 승인 전환을 차단한다. 해제 뒤에는 운영자가 다시 심사한다. 현재 이 절차가 다루는 두 후보는 pypdf와 defusedxml이다.

공개 PyPA 저장소 스냅샷 `4ce8decc63bec36f165a8e1ff3293f2db708c4e9`에서 배포 및 비교 후보 31개 버전을 확인했다. 134개 권고 대조에서 범위 밖 133개, 철회 1개였다. defusedxml은 이 스냅샷에 패키지 디렉터리가 없었다. 신규 개정, 동시 평가 중의 변경, 차단과 해제는 합성 권고로 시험했다. 제품과 실제 시험에 사용한 지문, 경과 시간, 결과는 아래 기록에 있다. [공개 스냅샷 대조](pypa-review.json), [재현 코드](../continuous/observe.py), [경합 회귀](../../../tests/test_skill_advisories.py), [PyPA 권고 원본](https://github.com/pypa/advisory-database/tree/4ce8decc63bec36f165a8e1ff3293f2db708c4e9), [OSV 형식](https://ossf.github.io/osv-schema/)

관측한 오류 횟수가 많은 순서로 후보를 검토하고 동일 후보의 격리 평가를 한 번 예약한다. 출처, 버전, 라이선스, 설치되지 않았을 때의 대체 경로를 계획에서 확인할 수 있다. 공개 GitHub 메타데이터 탐색은 기존 운영자 명령의 선택 기능이다. 발견한 저장소가 실행 명령을 제공할 수 없으며 이번 변경으로 추가 승인한 외부 패키지는 없다.

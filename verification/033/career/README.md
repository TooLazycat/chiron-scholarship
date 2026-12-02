# 확인한 역량을 지원서 문항에 배정하는 실험

v0.3.2 제품 `7a23d3e`의 체크포인트 `951d887`과 v0.3.3 개발 소스를 비교했다. 두 실행은 같은 합성 경험, 같은 문항과 정답을 사용한다. 각 실행은 임시 개인 SQLite에 합성 계정을 만들고, 새 공고에 문항을 저장한 후 실제 `Chiron.prepare`가 생성한 초안의 첫 주장과 경험 ID를 읽었다. 경험에 안정적인 시험용 ID를 부여해 기존 방식의 동점 처리도 재현할 수 있다.

| 평가 항목 | v0.3.2 | v0.3.3 개발 |
| --- | ---: | ---: |
| 개발 문항에서 허용한 경험 또는 보류 선택 | 5/8 | 8/8 |
| 다른 역량과 프로젝트로 만든 전이 문항에서 허용한 경험 또는 보류 선택 | 2/8 | 8/8 |
| 모든 문항의 정답과 서로 다른 경험 수를 동시에 충족한 지원서 | 2/8 | 8/8 |
| 근거가 없는 문항에 경험을 잘못 배정 | 2/4 | 0/4 |
| 기존 회귀 문항의 첫 경험과 첫 근거 필드 적중 | 10/10 | 10/10 |
| 기존 회귀의 무관한 문항에 경험을 잘못 배정 | 0/5 | 0/5 |
| 기존 검토기의 근거가 있는 주장 승인 / 근거가 없는 주장 승인 | 3/3, 0/6 | 3/3, 0/6 |

전이 문항은 개발 패널과 함께 변경 전에 고정했다. 두 패널 모두 합성이며 같은 평가 설계를 공유한다. 실제 지원서에 대한 일반화, 글의 품질, 문항별 채용 성과와 LLM의 성능은 측정하지 않았다. 팀 독립 장학금 20건, 실제 사용자 자료 및 모델 호출을 사용한 건수는 모두 0이다. [고정 패널](panel.json), [기준 실행](baseline.json), [후보 실행](candidate.json), [기존 패널 기준](legacy-baseline.json), [기존 패널 후보](legacy-candidate.json)

## 원인과 변경

기존 코드는 동점일 때 경험 ID로 문항마다 같은 경험을 골랐다. 팀에서 쓴 기술이 개인 역량 문항에도 선택되었고, 공통 단어 분리기는 `C++`와 `C#`의 차이를 잃었다. 새 선택기는 사용자가 확인한 역량명, 본인의 역할과 행동, 개인 성과 등에서 근거를 찾는다. 같은 한국어 역량의 띄어쓰기는 정규화한다. 승인한 역량과 문서 인용이 있는 역량을 자료 색인에서 따로 확인할 수 있다. 그룹의 각 역량은 기존 SQLite의 경험 버전과 사실 ID를 가리킨다. 새 그래프 DB를 도입할 만한 다단계 질의나 대규모 부하는 이번 패널에서 발견하지 못했다. 서로 다른 계정, 수정 전후의 역량과 원문 인용, 변경 후 이전 초안의 상태를 서비스 회귀에서 검사했다. [서비스 회귀](../../../tests/test_application_allocation.py), [SQLite 관계 제약 문서](https://www.sqlite.org/foreignkeys.html)

여러 문항의 최고점 경험들을 이분 그래프의 간선으로 삼았다. 증가 경로를 따라 동점 경험을 재배정하면 한 문항에만 쓸 수 있는 경험을 다른 문항이 먼저 차지해도 복구할 수 있다. 한 경험만 각 문항에 적합하면 다시 사용하고, 근거가 없으면 보류한다. 3문항과 3경험에서 가능한 512가지 간선 조합을 전수 대입해 선택한 서로 다른 경험 수가 최적값과 일치하는지 확인했다. SciPy의 최대 이분 매칭은 같은 최적화 문제를 다룬다. 이 변경은 작은 그래프에서 표준 라이브러리 큐와 기존 저장소를 사용한다. 대규모 그래프의 속도나 SciPy와의 실행 시간 차이는 측정하지 않았다. [SciPy 최대 이분 매칭](https://docs.scipy.org/doc/scipy/reference/generated/scipy.sparse.csgraph.maximum_bipartite_matching.html)

기존 레지스트리의 `im-poet` 0.8.2.3은 자기소개서 문체 편집을 지원한다. 설치본의 `VERSION.json`과 MIT 라이선스를 읽고 `SKILL.md`의 SHA-256 `7f146a90eccfd1084e498a41c2b1b93e5691e5ef531cc3c7c793b95eee633fe6`를 대조했다. 사용자가 별도로 요청한 편집본은 현행 `review_application_draft`에서 검토할 수 있다. 자연스러운 의역의 사실 보존을 자동 확인하는 평가는 남아 있다. 제품 연동 상태를 바꾸거나 스킬을 실행한 횟수는 0이다. [고정 커밋](https://github.com/jhchoi0309/im-poet/commit/8a4059164c9750c55cdde4848d67f71640e7bec7), [기존 레지스트리](../../../configs/skill_registry.json)

## 재현

[원본 이력 복원 절차](../../../checkpoints/v0.3.3/README.md#복원)에 따라 만든 저장소 루트에서 실행한다. 첫 명령의 `../chiron-032-next`는 기준 커밋 `951d887`의 별도 체크아웃 경로다.

```sh
python3.12 -I -B verification/033/career/compare.py ../chiron-032-next/src
python3.12 -I -B verification/033/career/compare.py src
python3.12 -I -B verification/prebuilder-oss/personal/compare.py src chiron
PYTHONPATH=src python3.12 -m unittest tests.test_application_allocation tests.test_career_question_evidence tests.test_draft_evidence_lifecycle tests.test_personal tests.test_application_provenance tests.test_personal_intelligence_rc4
```

새 비교는 macOS arm64, Python 3.12.16, SQLite 3.54.1에서 16문항을 실행했다. 전체 실행 중 최대 RSS는 기준 43,466,752바이트, 후보 43,614,208바이트였다. 임시 DB 생성과 초안 저장을 포함해 각각 0.1707초, 0.1712초가 걸렸다. 두 값은 단회 관측이다. 입력, 정답, 비교 스크립트와 제품 모듈의 SHA-256은 실행 JSON에 기록했다. 42개 관련 회귀 시험은 Python 3.12와 3.14에서 각각 통과했다.

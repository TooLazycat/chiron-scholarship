# v0.3.0rc3 개발 검증

## 수정 전 기준

2026년 12월 1일 MacBook Air M1에서 rc2 태그 `3a542a6`을 격리 설치해 377개 중 375개 통과와 OS 전용 생략 2개를 재현했습니다. 공개 공고 ID와 대표 URL 218쌍, REST 3개 경로, stdio와 Streamable HTTP 각각의 공개 도구 7개를 확인했습니다. [입력과 지문](baseline-rc2-inputs.json), [장비 측정](baseline-rc2-device.json)

DOCX로 만든 개발 사례에서는 A 유형 행의 ‘지원 자격’과 B 유형 행의 ‘휴학생’이 합쳐져 rc2가 전체 공고의 자격을 ‘B 유형 휴학생’으로 반환했습니다. rc3는 두 행의 셀 위치를 보존하고 해당 표의 자격 판정을 검토 상태로 남깁니다. [회귀 시험](../../tests/test_scholarship_tables.py)

## 자격과 추천

- 개발용 조건 20건은 rc2 10/20, rc3 20/20입니다. 별도의 합성 학생 평가에서는 3개 공고와 3개 프로필의 9개 판정을 대조했습니다. 적격 학생이 있는 보충 패널의 1차 결과와 사후 수정 결과를 나눴습니다. [조건](eligibility.json), [첫 비교](scholarship/development.synthetic.comparison.json), [보충 패널 첫 비교](scholarship/recall-v1.synthetic.comparison.json), [사후 수정 결과](scholarship/post-fix-development/)
- 추천의 최초 탈락은 관련도 0점을 버리던 후보 풀입니다. 여섯 합성 공고에 명시적 필터를 적용한 시험에서, 적격 공고 한 건이 실제 stdio 응답까지 돌아오는지 추적했습니다. [단계별 후보 ID](recommendation.json)
- FTS5를 사용할 수 있는 M1에서 218개 제목과 고정 질의 14개를 비교했습니다. 사용자가 한글 띄어쓰기 보정을 선택하면 전용 색인 없이 검색할 수 있습니다. 사람의 관련도 정답은 마련되지 않았습니다. [시간과 크기](title-retrieval.json)
- 근거 보완은 두 프로세스로 실제 MCP를 실행했습니다. 공고가 바뀌면 다른 공고나 이전 버전의 제안을 거절합니다. rc2 공개 스키마 6에서 rc3 스키마 7로 이전했을 때 공고 식별자와 개인 DB 지문이 보존됐습니다. [보완 검증](hybrid.json), [이전 시험](schema-upgrade.json)
- 접수 마감, 서류 제출, 면접, 활동, 급여와 지급의 합성 예시에서는 의미와 값과 인용을 모두 맞힌 항목이 2/7에서 7/7로 늘었습니다. [시간 역할](temporal-roles.json)

## 실제 장학금 자료와 지원서

기존 개발 자료 4건에 모집 원문 33건을 추가해 37개 고유 공고를 복원했습니다. 신규 33건 중 11건은 인하대 MCP 상세, 22건은 공식 웹 상세이며, 이 자료에서 사람이 확인해 넣은 값은 마감 31건, 자격 일부 28건, 금액 10건입니다. 사람이 옮긴 이 수치는 자동 추출 정확도를 뜻하지 않습니다. Mac 내장 HTTPS 요청은 3회 모두 DNS 오류로 robots 확인에서 중단됐습니다. [자료와 DB 재생](scholarship-sources.json), [직접 요청](scholarship-direct.json)

인하대 MCP 본문 11건의 최초 자동 재생에서는 rc2와 최초 rc3가 모두 마감 1/11, 지원 자격 0/11을 반환했습니다. [첫 결과](scholarship/inha-connector-development.json) 초안 검토에는 가상 사용자만 사용했습니다. 팀 성과를 개인 실적으로 돌리거나 백분율과 퍼센트포인트를 바꾸는 경우를 따로 검사합니다. [지원서 회귀](application-facts.json), [개인 권한과 충돌](local-security.json)

## 독립성과 기기 범위

모델 단독 및 하이브리드 모델의 실제 비교, 팀의 독립 장학금 정답 20건, Windows 및 Linux 실장비, 카카오 빌더 연결은 각각 별도 검증이 필요합니다. [제품별 Mac 환경](mac-client-preflight.json), [팀원용 평가 안내](../../benchmarks/scholarship/README.md), [알고리즘 명세](../../docs/modules/intelligence-engines.md)


## 최종 제품 검증

제품 커밋은 `4d47b0226c8c011fe7ae6d4d094bcbf3e65cdca9`입니다. Mac arm64에서 Python 3.12.16과 3.15.2로 각각 35개 코어 회귀 사례도 통과했습니다. [Python별 범위](core-python.json)

실제 본문 재생에서 마감은 7/11, 정규화한 값은 7/7, 전체 문자열이 일치한 값은 3/7입니다. 지원 자격 부분 발췌는 10/11, 사전 선택 문장 포함은 10/10, 발췌 전체와 엄격 일치는 0/10입니다. 별도로 동일 공고 11개의 실제 구조화 날짜까지 포함해 저장하고 근거를 다시 읽었습니다. [최종 소스 재생과 충돌 측정](scholarship/product/inha-connector.replay.json), [직전 수정 단계의 측정](scholarship/inha-connector-post-fix-development.json)

[배포 파일별 SHA-256과 재현 빌드](distribution.json), [공개 ZIP 내용 검사](public-release-content.json), [신규 설치](public-release-install.json), [기존 데이터 업데이트와 제거](public-release-update.json), [클라이언트 행렬](client-matrix.json), [실제 MCP 시연](scholarship-protocol.json)

최종 444개 회귀 시험에서 442개가 통과했고 OS 전용 2개를 생략했습니다. 공고 식별 지문 218/218쌍, 실제 REST 3/3, stdio 7/7, Streamable HTTP 7/7을 확인했습니다. 실제 구조화 필드를 합친 11개 장학공지에서는 충돌 없는 마감 제공률 5/11 → 7/11, 반환한 값의 시간대 정규화 일치율 4/5 → 7/7입니다. 충돌 1건과 미반환 3건은 정확도 분모에서 제외하고 제공률 분모에 유지했습니다. [장비 실측](mac-device.json), [최종 소스의 합성 비교](scholarship/product/development.synthetic.comparison.json), [적격 누락 보충 사례](scholarship/product/recall-v1.synthetic.comparison.json)

# PROJECT CHIRON v0.3.0rc4

제품 소스는 `1069369`입니다. rc3 제품 `4d47b02`와 검증 `2981e21`에서 분기한 로컬 우선 개발 후보입니다. 공고를 잘못 권하거나 놓친 사례를 먼저 재현하고, 같은 공고와 프로필을 수정 전후에 다시 평가했습니다.

## 학생이 볼 수 있는 변화

- 정정 전 자격조건, 다른 공고의 인용, 프로그램마다 다른 예외로 전체 지원 가능 여부를 단정하던 경로를 고쳤습니다. 담당자가 원문을 고쳤다면 현재 문서와 일치하는 근거만 판정에 사용합니다. [공고와 자격 판정](modules/eligibility-algorithm.md)
- 인하대 장학공지 11건에서 충돌 없이 확인한 마감이 7건에서 11건으로 늘었습니다. 게시일 자료를 빼고 본문만 재생하면 7건이었습니다. 세부 근거에는 두 날짜와 24시 표기를 원문대로 남겼습니다. [공고별 결과](INHA-DEVELOPMENT-REPLAY.md)
- 생활비 지원 공고의 한글이 다른 유니코드 방식으로 저장돼도 후보로 찾습니다. 신청을 함께 할 수 있는지와 동시에 수혜할 수 있는지는 별도로 표시합니다. [추천 근거](modules/retrieval-and-ranking-algorithms.md), [조합 판정](modules/financial-combinations.md)
- 지원서 문항이 프로젝트명, 수행 과제, 성과와 맞는 경우 관련 경험을 찾습니다. 다른 사람의 자격증이나 취득 예정 사항을 보유 자격으로 제안하던 오류를 고쳤습니다. [확인한 사례](modules/personal-intelligence-algorithms.md)
- 공개 설치 후 `sh install.sh refresh-public`로 공식 출처의 공고 갱신을 요청할 수 있습니다. Windows에서는 `py -3 scripts/install.py refresh-public`을 사용하세요. 수집에 실패하면 조회하지 못한 단계와 기존 데이터 보존 여부를 확인할 수 있습니다. [공식 출처와 요청 범위](LIVE-COLLECTION.md)

## 검증과 배포 범위

[검증 결과와 재현 방법](../verification/v030rc4/README.md), [M01–M17 평가표](modules/rc4-implementation-audit.md), [실제 모델 비교](../benchmarks/scholarship/HOST-STUDY.md)를 함께 읽으세요. 팀원이 보관하는 독립 평가 정답과 사용자의 개인 DB는 배포 대상에서 제외합니다. GitHub에서 설치 파일을 제공하는 기존 사전 릴리스는 v0.3.0rc2입니다. rc4의 공개 개발 브랜치에서 팀원은 소스와 검증 기록을 확인할 수 있습니다.

Mac 전체 회귀 471개 중 469개가 통과했고 다른 OS 전용 2개는 생략했습니다. 공고 ID와 URL 218/218, REST 3/3, stdio와 Streamable HTTP 공개 도구 각각 7/7을 검증했습니다. [Mac 검증 기록](../verification/v030rc4/mac-device.json)

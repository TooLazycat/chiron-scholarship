# v0.3.0rc4 검증 기록

기준 제품은 `4d47b02`, 기준 검증 커밋은 `2981e21`입니다. 아래 수치는 테스트에 사용한 자료와 판단 단위별로 읽어야 합니다.

| 검증 항목 | rc3 기준 | rc4에서 같은 조건으로 확인한 결과 |
|---|---|---|
| 기준 회귀 시험 | 보고 444개 | rc3를 다시 실행해 442개 통과, OS 전용 2개 생략, 실패 0개 |
| 인하대 장학공지의 마감 | 근거 충돌 없이 7/11 | 메타데이터를 포함해 11/11, 날짜와 시각 정밀도 11/11. 본문만 재생하면 7/11 |
| 실제 공고의 지원 자격 | 참조값과 발췌 문자열이 다른 사례 | 10/11건 발췌, 원문에서 같은 발췌 확인 10/10, 참조값과 엄격 일치 0/10. 전체 필수 조건과 사용자별 독립 정답 없음 |
| 공고의 괄호, 예외와 현재 근거 | 합성 개발 회귀 | [같은 관측의 전후 결과](eligibility-revisions.json). 현재 URL과 본문 지문을 재검사 |
| 한글 표기에 따른 장학금 누락 | 두 적격 공고 중 1/2 발견 | 2/2. 218건, 14개 질의의 기존 검색 ID와 순서 보존 |
| 신청 및 수혜 조합 | 묶음 판단 기능 없음 | 5개 합성 공고의 26개 부분집합을 신청, 수혜와 조건부 금액 정답에 대조해 26/26 일치 |
| 경험 검색과 자격증 후보 | 문항과 프로젝트, 과제, 성과 연결 0/3, 잘못 제안한 자격증 3/3 | 각각 3/3, 0/3. 한 줄에 쓴 확인 문장을 근거 2/2에 연결 |
| 실제 모델 비교 | 실제 비교 미실행 | 개발 패널 2개, 패널당 모델 예측 1배치. 원문과 응답을 고정해 규칙, 모델 단독, 하이브리드를 채점 |
| Work 모델의 자연어 사용 | 미측정 | 합성 질문 1/1. 실제 공개 MCP 도구 2회 호출로 시급과 첫 급여일을 인용 |
| 네이티브 조합 | Codex Mac L3 1/9, L4 0/9 | Work 터미널 중계는 별도 경로. 전용 Codex 앱 모델은 구독 사용량 조회가 막혀 모델 호출 0회 |
| 첫 실제 공고 갱신 | 공개 키트에 합성 예제 1건 | 수집 시작과 실패 기록 확인. Mac의 공식 HTTPS 요청은 robots 단계에서 DNS 오류, 신규 저장 0건 |

새 기능은 [엔진별 구현 상태](../../docs/modules/rc4-implementation-audit.md)와 [후보 보고서](../../docs/RELEASE-0.3.0rc4.md)에 연결했습니다. 원문별 재현은 [인하대](inha-development-replay.json), [검색](search-title-retrieval.json), [조합](financial-combinations.json), [개인 기록](personal-task-results.json), [공개 초기화](public-refresh.json), [실제 모델](host-model/experiment.json)에서 확인할 수 있습니다. 팀원이 보관하는 독립 20건은 개발과 채점에 사용하지 않았습니다.


## 고정 커밋과 재현 범위

제품 소스는 `1069369ab65fe3def0ab51fe616a759306e65278`입니다. Apple Silicon Mac의 Python 3.14.7과 MCP SDK 1.30.0에서 검증했습니다. 공개용과 내부 QA용 ZIP을 각각 두 번 빌드해 바이트와 SHA-256을 비교했습니다. 공개용에는 합성 공고 1건이 포함되고, 기존 218건 복원은 내부 QA 키트에서 측정합니다. 공개 GitHub 브랜치에서 소스와 기록을 제공하고 공개 설치 파일은 로컬 후보로 보관합니다.

- [Mac 전체 회귀, 218건 ID와 대표 URL, REST와 두 MCP 전송](mac-device.json)
- [Codex 네이티브 RPC](codex.json), [모델 세션을 열기 전 계정 상태 확인](native-model-preflight.json)
- [새 공개 설치](public-release-install.json), [기존 공개 설치에서 업데이트와 제거](public-release-update.json), [설치 후 공식 출처 갱신](public-release-refresh.json)
- [키트별 해시와 재현 빌드](distribution.json), [공개 ZIP 내부 검사](public-release-content.json), [GitHub에 보낼 객체 검토](publication-audit.json)
- [rc3 기준 회귀](baseline-rc3.json), [정정 전 일정과 프로그램 마감](availability-revisions.json), [전체 문서 점검](documentation.json)

## 팀의 독립 평가

팀원이 보관하는 20건에는 아직 예측이나 채점을 실행하지 않았습니다. 고정 커밋을 체크아웃한 뒤 개발자는 공개 평가 입력만 받아 `benchmarks/scholarship/evaluate.py predict`로 예측을 생성합니다. 독립 정답을 보유한 팀원은 입력과 예측의 해시를 확인한 뒤 별도로 채점합니다. 개발 중 사용한 공고와 정정본은 정답을 건네기 전에 공개 ID, URL, 원문 해시와 사업명을 대조합니다. [팀원용 예측 및 채점 절차](../../benchmarks/scholarship/README.md)

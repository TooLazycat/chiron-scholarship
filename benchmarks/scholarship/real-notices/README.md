# 실제 장학 공고 정답지와 보완 추출 프롬프트

작성 정해담(검수), Claude(초안). 2026-12-02 기준. 이 폴더는 `main`에 병합하지 않는 검토용 브랜치 산출물입니다.

## 요약

- **개발용 실제 공고 10건**의 입력과 정답(`chiron.scholarship-gold/1`)을 추가했습니다. 기존 `evaluate.py validate/predict/score`를 그대로 통과합니다.
- **독립 평가용 20건 중 9건**의 정답을 만들었고 저장소에는 올리지 않았습니다. 나머지 11건은 후보 URL만 남겼습니다(아래 표).
- **B 보완 추출 프롬프트 초안**은 [extraction-prompt.ko.md](extraction-prompt.ko.md)에 있습니다. 실제 모델 호출 결과는 아직 없습니다.
- **핵심 지표 4개**(판정 정확도, 조건 누락률, 잘못된 지원 가능 판정률, 적격 누락률)를 [team_metrics.py](team_metrics.py)로 뽑습니다. 채점기 코드는 바꾸지 않았습니다.

## 파일

| 파일 | 내용 |
| --- | --- |
| `development.real.inputs.json` | 공고 10건 본문과 합성 프로필 7개. 연락처는 `(연락처 생략)`으로 바꿨습니다. |
| `development.real.gold.json` | 필드 정답(`eligibility`, `required_rule`, `deadline_at`, `requirements_complete`, `hourly_wage`)과 70개 판정 |
| `development.review.json` | 사람이 확인해야 할 애매한 정답 20개(공고 ID, 필드, 사유) |
| `development.rules-baseline.metrics.json` | 현재 규칙 엔진(이 브랜치의 기준 커밋)으로 돌린 개발용 지표 |
| `src/build.py`, `src/profiles.py`, `src/cases_dev.py` | 정답 원본과 빌더. 인용 줄과 `text line N` 위치를 자동으로 붙이고, 판정을 계산합니다. |
| `team_metrics.py` | `evaluate.py score` 결과에서 핵심 지표만 다시 묶습니다. |
| `extraction-prompt.ko.md` | B 프롬프트 |

다시 만들기: `python benchmarks/scholarship/real-notices/src/build.py --partition development --out-dir <새 폴더> --engine-root .`

## 정답 작성 규약 (합의 필요 항목 포함)

- **판정 계산**: 사람이 쓴 `required_rule`과 `requirements_complete`에 빌더의 3값 논리 평가기를 적용합니다(엔진 코드와 별도 구현). 필수 조건 하나라도 불충족이면 `INELIGIBLE`, 모두 충족이고 완전성이 true면 `ELIGIBLE`, 그 밖은 `NEEDS_VERIFICATION`입니다. 엔진 코드는 조건식 문법 검사에만 씁니다.
- **C1 본교 소속**: 대학 게시판 공고의 "본교 재학생"은 프로필이 그 대학 소속이라고 가정합니다.
- **C2 명시된 것만**: 평점 만점, 지원구간 기준학기, 기준일은 같은 공고에 적혀 있을 때만 넣습니다. 학교 관행으로 4.5 만점을 추정하지 않습니다.
- **C3 백분위 기준**: "백분위 80점", "C0(70점)"은 `gpa`로 바꾸지 않고 `unparsed`로 둡니다.
- **C4 마감**: 시각이 있으면 UTC ISO 8601, 날짜만 있으면 `YYYY-MM-DD`. 23:59를 덧붙이지 않습니다. 수집 본문에서 날짜가 깨졌으면 정답에서 빼고 검수표에 남깁니다.
- **C5 우대**: "우대", "우선 선발"은 필수식에서 뺍니다.

## 개발 10건 규칙 엔진 기준값

| 지표 | 값 |
| --- | --- |
| 판정 정확도 | 39/70 (55.7%) |
| 조건 누락률(리프 기준) | 67/67 (100%) |
| 조건식 미반환 공고 | 6/10 |
| 잘못된 지원 가능 판정 | 0/70 |
| 적격 누락률 | 분모 0 (정답 적격 없음) |

엔진은 70쌍 모두 `NEEDS_VERIFICATION`으로 답했습니다. 그래서 잘못된 적격은 0건이지만, 부적격 31쌍도 모두 유보했습니다. 조건 누락률은 `unparsed` 문구까지 문자열이 같아야 일치로 세므로 실제보다 높게 나옵니다. `unparsed`를 분모에서 빼는 변형 지표를 둘지 합의가 필요합니다.

## 가장 중요한 발견: 실제 공고에서는 정답 `ELIGIBLE`이 거의 나오지 않음

개발 10건과 독립 9건 모두 정답 판정에 `ELIGIBLE`이 0건입니다. 실제 공고 대부분에 국적, 정규학기 초과, 국가근로 신청 여부, 백분위 성적처럼 현재 프로필과 kind로 확인할 수 없는 조건이 들어 있고, 만점이나 기준학기가 빠진 경우가 많기 때문입니다. 이대로면 적격 재현율(적격 누락률)의 분모가 0이라 "장학금을 놓치지 않는가"를 측정할 수 없습니다. `CONFLICTING_EVIDENCE` 정답도 아직 0건입니다.

해결안(진형님과 결정 필요):

1. **프로필·kind 확장 제안**: `nationality`, `disability`, `registered_terms`(등록 학기 수), `over_regular_term`, `national_work_applied`, 백분위 성적 `score_100`(period 포함). 확장 전에는 이 항목들이 항상 `unparsed`가 됩니다.
2. **정답 쪽 사실 명시**: 프로필에 엔진이 아직 읽지 못하는 사실도 적고, 정답은 그 사실 기준으로 매깁니다. 엔진의 누락이 적격 누락으로 드러나 개선 목표가 분명해집니다.
3. **표본 보강**: 조건이 단순한 공고(예: "재학생, 2026-2학기 지원구간 5구간 이내")와 정정 공고 쌍을 독립 표본에 의도적으로 넣습니다.

## 독립 평가 20건 관리

- 정답 원본은 저장소 밖(해담의 비공개 프로젝트 폴더와 구글 드라이브)에 둡니다. 예측 담당자에게는 입력 파일과 정답 SHA-256만 넘기고, 채점은 정답 담당자가 [RC6 실행서](../RC6-INDEPENDENT.md) 순서대로 합니다.
- 현재 9건의 입력 SHA-256 `5d419459f8d2fdb00b5c7becec14830fdc7dda134a2bac10642163852e46ccfc`, 정답 SHA-256 `432b29882e659ffac8728756ae828bbeb36a329e442477e23256018d194c1bed`. 20건을 채우면 해시가 바뀌므로 그때 다시 고정합니다.
- 같은 재단 사업은 개발과 독립에 나누어 넣지 않았습니다(예: 하나장학생, 인송문화재단은 모두 개발용).

남은 11건 후보(해담 확인 후 수집):

| 후보 | 이유 |
| --- | --- |
| https://www.jbnu.ac.kr/web/Board/211054/detailView.do?menu= | 지원 자격 변경 공고(1, 2학년 → 1학년). 정정 사례 |
| https://www.inha.ac.kr/bbs/kr/8/45691/artclView.do | hy사회복지재단 든든 학업지원금. 조건이 단순해 적격 정답 후보 |
| https://www.inha.ac.kr/bbs/kr/8/41999/artclView.do | 한국지도자육성장학재단 |
| https://www.uu.ac.kr/home/uu_notice_06/2026-2%ED%95%99%EA%B8%B0-%EA%B5%AD%EA%B0%80%EA%B7%BC%EB%A1%9C%EC%9E%A5%ED%95%99%EC%83%9D-%EB%AA%A8%EC%A7%91-%EA%B3%B5%EA%B3%A0/ | 국가근로(수집 도구 접속 실패) |
| https://www.ewha.ac.kr/ewha/bachelor/scholarship-notice.do?mode=view&articleNo=368026 | 이자지원 장학금 |
| https://www.yongwoon.co.kr/scholar-online/ | 재단 직접 공고 |
| https://itle.or.kr/user/scholarship/service/list.do | 지자체 장학(인천) |
| https://www.guro.go.kr/bbs/downloadBbsFile.do?atchmnflNo=353965&bbsNo=662&nttNo=236619 | 구 거주 6개월 요건, PDF 첨부형 |
| https://www.paju.go.kr/component/file/ND_fileDownload.do?id=ee2d7ad7-737c-4cac-8088-d5ef39e2c8be | 거주 1년 요건, 첨부형 |
| https://www.gist.ac.kr/kr/html/sub05/050209.html?mode=D&no=220370&file_id=79937 | 미래에셋 선발요강 PDF(수집 본문이 잘림) |
| https://www.kookmin.ac.kr/user/kmuNews/notice/7/12449/view.do | 인송문화재단(개발용과 같은 사업이라 쓰려면 개발로 옮겨야 함) |

## 수집 방식의 한계

본문은 공식 게시물에서 Firecrawl 텍스트 추출로 받았습니다. 일부 공고는 날짜나 숫자가 깨지거나(예: "소득분위 49 분위") 뒷부분이 잘렸고, 한 덩어리 문단은 항목 기호 기준으로 줄을 나눴습니다. 해당 공고는 `review.json`에 적었습니다. 첨부(HWP, PDF)는 이번에 넣지 않았습니다. 평가 전에 원문과 한 번 대조해야 합니다.

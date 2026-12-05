# 장학 공고 튜닝 세트 tuning-v1 (2026-12-05)

엔진 규칙을 다듬는 데 **마음껏 써도 되는** 실제 공고 20건입니다. 독립 평가 세트(독립 20건, 새 독립 100건)와 URL이 겹치지 않으며, 그 두 세트의 정답은 이 저장소에 올리지 않습니다. 개선 효과는 마지막에 독립 세트로 한 번만 채점합니다.

## 구성

- 공고 20건(교내 6, 교외 6, 근로 4, 지자체 4) × 합성 프로필 13개 = 260쌍
- `tuning-v1.inputs.json`: 평가기 입력(본문은 공고 원문 그대로, 제목은 본문 한 줄과 같게 맞춤)
- `tuning-v1.gold.json`: 엄격 정답(소속 대학 조건 포함) — 지원 불가 165 / 추가 확인 필요 95 / 지원 가능 0
- `tuning-v1.aux-noinst.gold.json`: 보조 정답(소속 대학 조건 제외) — 95 / 165 / 0
- `tuning-v1.review.json`: 공고별 검토 메모(선발 후 의무 C6, 추천 구분 등)
- `cases_tuning.py`: 정답 조건식 원본(인용·근거·애매 판단 `AMBIGUOUS` 12건 포함). 헬퍼 `U, ALL, ANY, NOT, INST, AID…`는 조건 트리 생성 함수입니다.
- 규약: `real-notices/CONVENTIONS-v2.md` 엄격 정답 규칙과 같습니다. 애매 12건은 작업자 추천안을 따랐습니다.

## 해시 (sha256)

- inputs `5da92cd69c46c6a244401d6354246e52fe18ff8281d63bc545e96930c1067949`
- gold `4ea3c76d1546df6ccdc603df1dd5a4af8c5d6674c905c15c2263810adc0fb7f8`
- aux-noinst `979f4169b6744dd33026eda47e7c85306d8f371006e731ce93236a3051884b42`

## 기준선 (main `f9024f4`, rules)

| 정답 | 정확도 | 틀린 '지원 불가' / '지원 가능' |
| --- | --- | --- |
| 엄격 | 95/260 (36.5%) | 0 / 0 |
| 보조 | 165/260 (63.5%) | 0 / 0 |

260쌍 모두 '추가 확인 필요'입니다. 공고별로 엔진이 멈춘 단계: 자격 문단을 못 찾음(`REQUIRED_EXCERPT_UNAVAILABLE`) 10건, 목록 구조 미확인(`LIST_STRUCTURE_UNRESOLVED`)으로 모델 검토 차단 8건, 걸림 없음 2건. 자세한 진단은 함께 전달한 진단서를 보세요.

## 실행

```bash
cd benchmarks/scholarship
python3 evaluate.py validate --input tuning-v1/tuning-v1.inputs.json --gold tuning-v1/tuning-v1.gold.json
python3 evaluate.py predict --input tuning-v1/tuning-v1.inputs.json --experiment-id tune --engine-root ../.. --method rules --output /tmp/tune.json
python3 evaluate.py score --predictions /tmp/tune.json --gold tuning-v1/tuning-v1.gold.json --input tuning-v1/tuning-v1.inputs.json --output /tmp/tune.score.json
```

## 공고 목록

| id | 제목 |
| --- | --- |
| `tune-csu-campus-2027-1` | [공지]2027학년도 1학기 대학 교내장학금 신청 안내(11월 30일 ~ 12월 11일) |
| `tune-dongguk-kosafsci-2026-2` | (합격자 개별 연락 완료) 2026학년도 국가우수장학금(이공계) 일시지원(한 학기 지원)  |
| `tune-dongjin-chem-2026` | [장학]2026년도 동진장학금(동진장학연구재단) 장학생 선발 안내 |
| `tune-hallym-campus-2027-1` | 2027학년도 1학기 교내장학금 신청 안내 |
| `tune-hallym-work-2026-2` | [일반근로] 2026학년도 2학기 일반근로장학생 신청 안내 |
| `tune-hanshin-grad-2027-1` | [공통] 2027-1학기 대학원 재학(복학)생 장학금 신청 안내 |
| `tune-inha-kwanjeong-2027` | 2027년도 관정재단 국내대학 장학생 선발 안내 |
| `tune-inje-lowincome-2026-2` | 2026년 하반기 저소득주민자녀 장학생 선발 공고 |
| `tune-karts-helper-2026-2` | 2026학년도 2학기 장애학생도우미/국가근로 및 교육지원인력(속기사, 수어통역사) 모집(마 |
| `tune-kau-emons-2027` | 2027 에몬스 장학생(19기) 모집 안내 |
| `tune-kookmin-ns-2026-2` | 2026학년도 2학기 국가근로장학금 희망근로기관 신청 및 선발 안내 |
| `tune-korea-kuhope-2026-2` | [장학]2026학년도 2학기 KU희망장학금 신청 안내 |
| `tune-kosaf-khnp-2026` | [한국장학재단] 2026년 푸른등대 한국수력원자력 K-원전 장학금 신규장학생 선발 |
| `tune-mju-winter-2026` | [자연캠퍼스-교내근로] 2026학년도 동계방학 국가근로장학생 선발 안내 |
| `tune-paju-happy-2026-2` | 2026년 하반기 (재)파주시행복장학회 장학생 선발 공고 |
| `tune-pknu-special-2026-2` | 2026-2학기 저소득층 및 특별장학생 추가 선발 계획 안내 |
| `tune-seoulfuture-chungchun-2026` | 2026년 청춘Start 장학금 |
| `tune-swu-hyupsung-2027` | (등록금성 및 생활비성) 2027년 협성장학생 모집 안내(12/14~1/4) |
| `tune-uljin-univ-2026` | 2026년 울진군 대학생 장학금 신청 및 선발 공고 |
| `tune-yonsei-bkeng-2026-2` | 2026-2학기 BK장학생 및 Non-BK 학과일반조교 선발 안내 |

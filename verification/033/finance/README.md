# 경제 지원과 참석 일정 비교

제품 체크포인트 `951d887`과 당시 v0.3.3 작업 트리에서 같은 입력을 실행했다. 개발 합성 8쌍, 변경 전에 고정한 추가 합성 8쌍, 공개 공고 발췌 재생 2쌍에서 기준판은 일정 결과를 산출하지 못했고 개발판은 각각 8/8, 8/8, 2/2로 지정한 판정과 일치했다. 기존 장학금 조합의 신청, 수혜, 금액 검사는 두 판 모두 26/26이다. [기준](baseline.json), [후보](candidate.json), [합성 입력](panel.json), [공개 발췌 출처](public-excerpts.json)

당일의 시작 및 종료 시각으로 구성한 6,084개 순서쌍을 별도 시간 용량 계산과 대조했다. 겹침 누락과 잘못된 겹침은 각각 0건이었다. 단회 측정들의 중앙값은 제품 5.13ms, 비교 계산 31.422ms였다. [시간 경계와 실험 기록](intervals.json)

공고의 날짜와 실제 시간, 원문 지문과 위치가 확인될 때만 시간 구간을 비교한다. 장기 근무 기간, 개별 배정, 이동 시간 및 수업 시간은 확정할 수 없다. 일반 근로의 중복 수혜와 근거가 부족한 금액도 추가 확인으로 남긴다. 실제 신청이나 캘린더 변경은 수행하지 않는다.

```sh
PYTHONPATH=src:. python verification/033/finance/measure.py --product 5a8a5d1
PYTHONPATH=src:. python -m unittest tests.test_portfolio_schedule tests.test_financial_portfolios
```

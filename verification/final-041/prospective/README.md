# 후보 동결 후 처음 수집한 공식 공고 2건

기준 제품 `8080f3b`와 후보 `6955a42` 모두 접수 중 1건과 접수 예정 1건을 구분했다. 두 기관의 전체 본문을 읽은 결과와 같은 공고에서 두 줄을 발췌해 읽은 결과가 같았다. [사전등록 커밋](https://github.com/jhchoi0309/Project-CHIRON/commit/35ea41e3bbeb45073e69fd40b4275db331a62009), [실행 전 고정한 입력 지문](registration.json)

| 공식 게시물 | 게시일 | 원문에서 읽은 접수 기간 | 12월 5일 15시(한국 시각) 기준 | 기준 제품 | 후보 |
| --- | --- | --- | --- | --- | --- |
| [한국자산관리공사 정규직 및 전문계약직 채용](https://www.gojobs.go.kr/apmView.do?empmnsn=400761) | 11월 27일 | 11월 27일~12월 11일 | 접수 중 | 접수 중 | 접수 중 |
| [부산 중구 평생교육사 채용 재공고](https://www.gojobs.go.kr/apmView.do?empmnsn=400861&searchJobsecode=020) | 11월 30일 | 12월 8일~10일 | 접수 예정 | 접수 예정 | 접수 예정 |

두 제품의 상태 일치는 각 2/2다. 접수 중인 공고의 오마감은 0/1, 접수 중과 예정을 합한 오마감은 0/2였다. 예정 공고를 접수 중으로 판정한 경우는 0/1, 판단 유보와 본문 처리 실패는 각각 0/2였다. 모집기관은 서로 다르고 두 공고의 게시 양식은 같다. 재공고의 이전 판본과 게시물의 수정 일시는 확인할 수 없었다. 원문에 접수 시간대 표기는 없었고 두 기간 모두 한국 시각으로 정한 판정일과 날짜 경계가 겹치지 않았다. [기준 제품 전체 본문](baseline-full.json), [후보 전체 본문](candidate-full.json), [기준 제품 발췌](baseline-excerpt.json), [후보 발췌](candidate-excerpt.json)

## 출처와 재현

나라일터 페이지 소스 2개를 저장하고, 공고명과 원래 등록일을 표에서 확인했다. 각 페이지의 본문 7줄을 정규화한 결과와 발췌 위치를 대조했다. 공개 기록에는 지문과 발췌를 담았다. 원본 HTML과 전체 본문은 작업 폴더에 보관했다. 별도로 나라일터를 자료 제공처로 밝힌 대한민국 정책브리핑에서 첨부 3개를 확보했다. HWPX 2개의 내부 파일과 CRC, PNG 1개의 헤더와 크기를 확인했다. 나라일터 다운로드 요청과 정책브리핑 파일의 바이트 동일성은 미확인이다. 첨부 내용은 채점 입력에 들어가지 않았다. [원문 위치와 판본](sources.json), [첨부별 경로와 지문](attachments.json)

Python 3.12 이상에서 저장소 루트를 기준으로 실행한다. `SOURCE_DIR`에 사전등록한 전체 본문 파일이 있는 폴더를 지정한다. 아래 두 명령은 후보의 전체 본문과 발췌를 각각 채점한다. 기준 제품을 재생할 때는 등록표의 전체 SHA와 새 결과 경로를 사용한다.

```sh
study=verification/final-041/prospective
product=6955a424158a350fc4ee24ca0534d4a40b653bb3
python -I "$study/score.py" score --product "$product" --full-body-dir "$SOURCE_DIR" --output /tmp/chiron-prospective-full.json
python -I "$study/score.py" score --product "$product" --output /tmp/chiron-prospective-excerpt.json
```

등록용 실행기는 파일 지문과 두 제품 커밋을 확인한 뒤 [기존 채점기](../generalization/evaluate.py)를 호출한다. 제품은 해당 Git 커밋에서 소스만 추출해 실행하고, 별도의 빈 공개 SQLite에 공고를 넣은 뒤 접수 상태를 읽는다. 두 기관은 사전에 고른 소표본이므로 새 아홉 건과 분모를 합산하지 않았다. [표본 선정과 판정 규약](protocol.md)

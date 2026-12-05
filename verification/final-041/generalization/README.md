# 신규 공식 공고의 접수 상태 일반화 평가

공식 공고 9건의 접수 상태는 기준 제품 `8080f3b`와 후보 `e545442`에서 같은 결과를 냈다. 전체 본문을 사용하면 6건, 같은 공고의 공개 발췌를 사용하면 7건이 사전 판독과 일치했다. 평가 시각은 2026년 12월 5일 한국 시각 15시다. 모집 유형을 골라 모은 공개 개발 표본이며, 개인별 지원 자격과 모집 분야 전체의 정확도는 이 평가로 추정할 수 없다. [사전등록](registration.json), [채점 규약](protocol.md), [공고와 첨부 출처](SOURCES.md)

| 지표 | 전체 본문 | 공개 발췌 |
| --- | ---: | ---: |
| 접수 상태 일치 | 6/9 | 7/9 |
| 접수 중 판독과 일치 | 1/3 | 2/3 |
| 접수 예정 판독과 일치 | 2/2 | 2/2 |
| 종료 판독과 일치 | 1/2 | 1/2 |
| 상시 모집 및 잔여 여부 미확인 | 1/1 | 1/1 |
| 당일 마감 시각 불명으로 유보 | 1/1 | 1/1 |
| 접수 중인데 잘못 마감 처리 | 0/3 | 0/3 |
| 접수 중이거나 예정인데 잘못 마감 처리 | 0/5 | 0/5 |
| 종료 여부가 불명인 공고를 마감으로 단정 | 0/2 | 0/2 |
| 종료 또는 예정 공고를 접수 중으로 단정 | 0/4 | 0/4 |
| 접수 상태가 확정 가능한 공고에서 판정 유보 | 3/7 | 2/7 |
| 전체 공고에서 판정 유보 | 4/9 | 3/9 |

각 제품을 새 공개 SQLite에서 실행했다. 제품에는 제목, 공식 URL, 출처 위치를 확인한 게시일과 상세 본문 또는 발췌를 전달했다. 첨부에만 있는 일정과 수기 판독은 채점에만 사용했다. 제품의 상세 판독은 네 실행에서 모두 9/9건 완료됐고, 같은 입력에서 버전 간 사례별 결과도 전부 같았다. [기준 전체 본문](baseline-full.json), [후보 전체 본문](candidate-full.json), [기준 발췌](baseline-excerpt.json), [후보 발췌](candidate-excerpt.json)

연세대 희망근로지 신청은 전체 본문에서 여러 일정이 충돌해 `EVIDENCE_CONFLICT`로 유보했다. 신청 기간을 담은 발췌에서는 12월 6일 마감을 확인했다. 같은 대학의 대학원 모집은 본문이 첨부를 가리키므로 두 입력 모두 접수 여부를 확인하지 못했다. 영문 요강 2쪽에는 한국 시각으로 12월 1일 10시부터 14일 17시까지라고 적혀 있다.

영남대 장학금 공고에는 9월 18일 마감을 9월 30일로 연장한다는 문구가 있다. 두 제품 모두 새 마감일을 읽지 못했고, 12월 5일에 종료된 공고를 미확인으로 남겼다. 두 날짜 사이인 9월 24일 정오로 같은 정정본을 재생해도 `SUPERSEDED_VALUE_ONLY`와 `not_confirmed`를 반환했다. 이 보조 검사는 12월에 확보한 판본에 과거 시각을 대입한 실험이다. 9월 24일의 페이지 보관본은 확보하지 못했으며 이 결과를 9건에 더하지 않았다. [정정 보조 검사](check_correction.py), [기준 결과](baseline-correction.json), [후보 결과](candidate-correction.json)

연세대 대학원 공고 1건은 원본 HTML과 영문 PDF를 기본 수집기에 직접 재생했다. PDF 파서는 2쪽의 KST 표기를 읽었지만, 공식 상세 제목을 식별하지 못한 단계에서 첨부의 연결 근거가 끊겼다. 시작과 마감은 미확인으로 남았다. 이 보조 진단은 9건의 주 평가와 별도로 기록했다. [첨부를 포함한 단회 시험](attachment-probe/README.md)

## 재현 절차

Python 3.12 이상을 사용한다. 저장소의 평가 파일과 고정한 제품 커밋의 Git 객체가 필요하다. 코드에서는 `git archive`로 해당 제품의 소스만 임시 폴더에 추출한다. 제품 재생 중 네트워크나 사용자 DB는 사용하지 않는다. 지문이 일치하지 않는 전체 본문이 들어오면 해당 샘플을 건너뛰지 않고 실행을 중단한다.

```sh
study=verification/final-041/generalization
results=$(mktemp -d)
for product in 8080f3b e545442; do
  python -I "$study/evaluate.py" score --product "$product" --output "$results/$product-excerpt.json"
  python -I "$study/evaluate.py" score --product "$product" --full-body-dir ../chiron-041-official-source-20261205 --output "$results/$product-full.json"
  python -I "$study/check_correction.py" --product "$product" --output "$results/$product-correction.json"
done
```

전체 본문은 원래 수집 시 보존한 폴더를 `--full-body-dir`로 지정한다. 파일 경로와 SHA-256은 각 공고의 `full_body_file`, `full_body_sha256`에 들어 있다. 새 파일에만 결과를 쓰므로 다시 실행할 때에는 출력 경로를 새로 지정한다. 자료, 규약, 채점기, 기준 제품의 등록본은 [입력 지문](registration.json)에서 확인할 수 있다. [공고별 출처와 판본](sources.json), [재생 및 채점 코드](evaluate.py)

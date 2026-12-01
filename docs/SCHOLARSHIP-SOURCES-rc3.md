# 장학금·생활비·근로 모집 원문 33건

2026년 12월 1일 21시 57분 KST를 기준으로 모집 공고 33건을 개발 자료에 추가했습니다. 인하대 장학 MCP에서 공식 상세 본문 11건을 읽었고, 공식 웹 원문으로 22건을 확인했습니다. 게시 주소의 호스트는 19개입니다. 접수 기간 안에 있던 공고는 10건, 접수 예정은 2건, 마감은 15건입니다. 나머지 6건은 시작일, 전형 구분 또는 날짜 정정이 필요해 모집 상태를 보류했습니다. 새로운 조회 시에는 공식 원문에서 현재 상태를 확인해야 합니다.

| 기록한 항목 | 확인 범위 |
| --- | --- |
| 마감 | 31건. 한양대 게시물의 본문 마감 연도가 게시일과 맞지 않아 제외했습니다. 서울대 ANCHOR 사업의 두 전형에는 서로 다른 마감이 있어 전체 공고 마감을 비워 두었습니다. |
| 지원 자격 | 28건에서 공식 자격 문구를 발췌했습니다. 자격 전체를 확인했다는 뜻으로 사용할 수 없어 저장 상태는 `PARTIAL`입니다. |
| 금액과 중복 수혜 | 금액 10건, 중복 수혜 조건 2건을 기록했습니다. 주기, 용도와 조건이 인용에 있으면 그대로 보존했습니다. |
| 첨부파일 | 공식 웹에서 표시한 PDF 3건의 텍스트를 읽었습니다. 인하대 MCP는 첨부 링크 21개를 반환했습니다. 이 Mac에서 CHIRON이 직접 내려받아 파싱한 파일은 0건입니다. |
| SQLite와 MCP | 기존 관측 4건과 함께 빈 DB에 저장해 서로 다른 공고 37건을 조회했습니다. 33건을 다시 가져온 뒤 각 공고의 이력은 1개였습니다. Python SDK로 stdio 서버를 열어 한글 검색, 공고 상세와 필드 근거를 호출했습니다. |

인하대 건설교통 장학생 공고에서는 MCP의 날짜 요약이 접수 시작일을 마감으로 표시했습니다. 본문의 접수 종료 문구는 11월 18일 24시로, DB와 공개 MCP에서 11월 19일 0시 KST 및 원문 인용을 확인했습니다. 농림축산식품부 공고의 등록금 지원과 학업장려금에는 졸업 뒤 의무종사 조건이 붙습니다. 이처럼 한 문구만으로 수혜 조건 전체를 확정할 수 없는 사례를 개발 자료에 남겼습니다. [인하대 모집 원문](https://www.inha.ac.kr/bbs/kr/8/46131/artclView.do) · [농림축산식품부 모집 원문](https://mafra.go.kr/home/5109/subview.do?enc=Zm5jdDF8QEB8JTJGYmJzJTJGaG9tZSUyRjc5MiUyRjU4MjQwOSUyRmFydGNsVmlldy5kbyUzRg%3D%3D)

## 개발 DB에서 재현하기

저장소 루트에서 다음 명령을 실행합니다. 공개 설치 ZIP에는 합성 표본을 넣습니다. 아래 파일은 소스 체크아웃에 있습니다.

```sh
python scripts/prepare_scholarship_data.py official --data-dir ./scholarship-public
python scripts/prepare_scholarship_data.py official --development --data-dir ./scholarship-public
python -m unittest tests.test_scholarship_sources_rc3
```

자료에는 공고 ID, 공식 URL, 공고명, 기관, 모집 상태를 본 시점, 인용 위치와 출처 텍스트 SHA-256을 담았습니다. `mcp_notice_content_utf8`은 MCP가 반환한 상세 본문의 UTF-8 해시입니다. `retrieved_display_lines_utf8_v1`은 웹 판독기가 표시한 본문의 줄 텍스트를 대상으로 합니다. 두 해시는 같은 표현 방식끼리 대조합니다. 웹 원문 HTML과 PDF 바이너리의 해시는 확보하지 못했습니다. 취급 범위는 각 자료의 짧은 발췌와 사실 메타데이터까지입니다. [개발 관측 자료](../benchmarks/scholarship/development-observations.rc3.json) · [저장·호출 검증 기록](../verification/v030rc3/scholarship-sources.json)

팀원이 독립 평가 공고를 배정하기 전에 공개 식별자만 담은 JSON 배열을 자기 컴퓨터에서 대조할 수 있습니다. 각 행에 `id`, `url`, `title`을 넣고, 있으면 `program_key`, `source_text_sha256`, `representation`을 추가합니다. ID·공식 URL·같은 방식의 해시가 같으면 원문 중복을 확인합니다. 표기만 다른 공고명과 기관별 재게시가 있으므로 유사 제목 및 같은 사업 키는 사람이 접수처와 전형까지 대조합니다. 결과가 0건이어도 의미가 같은 정정 공고나 PDF 재게시 여부는 따로 확인합니다. 독립 정답과 사용자별 판정은 이 명령의 입력에서 제외합니다.

```sh
python scripts/prepare_scholarship_data.py overlap public-inventory.json
```

## 확인한 수집 범위

- Mac 내장 HTTPS 수집기로 인하대학교, 한국장학재단, 공공데이터포털에 요청했습니다. 세 곳 모두 robots 확인 중 DNS 조회가 실패했습니다. 최종 상태는 0/3, `ROBOTS_UNVERIFIED`입니다. Windows의 로컬 검증 절차에서 새로 관측해야 합니다. [직접 요청 기록](../verification/v030rc3/scholarship-direct.json) · [장비별 검증](DEVICE-VERIFICATION.md)
- Opportunity Radar에서 링커리어와 위비티에 ‘장학’을 검색했습니다. 각 2쪽에서 48건·44건을 살핀 결과 일치 항목은 0건이었고 조회 범위는 `DEGRADED`였습니다. 이 결과는 해당 4쪽에 한정됩니다.
- 한국장학재단 학자금지원정보는 월간 CSV입니다. 공식 메타데이터에는 2026년 11월 10일자 파일, 11월 18일 게시·수정, 무료와 이용허락범위 제한 없음이 표시됩니다. 홈페이지 주소, 모집시작일, 모집종료일 열이 있습니다. Public Data Lens에서 별도로 관측한 6월 12일자 파일은 1,850행 22열이며 서비스의 표본 출처 상태는 `UNVERIFIED_SOURCE`입니다. 11월 파일의 바이트와 실제 행 수는 미확인입니다. 홈페이지 주소로 공식 모집 원문을 다시 찾아야 합니다. [공공데이터포털](https://www.data.go.kr/data/15028252/fileData.do) · [공식 카탈로그 메타데이터](https://www.data.go.kr/catalog/15028252/fileData.json)

개발 단계의 원문 33건을 보고 만든 규칙과 같은 자료에서 잰 성능은 개발 결과로 표시합니다. 팀원 독립 평가 20건은 별도 표본입니다.

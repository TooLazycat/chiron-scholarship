# 신규 대학 5곳의 독립 평가

최종 장비 커밋 `0c9a6a1`에서도 같은 발췌와 채점표를 적용해 마감과 지원 자격의 결과가 일치하는 것을 확인했다. [최종 원본](../../verification/rc2/mac-fields.json), [직접 HTTPS 결과](../../verification/rc2/mac-live-independent.json)

2026년 11월 29일 KST에 v0.2.2rc1과 rc2 후보를 같은 공고 5건으로 비교했다. 사람이 제목과 본문을 확인한 상태에서도 두 버전 모두 공통 접수 마감 4건 중 3건, 신청 대상 4건 중 2건을 반환했다. 이 평가로는 필드 추출의 일반화 성능 향상을 확인하지 못했다. Apple Silicon Mac의 Python 3.14.7에서 기준 소스 `205b84e`와 장비 검증 후보 커밋 `b84a1d2`의 깨끗한 체크아웃을 사용했다. [rc1 측정값](independent-replay-rc1.json), [rc2 측정값](independent-replay-rc2.json)

| 독립 원문 발췌 재생 | v0.2.2rc1 | v0.2.2rc2 후보 |
| --- | ---: | ---: |
| 적용 가능한 마감일 제공 | 3/4 | 3/4 |
| 반환한 마감일의 날짜와 정밀도 일치 | 3/4 | 3/4 |
| 시각 없이 날짜로 반환한 값의 정확도 | 2/3 | 2/3 |
| 시각을 포함해 반환한 값의 정확도 | 1/1 | 1/1 |
| 공통 마감이 없는 공고에 마감 반환 | 1/1 | 1/1 |
| 적용 가능한 신청 대상 제공 | 2/4 | 2/4 |
| 반환한 신청 대상의 정답 일치 | 1/2 | 1/2 |

마감 제공률은 실제로 공통 마감이 있는 공고만 분모에 넣었다. 정확도에는 다중 프로그램 공고의 개별 마감을 전체 행사의 마감으로 잘못 반환한 경우도 포함했다. 신청 대상은 기관이나 학년 등 사전에 정한 조건을 모두 담았을 때 정답으로 채점했다.

## 표본과 평가 범위

기준 커밋 `205b84e`의 등록 대학 161곳에서 이전 개발 및 평가에 등장한 52곳과 rc1 소스에 추가로 등장한 3곳을 제외했다. 남은 106곳을 고정한 시드와 교명으로 해시한 뒤 정렬해 앞의 5곳을 선택했다. 대학마다 연구자가 독립적으로 대조할 수 있는 공식 공고 1건을 골랐다. 게시판과 공고의 선택에는 원문 열람 가능성이 영향을 주므로 전국 모집 공고의 무작위 표본으로 해석하기 어렵다. 등록부, 정답, 학교 순위와 해시는 재계산할 수 있다. [평가 자료](panel.json)

| 대학 | 공식 게시판 | 대조 범위 |
| --- | --- | --- |
| 동아대 | 산학협력단 공지사항 | 네 프로그램을 묶은 공고의 개별 마감과 참가 조건. [공식 원문](https://research.donga.ac.kr/bbs/board.php?bo_table=notice&wr_id=191) |
| 세종대 | 정보보호학과 학부 공지사항 | 성과장학금 제출기한과 신청 가능한 학생의 범위. [공식 원문](https://dept.sejong.ac.kr/isdpt/board/notice.do?article.offset=0&articleLimit=10&articleNo=28829&mode=view) |
| 우송대 | 우송교양대학 공지사항 | 영어특별교육과정 일반 신청기간, 신청 대상, 일부 과정의 조기 마감. [공식 원문](https://slas.wsu.ac.kr/board/read.jsp?code=slas0401&id=269736) |
| 포항공대 | 친환경소재대학원 공고 | 겨울 인턴십 모집기간과 모집 학년. [공식 원문](https://gift.postech.ac.kr/bbs/board.php?bo_table=sub5_3&wr_id=185) |
| 영산대 | 본교 장학 공지 | 국가장학금 1차 신청 시각과 신청 대상. 대학 홈페이지의 장학 공지 배너에서 원문 링크를 확인했다. [공식 원문](https://www.ysu.ac.kr/kor/CMS/Board/Board.do?board_seq=646167&mCode=MN016&mgr_seq=423&mode=view&searchCategory=c002) |

## 측정 방법과 재현

독립 평가자는 공식 웹페이지에서 보이는 접수 기간과 대상 등 짧은 구절을 기록했다. 원문의 줄 순서, 한글, 시각, 숫자 사이의 공백을 보존했고 생략한 중간 구절은 `…`로 표시했다. 재생기는 이미 식별된 공고의 제목과 발췌 본문을 `text/plain`으로 추출기에 전달했다. 본문에서 텍스트를 선별한 만큼 실제 HTML의 태그, 장문 본문, 이미지 공고, 첨부파일, 접근 정책과 게시판 탐색 성능은 별도 시험을 요구한다. 자료에 기록된 모집 상태는 관측 시점에만 해당한다. [입력 발췌](field_excerpts.json)

Python 3.12 이상과 기준 Git 커밋이 있는 체크아웃에서 다음 명령을 실행한다. macOS에서는 가상환경 Python을, Windows PowerShell에서는 같은 가상환경의 `python.exe`를 사용할 수 있다. 결과 파일은 검증 중인 기기의 작업 폴더에 남는다.

```text
python benchmarks/hardening_022/verify_selection.py
python benchmarks/hardening_022/replay_fields.py --output independent-fields.json
```

이전 버전도 같은 재생기에서 비교하려면 별도 체크아웃을 지정한다.

```text
git worktree add --detach ../chiron-rc1-baseline 205b84e64686ad143557c576ce41c15b857a3474
python benchmarks/hardening_022/replay_fields.py --engine-root ../chiron-rc1-baseline --output baseline-fields.json
```

정답은 `panel.json`에서, 추출기에 전달하는 입력은 `field_excerpts.json`에서 읽는다. 평가기는 다섯 건의 예측을 먼저 생성한 후 정답을 불러온다. 당초 고정한 자료가 달라지면 실행을 중단한다. 보고서의 `working_engine_changes`와 `extraction_py_sha256`를 함께 확인하면 커밋되지 않은 추출기를 실행한 결과도 식별할 수 있다. 직접 HTTPS의 대학별 분모, 차단, 저장 및 MCP 응답은 `verify_collection.py`의 독립 평가 보고서에서 확인한다.

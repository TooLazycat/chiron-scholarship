# 연세대 대학원 모집 영문 PDF의 접수 시각

후보 `e545442`는 2026년 12월 5일 15시(한국 시각)에 이 공고의 접수 상태를 `not_confirmed`로 남겼다. 첫 실패는 공식 상세 HTML의 제목을 목록의 공고와 연결하는 단계였다. 따로 보관한 PDF의 텍스트와 시간대 표기는 읽을 수 있었다. [단회 실행 결과](candidate.json)

| 단계 | 재생 결과 |
| --- | --- |
| 상세 HTML과 공고 식별 | 기본 상세 파서가 원본 HTML에서 제목의 일치를 확인하지 못했다. `DETAIL_IDENTITY_UNCONFIRMED`, 첨부 링크 0건. |
| 보관한 영문 PDF의 바이트 판독 | 888,741바이트의 SHA-256을 확인하고 제품의 기본 PDF 파서를 1회 실행했다. macOS의 pypdf 7.2.0이 367줄을 추출했다. 2쪽의 44줄 안에 KST 표기가 있다. |
| PDF를 공고에 연결 | 제품이 반환한 상세 레코드에 PDF를 직접 전달했다. 앞 단계에서 확인된 첨부 링크가 없어 `ATTACHMENT_IDENTITY_UNCONFIRMED`가 반환됐다. |
| 공개 DB에 저장 후 접수 상태 확인 | 시작과 마감 모두 `UNVERIFIED`이며 값은 비어 있었다. 마감 상태는 `unknown`, 접수 상태는 `not_confirmed`였다. |

[공식 공고](https://econdata.yonsei.ac.kr/edm_eco_en/board/notice.do?articleNo=483926&mode=view)의 보관 HTML에는 제목이 게시판의 첫 번째 항목 값(`dd`)에 있다. 등록한 영문 첨부의 공식 링크 위치와 게시일도 [수집 명세](../sources.json)에 남아 있다. 수집자가 판독한 PDF 2쪽의 접수 기간은 12월 1일 10시부터 14일 17시까지(KST)다. 원본에 연결되지 않은 첨부를 제품에 결합할 수 없으므로, 영문 날짜가 정상적으로 연결된 경우 어떤 기간을 반환할지는 이번 결과로 판단할 수 없다.

기본 [수집 실행 경로](../../../../src/chiron/collectors/runtime.py)는 상세 제목과 본문을 확인한 뒤 그 페이지에서 발견한 첨부의 바이트를 파싱한다. 이번에는 상세 단계가 중단된 뒤에도 원인을 구분하기 위해 보관된 PDF를 [제품 파서](../../../../src/chiron/collectors/attachments.py)에 한 번 보내고 [원래의 연결 검사](../../../../src/chiron/collectors/extraction.py)에 대입했다. 공고 레코드에 제목 근거나 첨부 링크, 날짜를 새로 넣지 않았다. 공식 원본의 바이트와 추출한 본문은 보관 폴더에 두고 공개 결과에는 지문, 행 수, 상태만 기록했다. 기존 공식 공고 9건의 점수는 [주 평가](../README.md)에서 확인한다.

## 재현

제품에서 사용하는 pypdf 7.2.0을 갖춘 Python 환경과 원본 보관 폴더가 필요하다. 커밋 `e545442`의 제품 소스만 임시 경로로 추출하고 공개 DB를 새로 만든다. 출력은 새 경로를 지정한다.

```sh
study=verification/final-041/generalization/attachment-probe
result=$(mktemp -d)
python -I "$study/probe.py" ../chiron-041-official-source-20261205 --output "$result/candidate.json"
```

# 수집기 이식성과 검증 범위

### 장학 공고의 행과 열

DOCX, HWPX와 XLSX의 표는 행과 실제 셀 위치를 함께 읽습니다. 병합 정보, 불연속 열, 각주와 프로그램별 행을 평문으로 이어서 자격을 확정하면 다른 대상의 조건이 섞일 수 있습니다. 단순한 두 열짜리 항목표에서는 한 행 안에서만 근거를 찾습니다. 검토가 필요한 표에서는 첨부 해시, 위치와 인용을 남깁니다. 구형 HWP 후보인 pyhwp의 공개 패키지 0.1b15는 소스 배포이고 저장소 라이선스는 AGPL-3.0입니다. 이번 배포에서 새 의존성으로 채택하지 않았습니다. 이미지와 스캔 문서의 OCR은 별도 검증이 필요합니다. [pyhwp 패키지](https://pypi.org/project/pyhwp/), [원본 저장소](https://github.com/mete0r/pyhwp)

## 텍스트 PDF와 첨부

`collectors.attachments.parse_attachment(data, *, filename, content_type="", pdf_backend="auto")`는 파일 형식, 위치가 붙은 텍스트 행과 입력 바이트의 SHA-256을 반환한다. `extract_attachment`는 같은 공고의 상세 본문에서 확인한 첨부 링크와 대조한 뒤 원문 URL, 페이지, 행, 인용, 해시를 필드 근거로 저장한다. 확인되지 않은 링크에서는 마감일을 생성하지 않는다.

| 조건 | 처리 |
| --- | --- |
| `pdf_backend="auto"` | 설치된 pypdf 7.2.0을 별도 Python 프로세스에서 실행한다. pypdf가 없는 macOS에서는 시스템 PDFKit을 사용한다. 고정 버전과 다른 pypdf를 발견하면 `ATTACHMENT_DEPENDENCY_VERSION`을 반환한다. |
| 직접 비교 | `pdf_backend="pypdf"` 또는 `"pdfkit"`을 지정해 동일한 첨부를 비교할 수 있다. 선택한 판독기가 없으면 `ATTACHMENT_UNSUPPORTED`가 된다. |
| 암호, 손상, 용량 | 암호가 걸린 PDF는 `ATTACHMENT_LOCKED`, 잘못된 PDF는 `ATTACHMENT_INVALID`, 제한 초과는 `ATTACHMENT_LIMIT`이다. |
| 이미지와 빈 문서 | 휴대형 판독기는 표시된 이미지와 빈 텍스트만 있는 PDF를 `ATTACHMENT_OCR_REQUIRED`로 구분한다. 빈 페이지, 중첩 양식 속 이미지 등 텍스트나 직접 그린 이미지를 확인할 수 없는 경우는 `ATTACHMENT_NO_TEXT`다. PDFKit도 텍스트가 없으면 `ATTACHMENT_NO_TEXT`를 반환한다. 이미지 파일은 OCR 대기, 구형 바이너리 HWP는 미지원이다. |
| DOCX, HWPX, XLSX, TXT | DOCX 본문 문단, HWPX 본문 구역, XLSX 기본/공유 문자열 셀과 UTF-8/BOM TXT를 표준 라이브러리로 읽는다. 스프레드시트의 수식과 계산 캐시를 사실 근거로 사용하지 않는다. 문자셋을 확인할 수 없는 CP949 TXT는 파싱 오류다. |

휴대형 파서는 Python만으로 배포되는 pypdf `7.2.0`을 사용한다. PDFium 바이너리, 별도 텍스트 추출 실행 파일 및 OCR 모델 설치를 줄이면서 기존 `DocumentLine` 인터페이스를 유지할 수 있다. BSD-3-Clause 배포본의 소스 커밋은 `1aa10eccead290884dde46849bead23ed0fdee2a`다. 공식 wheel SHA-256은 `5edb9b033dd55cecead9303370e6854c1a3b979669bde1c46024cde0228405b1`이다. [공식 배포 파일](https://pypi.org/project/pypdf/7.2.0/#files), [릴리스](https://github.com/py-pdf/pypdf/releases/tag/7.2.0), [라이선스](https://github.com/py-pdf/pypdf/blob/1aa10eccead290884dde46849bead23ed0fdee2a/LICENSE)

### 처리 한도

파일 2,000,000바이트, 40페이지, 180,000자, 4,000행, 벽시계 4초를 상한으로 둔다. 공개 HTTP 전송의 한도는 이보다 낮을 수 있다. PDF 작업자에는 임시 작업 경로와 필요한 최소 환경변수만 전달한다. 부모는 출력을 제한하고 종료 시 자식 프로세스를 회수한다. pypdf에서 주요 스트림의 해제 한도는 8,000,000바이트다. 작업자는 내부 파일 첨부와 액션을 실행하지 않는다. 프로세스 안에서 소켓 생성, 다른 프로그램 실행, 쓰기, 인터프리터와 파서 외부 파일 읽기도 차단한다. 이 제한은 해당 고정 파서를 대상으로 한다. [pypdf 보안 한도](https://pypdf.readthedocs.io/en/7.2.0/user/security.html)

| 운영체제 | pypdf 프로세스 제한 | 실제 확인 |
| --- | --- | --- |
| macOS | CPU 3초 및 부모가 약 10ms마다 RSS 256MiB를 확인한다. 반복적으로 측정할 수 없으면 중단한다. RSS 표본 사이의 순간 초과는 가능하다. | arm64, macOS 27.2.1, CPython 3.12.16 및 3.14.7 |
| Linux | CPU 3초 및 `RLIMIT_AS` 256MiB | 이번 로컬 환경에는 해당 운영체제의 실행 호스트가 없었다. |
| Windows | Job Object에 CPU 3초, 프로세스당 256MiB, 프로세스 1개를 설정한다. 적용 실패 시 `ATTACHMENT_ISOLATION_UNAVAILABLE`이다. | 이번 로컬 환경에는 해당 운영체제의 실행 호스트가 없었다. |

기본 배포의 파서 경로는 `src/chiron/collectors/pdf_worker.py`로 고정된다. 처리기 변경 시 정품 배포본의 라이선스, 해시, 한도를 재점검하고 아래 독립 회귀 검사를 실행한다. 운영 코드가 스스로 패키지를 설치하거나 업데이트하지 않는다.

### 재현용 자료

`tests/fixtures/portable-korean-notice.pdf`는 프로젝트가 작성한 두 줄의 한글 문장과 날짜를 담는다. 표준 한국어 CID 글꼴 참조를 사용하며 외부 글꼴 파일을 배포하지 않는다. 2,637바이트, SHA-256 `62ed3453654f283c7b7928a68b293c56b78009a914154bc9256217f110e051d8`이다. 두 판독기 모두 동일 바이트에서 마감 근거를 `PDF p1 line 2`로 읽었고, KST 17시를 `2027-01-15T08:00:00+00:00`로 저장했다. 두 줄이 일치하는 별도 기계 검증이 있으므로 새 OS에서도 같은 결과를 확인할 수 있다. 회색 픽셀만 담은 1,626바이트 PDF는 별도 OCR 상태를 검증한다. 테스트에는 ReportLab과 이미지 라이브러리가 필요하지 않다. 2026-11-28에 같은 공식 wheel로 만든 macOS의 Python 3.12.16 및 3.14.7 격리 환경에서 아래 회귀 테스트 81개가 각각 모두 통과했다. PDF 추가 기능이 없는 3.12에서는 79개가 통과하고 pypdf 전용 2개가 건너뛰어졌다.

### 실제 대학 첨부

2026-11-28에 한경국립대학교 학생, 취업과가 게시한 전시산업 대학생 경진대회 공고문의 원본 PDF 186,177바이트, 4쪽을 확인했다. 두 판독기 모두 2쪽에서 **2026년 7월 21일 18시 KST**를 읽었다. 원문 SHA-256은 `a1b7b28cf6c78b78cad1481c6abcf8815582bb88be331cc83dd6a4db8f6266a7`다. pypdf는 112개 텍스트 행 중 2쪽 9행, PDFKit은 113개 중 2쪽 8행에 같은 문장을 두었다. 필드의 `method`에 pypdf 버전 또는 PDFKit의 macOS 버전을 기록해 원문 해시와 함께 해당 행을 재현할 수 있다. [대학 게시글](https://www.hknu.ac.kr/bbs/kor/597/97020/artclView.do), [공식 첨부](https://www.hknu.ac.kr/bbs/kor/597/113163/download.do)

이 검사는 공개 게시글의 첨부를 브라우저로 내려받아 두 판독기에 같은 파일을 입력했다. 엔진의 직접 HTTPS 경로는 robots 확인 요청 1회에서 `ROBOTS_UNVERIFIED`로 종료했다. 공개 게시글 제목과 첨부 링크만 옮긴 재생 자료에서 첨부의 출처가 확인되는지도 별도로 검사했다. 원문 파일은 배포물에 동봉하지 않는다.

## 게시판과 상세 필드

다음 쪽으로 이동할 때 원본 링크에 표시된 번호, 쪽 번호 또는 offset과 한 페이지 크기를 대조한다. `2 2 페이지로 이동`처럼 접근성 문구와 화면 번호가 중복되는 경우 두 숫자가 일치해야 한다. 일부 대학 게시판은 첫 요청에서 디렉터리 주소를 제공하고, 다음 링크에서 같은 디렉터리의 `index.*` 문서를 사용한다. 이 경우 호스트, 게시판 식별자와 기타 필터가 같고 다음 링크가 학습 페이지에 실제로 게시되어야 한다. 서로 다른 게시판, 변경된 검색 필터, 가리키지 않은 별칭은 검증에 실패한다. 대한민국 대학 공고의 괄호 필드명과 요일이 있는 날짜 범위, 서술형 접수 마감도 독립 예제로 검사한다. 이의신청, 환불, 부정문을 제출 마감 근거에서 배제한다.

2026-11-28에는 저장해 둔 공식 페이지 링크와 발췌를 같은 시료로 재생했다. 수치, 입력 해시 및 PDF 판독 결과는 [측정 증거 JSON](../../benchmarks/compatibility/collection_021.json)에 있다. 변경 후 수치는 해당 페이지 형식의 실패를 진단한 후 재측정한 값이다. 두 번째 별도 대학 집합의 입력 SHA-256은 `c8be9bb66bdd1a0e3d008996719707cc8eb1d89faff853844f72d1bea108a38b`다.

| 지표 | v0.2.0-rc.1 | v0.2.1 변경 후 |
| --- | ---: | ---: |
| 별도 사전 선정 4개 대학 중 규칙 검증 | 1/4 | 2/4 |
| 관측된 두 학교에서 검증 규칙에 맞은 제목, URL | 17/27 | 27/27 |
| 다음 쪽 이동으로 얻은 고유 공고 | 0/20 | 20/20 |
| 기존 개발 시료 4개 대학의 검증, 공고, 다음 쪽 고유 공고 | 3/4, 38/62, 35/59 | 3/4, 38/62, 35/59 |
| 독립 학교 상세 29건 중 고정 마감 일치 | 20/25 | 20/25 |
| 같은 학교 상세의 비고정 4건에 단일 마감을 잘못 부여 | 0/4 | 0/4 |
| 같은 학교 상세의 추출한 마감 인용이 입력 원문과 일치 | 20/20 | 20/20 |
| 비교과 카드 / 혼합 20건 / 별도 8건의 고정 마감 일치 | 84/84, 11/13, 3/5 | 84/84, 11/13, 3/5 |

별도 대학 4곳 중 원문 두 페이지를 확보한 곳은 2곳이다. 미관측 2곳의 지원 상태는 미확인이며, 고정 마감 25건 중 판독하지 못한 5건도 분모에 포함했다. 표의 측정은 공개 응답을 재생한 결과이며 실시간 HTTPS 도달률이나 신규 독립 대학에서 검증된 일반화 성능으로 합산하지 않는다.

프로젝트의 가상환경에 `python -m pip install '.[pdf]'`로 PDF 추가 기능을 설치한 뒤 다음 명령을 실행한다. 아래 세 명령은 설치와 입력 자료가 준비된 뒤 네트워크 없이 실행할 수 있다. PDF 추가 기능의 테스트가 건너뛰어진 환경은 이식성 검증으로 집계하지 않는다.

```sh
python -m unittest tests.test_collection_portability tests.test_extraction tests.test_factory tests.test_runtime_collection
python benchmarks/evaluation/run.py --panel fieldwork --output fieldwork-results.json
python benchmarks/evaluation/board_rules.py --input benchmarks/fieldwork/board_confirmation.json --input-sha c8be9bb66bdd1a0e3d008996719707cc8eb1d89faff853844f72d1bea108a38b --baseline-report benchmarks/evaluation/board_confirmation_results.json --stage after_diagnosis --output board-results.json
```

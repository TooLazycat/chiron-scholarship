# 문서의 표 좌표와 한국어 OCR

2026년 12월 2일, Apple M1 macOS arm64에서 문서 원문에 기록된 셀 주소와 이미지에서 추정한 셀을 각각 평가했다. 스캔은 한국어 Tesseract.js를 실제로 실행했다. 팀원 봉인 자료, 개인 기록, 외부 모델 호출은 사용하지 않았다.

## HTML과 Word 원문 좌표

v0.3.2 제품 커밋 `7a23d3e`에서 HTML과 DOCX 판독기가 행 안의 물리적 순번을 셀의 열 좌표로 기록했다. 앞선 셀이 두 열에 걸치거나 이전 행에서 현재 열까지 이어지면 오른쪽 셀의 인용 위치가 틀렸다. 제품 경로에서 HTML 행 그룹과 병합 범위, DOCX의 선행 생략 열과 `gridSpan`을 읽어 각 셀이 시작하는 열을 계산한다. 축약된 HTML에 경계가 겹치거나 지원 범위를 넘으면 해당 표에는 ‘원문 N번째 셀’ 위치를 남긴다. Word에서는 산출할 수 없는 너비 이후의 셀을 행 안의 원문 순서로 표시한다. 병합 셀의 내용 복제와 자격 확정은 수행하지 않는다. [HTML 표 처리 모델](https://html.spec.whatwg.org/multipage/tables.html#processing-model-1) · [Word 행의 선행 열](https://learn.microsoft.com/en-us/dotnet/api/documentformat.openxml.wordprocessing.gridbefore?view=openxml-3.0.1)

| 입력과 채점 단위 | v0.3.2 | 개발판 |
|---|---:|---:|
| 직접 작성한 표 7개, 모든 셀 주소와 모호한 주소의 보류가 일치한 표 | 1/7 | 7/7 |
| W3C WAI의 공개 표 1개, 원문 행과 셀 순번별 열 주소 | 13/25 | 25/25 |

W3C WAI의 ‘Poster availability’ 예제는 구현과 개발 표 시험을 마친 후 공식 페이지의 코드 보기에서 가져왔다. 영역을 임의로 바꾸지 않고 일반 공고 본문 래퍼에 넣어 기존 상세 판독기로 읽었다. 두 게시물 그룹에 걸친 병합 행을 검사한다. 실제 장학금 공고의 정답 표는 이번 측정에 없다. 변환된 텍스트·속성 토큰의 SHA-256은 두 실행 기록에 있다. [공개 표와 원문](https://www.w3.org/WAI/tutorials/tables/irregular/) · [기존 판독 결과](coordinates-v032.json) · [개발판 결과](coordinates-v033.json) · [회귀 사례](../../../tests/test_document_coordinates.py)

## 한국어 스캔 표

같은 PNG와 한국어 모델로 전체 페이지 자동 배치와 셀별 단일 블록 판독을 비교했다. 셀 후보는 영상에서 찾은 수평·수직 실선과 닫힌 사각형을 사용한다. 사라진 내부 경계가 사각형을 만들면 병합 범위를 부여한다. 기울기 보정, 다중 표, 끊어진 선 복구, 무테 표 판독은 실험 범위 밖이다. 일부가 지워진 경계는 보류할 수 있으나 선 전체가 지워지면 진짜 병합과 구별하기 어렵다. [Tesseract의 표 인식 설명](https://tesseract-ocr.github.io/tessdoc/ImproveQuality.html#tables-recognition)

| 합성 입력 | 전체 페이지 중요 값과 위치 | 셀 분할 후 중요 값과 위치 | 분할 후 행·열·병합 범위 및 위치¹ | 전체 / 분할 문자 편집 거리² |
|---|---:|---:|---:|---:|
| 기존 v0.3.2의 표, 한 열에 라벨과 값 | 0/3 | 3/3 | 3/3 | 30 / 0 (30자) |
| 새 병합 표, 첫 실험 실패 후 원인 분석에 사용 | 0/3 | 3/3 | 9/9 | 42 / 1 (38자) |
| 두 번째 병합 표, 수정 전에 정답을 고정 | 0/3 | 3/3 | 6/6 | 20 / 2 (23자) |

¹ 0부터 시작한 행·열, 행·열 병합 너비 및 셀의 네 경계가 정답과 맞아야 한다. 픽셀 오차는 각 경계에서 2 이하다. 합성 도판에서 불필요한 셀은 0개였다. 시험값의 위치는 원본 페이지에 되돌린 OCR 줄의 중심점으로 검사했다. 셀별 값은 정규화한 전체 셀 텍스트도 일치해야 한다.

² 정답 셀별 레벤슈타인 거리의 합이다. 전각 숫자나 문장부호를 임의로 정정하지 않고 NFC 정규화와 공백 제거만 적용했다. 전체 페이지 출력은 줄 중심점이 속한 정답 셀에 배치해 평가했다. 삽입 오류로 편집 거리가 참조 문자 수를 넘을 수 있다. 중요 값은 모두 복원했으나 ‘전공’ 등의 라벨에는 오류가 남았다.

첫 시도는 가로선이 없는 위치에서 한글 글자 획의 밀도를 경계 손상으로 해석해 첫 병합 표 전체를 보류했다(0/9셀). 연속된 선분 길이로 글자와 경계를 구분하자 두 병합 표에서 행·열을 복원했다. 빈 이미지, 무테 표, 세로선 일부가 지워진 표에는 세 경우 모두 셀을 출력하지 않았다. 전체 과정을 두 번 실행해 이미지 지문, 문자 오류, 좌표와 통제 결과가 일치했다. 세 이미지의 전체 페이지 판독 시간 합은 251ms, 셀 18개 판독은 301ms였다. 6개 입력의 분할 및 결과 PNG 쓰기에 95ms가 추가됐다. 전체 페이지 워커의 최대 RSS는 약 166MiB, 셀별 워커는 약 142MiB였다. 준비 시간 및 상위 Python 프로세스 메모리는 별도다. [첫 실패 결과](first-run.json) · [원문·모델 지문 및 최종 실제 출력](table-ocr.json) · [첫 도판](transfer-panel.json) · [추가 도판](repeat-panel.json)

OCR 경로는 선택형 연구 코드에 두었다. 공개 기관에서 받은 스캔 정답, 기울어지거나 흐린 원문, 실선이 없는 표까지 검증한 뒤에 제품 채택을 판단한다. 공개 기본 설치와 자격 판단 의존성에는 추가하지 않았다. 한국어 모델과 WASM 배포 버전·지문·이용 조건은 이전 실험과 같으며 이번 실행에서도 워커가 대조했다. [모델 출처와 이용 조건](../../032-next/models/provenance.json) · [기존 PDF·HWP·HWPX 원문 및 결과](../../032-next/documents/README.md) · [이전 Docling 비교](../../prebuilder-oss/documents/README.md)

## 재현

검토된 로컬 Node, WASM 구성 요소, 한국어 학습 파일과 시스템 글꼴을 준비한다. 출력은 새 파일 경로여야 한다. `NODE_PATH`는 격리된 Node 패키지 경로다. 이전 밀도 기준을 다시 시험하려면 `--edge-method mean-coverage`를 붙인다. 모델 파일과 글꼴은 배포하지 않는다.

```sh
python verification/033/documents/table_ocr.py /path/to/node /path/to/lang /System/Library/Fonts/AppleSDGothicNeo.ttc /tmp/ocr-repeat.json
PYTHONPATH=src python -m unittest tests.test_document_coordinates tests.test_scholarship_tables tests.test_document_structure_rc6
```

W3C 예제의 ‘Poster availability’ 전체 표 코드 한 개를 로컬 파일에 저장한다. 저장소 루트에서 아래 명령을 수행한다. 초기 버전을 측정할 때는 해당 소스 트리의 `src`를 `PYTHONPATH`의 첫 항목에 두고 개발판 테스트가 포함된 현재 저장소를 두 번째로 둔다. 제품 소스 커밋 및 실제 판독기 파일 지문이 결과에 기록된다.

```sh
CHIRON_BASE_COMMIT="$(git rev-parse HEAD)" CHIRON_TREE_STATE=development_worktree PYTHONPATH="src:." python verification/033/documents/source_coordinates.py /tmp/irregular-table.html /tmp/source-positions.json
```

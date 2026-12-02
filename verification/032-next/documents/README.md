# 학년 조건 검증과 첨부 판독

2026년 12월 2일 macOS 27.2.1 arm64에서 PR #15 병합 커밋 `9664890`과 개발 코드를 같은 입력에 적용했다. 이번에 작성한 자료는 학년 공고 한 건, 중첩 표가 있는 HWPX 한 건, 두 페이지짜리 한국어 PDF 한 건이다. 바이너리 HWP는 pyhwp 저장소의 고정된 공개 시험 파일 두 건을 사용했다. 어느 시험에도 팀원이 보관한 독립 평가 20건이나 개인 DB를 사용하지 않았다.

## 지원 자격

합성 공고는 두 요건 중 하나를 요구한다. 첫 항목은 ‘2~4학년’, 둘째 항목은 ‘재학생’이다. 개발자가 작성한 모의 모델 응답은 첫 항목을 ‘4학년 또는 2, 3학년’으로 나누었고 재학생 조건도 그대로 남겼다. 검토를 통과한 제안만 임시 공개 저장소에 적용한 뒤 다시 읽어 판정했다. 새 모델 호출은 0회였다. [같은 입력의 rc1 기록](rc1.json), [개발판 기록](development.json), [회귀 시험](../../../tests/test_hybrid_year_scope.py)

| 프로필 | 기대 | rc1 | 개발판 |
|---|---|---|---|
| 3학년 휴학생 | 적격 | 확인 필요 | 적격 |
| 5학년 재학생 | 적격 | 확인 필요 | 적격 |
| 5학년 휴학생 | 부적격 | 확인 필요 | 부적격 |
| 학년 미입력, 휴학 | 확인 필요 | 확인 필요 | 확인 필요 |
| 5학년, 학적 미입력 | 확인 필요 | 확인 필요 | 확인 필요 |

원문에서 학년을 빼거나 늘린 제안, 학적을 빼거나 OR를 AND로 바꾼 제안은 두 버전 모두 4/4 충돌로 돌려보냈다. 추가 지역 제한을 넣으면 두 버전 모두 요건 완전성을 보류했다. 이 결과가 확인한 범위는 한 공고에서 학년 집합을 여러 선택지로 표현한 경우다.

기존 개발 공고 13건과 프로필 4개에는 종전의 모델 응답을 그대로 재생했다. rc1과 개발판 모두 하이브리드 판정 일치 33/52, 적격 회수 5/12, 잘못된 적격 0/40, 잘못된 부적격 0/36이었다. [입력 지문과 항목별 분자 및 분모](development-panel.json)

## 문서 판독

| 실험 입력 | rc1 | 개발판 또는 외부 후보 |
|---|---|---|
| 한국어 HWPX, 구역 2개, 중첩 표, 각주와 미주 3개 | 각주 블록 1/3. 셀의 ‘재학생’ 뒤에 ‘휴학생 제외’를 이어 붙였다. | 각주 블록 3/3. 셀 안의 두 주석은 각각 `table 1 R1C2`, `table 2 R1C1`로 찾아간다. 해당 행과 주석은 검토 대상으로 남긴다. |
| 한국어 PDF, 페이지마다 공통 표제행과 다른 장학 유형 및 각주 | pypdf 7.2.0으로 유형과 학적, 각주 텍스트의 쪽 위치를 모두 보존했다. 셀 배열 복원은 0/2쪽이다. | 개발판의 기본 판독 결과도 같다. 격리된 pdfplumber 0.11.9는 두 페이지 모두 정확한 2×2 셀 배열을 반환했다. |
| 바이너리 HWP 5.0.1.7, 공개 예제 2건 | 두 파일 모두 `ATTACHMENT_UNSUPPORTED` | 개발판도 두 파일을 보류했다. 별도 pyhwp 시험은 두 OLE 컨테이너에서 본문 스트림을 풀고 업스트림이 명시한 레코드와 필드를 재현했다. |

HWPX 시험은 상세 공고에서 연결한 첨부 URL로 원본을 대조했다. 블록에서 각주를 분리해도 ‘휴학생 제외’의 적용 대상은 사람이 확인해야 한다. PDF에서는 페이지에 각주 문구가 남았는지와 표 셀이 복원됐는지를 따로 셌다. 두 페이지의 표에서 얻은 결과로 실제 기관의 병합 셀이나 스캔 표의 판독률을 추정할 수 없다. [HWPX 원문 생성과 검증](../../../tests/test_office_cell_notes.py), [시험 PDF](korean-form.pdf), [pdfplumber 실제 출력](pdfplumber.json)

별도 프로세스에서 한 차례 측정한 PDF 판독 시간은 rc1 485ms, 개발판 509ms, pdfplumber 23ms였다. 같은 프로세스에서 모듈을 가져온 뒤 잰 값으로, CHIRON에는 PDF 워커 시작 시간이 포함된다. 각 실험의 부모 프로세스 최대 RSS는 38.9, 38.8, 44.3MiB였다. CHIRON 워커를 포함한 자식 프로세스의 최대 RSS는 각각 88.8, 88.9MiB였다. 운영 지연 시간이나 전체 메모리 동시 사용량으로 일반화하기에는 표본이 작다.

### 바이너리 HWP의 시험 범위

pyhwp 0.1b15와 olefile 0.47을 임시 디렉터리에 준비했다. 공개 Git blob과 SHA-256을 확인하고 olefile의 읽기 모드, 모듈 진입점, 임포트와 라이선스를 검토했다. pyhwp는 AGPL-3.0-or-later이고 olefile에는 BSD 2-Clause와 PIL 라이선스 문구가 있다. 12월 1일자 PyPA 자문 DB 커밋 `4ce8decc`에는 두 이름으로 등록한 디렉터리가 없었다. 배포물 전체의 보안성이나 다른 버전의 상태까지 확인한 결과는 아니다. 입력과 코드 지문을 다시 확인한 격리 프로세스에서 Python 모듈만 불러왔다. [pyhwp 배포물](https://pypi.org/project/pyhwp/0.1b15/), [olefile 라이선스](https://github.com/decalage2/olefile/blob/ae8e110e90965f2648052b29f1b3da2c39465001/LICENSE.txt), [PyPA 자문 DB 스냅샷](https://github.com/pypa/advisory-database/tree/4ce8decc63bec36f165a8e1ff3293f2db708c4e9)

- `sample-5017.hwp`의 0번 구역에서 레코드 128개, 표 3개, 셀 9개를 읽었다. 32번 레코드가 첫 행 첫 셀이며 행과 열에 걸친 칸 수, 폭, 높이가 업스트림 검사와 일치했다. [공개 HWP 원본](https://github.com/mete0r/pyhwp/blob/1b9f3eb82c1e488e0c5259f16dfc679840596898/tests/hwp5_tests/fixtures/sample-5017.hwp)
- `footnote-endnote.hwp`의 0번 구역에서 각주 2개와 미주 2개를 읽었다. 6번 레코드에 있는 각주 구분선의 위아래 여백 850과 567도 업스트림 검사와 일치했다. [공개 HWP 원본](https://github.com/mete0r/pyhwp/blob/1b9f3eb82c1e488e0c5259f16dfc679840596898/tests/hwp5_tests/fixtures/footnote-endnote.hwp)

두 파일 모두 업스트림 개발 예제다. 실제 장학금 HWP의 자격 조건이나 원문 인용 품질은 추가 검증이 필요하다. pyhwp와 pdfplumber는 제품 기본 설치에 추가하지 않았다. Docling의 기존 HTML 검사 2/4와 PDF 모델의 미실행 상태는 이전 기록에서 확인할 수 있다. [업스트림 비교 기준](https://github.com/mete0r/pyhwp/blob/1b9f3eb82c1e488e0c5259f16dfc679840596898/tests/hwp5_tests/test_binmodel.py), [HWP 실행 지문과 결과](hwp5.json), [기존 Docling 실험](../../prebuilder-oss/documents/README.md)

## 재현

`RC1`에 깨끗한 `9664890` 체크아웃 경로를 둔다. `HWP_SAMPLES`에는 위 공개 HWP 원본 두 개를 원래 이름으로 저장한다. `PDF_PYTHON`은 검토를 마친 pdfplumber 0.11.9 환경을, `HWP_PYTHON`은 six 1.17.0이 있는 격리 Python을 가리킨다. HWP 시험에 전달하는 `OLEFILE_DIR`에는 고정 커밋의 `olefile.py`, `__init__.py`와 저장소의 `LICENSE.txt`가 필요하다. 시험기는 파일 지문이 다르면 실행을 거부한다.

```sh
STUDY=verification/032-next/documents
python -I "$STUDY/compare.py" --engine "$RC1" --hwp-folder "$HWP_SAMPLES"
python -I "$STUDY/compare.py" --engine . --hwp-folder "$HWP_SAMPLES"
python -I "$STUDY/compare.py" --panel-against "$RC1"
"$PDF_PYTHON" -I "$STUDY/compare.py" --pdfplumber
"$HWP_PYTHON" -I -B "$STUDY/hwp_probe.py" --archive "$PYHWP_ARCHIVE" --olefile "$OLEFILE_DIR" --samples "$HWP_SAMPLES"
```

PDF 원본은 ReportLab 4.4.9에서 고정 날짜와 기본 한국어 CID 글꼴로 생성했다. 같은 원본을 다시 만들 때는 [생성 코드](write_form.py)를 사용한다. 원본 파일을 입력으로 주면 CHIRON에는 생성용 패키지가 필요하지 않다.

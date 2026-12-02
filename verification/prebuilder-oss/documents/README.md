# 문서 판독과 하이브리드 자격 검증

2026년 12월 2일에 공개 태그 v0.3.1의 제품 커밋 `13a8d81`과 개발판을 같은 입력으로 비교했다. 알려진 답이 있는 개발 자료는 성능 회귀를 확인하는 데 사용했다. 팀원이 보관하는 독립 장학금 20건은 사용하지 않았다.

## 자격 판정

공개된 합성 공고 13건에 합성 프로필 네 개를 각각 적용했다. 두 제품에 같은 모델 제안 네 건을 재생했다. 새 모델 호출은 0회였다. [정답 지문과 판정 원자료](hybrid.json)

| 항목 | 공개 알파 하이브리드 | 개발판 규칙 | 개발판 하이브리드 | 기록된 모델 단독 |
|---|---:|---:|---:|---:|
| 전체 판정 일치 | 30/52 | 30/52 | 33/52 | 46/52 |
| 적격 기회 회수 | 3/12 | 3/12 | 5/12 | 12/12 |
| 잘못된 적격 확정 | 0/40 | 0/40 | 0/40 | 2/40 |
| 잘못된 부적격 확정 | 0/36 | 0/36 | 0/36 | 0/36 |

달라진 세 판정은 모두 선택 요건 두 개를 제시한 공고 한 건에서 나왔다. 개발판은 두 신청자를 적격으로, 한 신청자를 부적격으로 판단했고 세 결과 모두 개발 정답과 일치했다. 독립된 다른 공고에서 재현되는지는 아직 확인하지 못했다.

수집할 때 출처가 밝힌 표제, 연결 연산, 개별 목록 항목과 추가 요건이 없다는 문장의 물리적 경계를 보존한다. 모델이 제시한 논리식에 대해 각 개별 조건을 대조하고 참, 거짓, 미확인 상태에서 의미가 같은지 검사한다. 정확히 같은 조건 집합의 최대 여섯 조건까지 수학적 동치를 검사한다. 필요한 근거나 종료 문장이 빠졌으면 유보한다. 검토 결과를 다시 읽을 때는 현재 문서의 인용, 근거 위치, 원문 해시 및 목록 경계 지문을 다시 대조한다. [제안 검증](../../../src/chiron/proposal_scope.py), [범위와 근거 회귀](../../../tests/test_closed_list_proposal.py)

## M1 문서 판독 실험

PDF 세 건은 한국어 공고, 이미지로만 이루어진 문서, 직접 만든 2쪽 목록과 표다. 목록 순서, 한국어 마감, 각주의 페이지, 두 번째 쪽의 표 문자, 2행 2열의 셀 구조, 이미지 문서의 OCR 필요 표시를 확인했다. 각 후보는 같은 세 파일을 세 번, 새 프로세스의 임시 폴더에서 읽었다. 포함한 시간은 시작과 종료를 포함한 중앙값이다. 메모리는 세 번 중 최대 개별 프로세스 RSS다. 부모와 자식이 동시에 점유한 메모리의 합은 측정하지 않았다. [입력 지문과 개별 검사](parsers.json)

| 실행 경로 | 검사 통과 | 중앙값 | 최대 RSS | 관찰한 차이 |
|---|---:|---:|---:|---|
| v0.3.1, pypdf 7.2.0 | 5/6 | 609 ms | 41.0 MiB | 표 문자는 찾았고 네 셀의 대응 관계는 반환하지 않았다. |
| 개발판, pypdf 7.2.0 | 5/6 | 582 ms | 41.4 MiB | 공개 알파와 여섯 판정이 같았다. |
| Poppler 26.11.0, pdftotext -layout | 4/6 | 159 ms | 26.9 MiB | 두 열의 문자와 페이지를 읽었다. 셀 구조와 OCR 필요 상태는 반환하지 않았다. |
| pdfplumber 0.11.9 | 5/6 | 260 ms | 46.4 MiB | 표 셀 4/4를 복원했다. 이미지 전용 문서에서 빈 텍스트를 반환했다. |

공개 알파와 개발판 모두 별도의 HTML과 HWPX 구조 검사 8/8을 통과했다. 형식마다 목록 순서, 물리적 표 셀, 각주, 근거 위치 존재를 검사했다. PDF에 대한 속도 차이에는 파서 외에 CHIRON이 세 문서마다 격리된 판독기를 실행하는 비용도 포함된다. pdfplumber에는 샘플 한 표에서 이득이 있었지만 실제 공고의 병합 셀이나 페이지가 넘어가는 표에서 재현되는지는 미확인이다. 두 후보를 제품 파서로 활성화하지 않았다.

같은 HTML 공고 한 건을 Docling 2.155.0의 HTML 백엔드로 실제 변환했다. 페이지 렌더링과 외부 리소스 읽기를 껐다. Docling은 제목, 목록 순서, 2×2 표를 복원하고 Markdown으로 내보냈다. 문장 “※ 각주: 중복 신청 불가”는 일반 본문으로 분류됐고 표·텍스트의 원문 위치는 모두 비어 있었다. [HTML별 검사와 변환 결과](docling-html.json)

| 같은 HTML을 읽은 경로 | 목록·셀·각주·원문 위치 | 실행시간 중앙값 | 최대 RSS |
|---|---:|---:|---:|
| v0.3.1 | 4/4 | 107 ms | 31.4 MiB |
| 개발판 | 4/4 | 109 ms | 31.5 MiB |
| Docling Slim HTML, 모델 없이 실행 | 2/4 | 813 ms | 153.8 MiB |

HTML 워커가 요구하는 배포물 44개의 설치 기록에는 총 116.3 MiB가 기재돼 있다. pdfplumber와 종속 패키지는 39.6 MiB, 네이티브 Poppler 묶음은 디스크 할당량 40.1 MiB였다. 파일 크기와 실행 중 메모리는 따로 측정했다. [실행 모듈과 파일 지문](runtime-inventory.json)

## 지정한 외부 기술

| 기술과 고정점 | 기능, 조건, 의존성 | 이번 시험과 결정 |
|---|---|---|
| Docling 2.155.0, `4335cd36b13d927a3d3bc71d6b08e351251e6ff4` | 레이아웃 분석, 표 구조 복원, OCR 백엔드, 문서 객체와 위치 정보. MIT 코드와 개별 모델에는 별도 조건이 적용된다. 공식 기본 모델 카드에는 CDLA-Permissive-2.0과 Apache-2.0이 기재돼 있다. 메타 패키지는 Python 3.10 이상 4 미만을 선언한다. | 11월 30일 공개된 공식 메타 휠 5,367 B, Slim 1,329,891 B, Core 367,986 B의 실제 SHA-256을 대조했다. Mac M1, Python 3.14.7에서 검토한 종속 휠을 사용해 HTML 변환 세 번과 `pip check`를 통과했다. 초기 3.12 시험은 오프라인 후보 파일이 부족해 설치가 중단됐다. 표본의 각주와 출처가 손실되고 RSS가 커 HTML 어댑터 채택을 보류했다. 동일 PDF 세 개의 형식을 식별했고 HWPX는 `InputFormat`에 없으며 실제 HWPX 입력도 미지원으로 분류됐다. 표와 레이아웃 모델을 포함하는 PDF·OCR 구성의 크기, 속도, 메모리 및 Windows/Linux·Python 3.13의 실행은 미측정이다. |
| Tesseract 5.5.5, `4292f6890aa86ef64eba32090358f40f69dd6d28` | Leptonica 이미지 판독과 언어별 LSTM OCR. 소스와 tessdata_fast는 Apache-2.0이며 언어별 가중치의 버전 및 해시도 고정해야 한다. 네이티브 CLI는 Python ABI와 독립적이다. Homebrew가 Apple Silicon용 바이너리를 제공한다. | 11월 26일 보안 수정판을 확인했다. 공식 소스 2,092,678 B를 내려받아 다음 Homebrew 지문과 대조했다. SHA-256은 `b02cf6f37cfc95be5bf7e4b2d39e51997b1ac41f7beb4e2bd16777bb67561c79`이다. 로컬 실행 파일과 한국어 가중치가 준비되지 않아 OCR 0건이다. Windows/Linux와 Python 연동, RSS와 지연, 한국어 문자 오류율은 미측정이다. |
| pyhwp 0.1b15, `1b9f3eb82c1e488e0c5259f16dfc679840596898` | OLE 기반 HWP5 레코드 해석, AGPL-3.0-or-later. 배포 메타데이터에 olefile, lxml, cryptography가 있다. PyPI 최신은 2020년 5월 베타로 3.5~3.8을 열거한다. | 업스트림 SHA-256과 일치하는 218,143 B 소스에서 필요한 Python 모듈을 임시 폴더에 꺼내 Python 3.14에서 실행했다. 작성한 HWP5 문단 레코드 3/3의 한국어 텍스트와 UTF-16 위치가 일치했다. 이 시험은 OLE 컨테이너의 해제, 표나 실제 HWP, HWPX 및 다른 플랫폼의 성공을 뜻하지 않는다. 정식 지원과 유지 비용이 불확실해 제품에 추가하지 않았다. |

[Docling 공식 릴리스](https://github.com/docling-project/docling/releases/tag/v2.155.0), [PyPI 배포 및 의존성](https://pypi.org/project/docling/2.155.0/), [설치 및 백엔드](https://docling-project.github.io/docling/getting_started/installation/), [공식 모델 이용 조건](https://huggingface.co/docling-project/docling-models), [Docling 공개 취약점](https://osv.dev/list?ecosystem=PyPI&q=docling).

[Tesseract 공식 릴리스](https://github.com/tesseract-ocr/tesseract/releases/tag/5.5.5), [공식 보안 공지](https://github.com/tesseract-ocr/tesseract/security/advisories), [Homebrew 패키지 지문과 배포 환경](https://formulae.brew.sh/api/formula/tesseract.json), [언어 모델 라이선스](https://github.com/tesseract-ocr/tessdata_fast).

[pyhwp 공식 저장소 및 라이선스](https://github.com/mete0r/pyhwp), [베타 배포와 SHA-256](https://pypi.org/project/pyhwp/0.1b15/), [소스 문서](https://pyhwp.readthedocs.io/en/latest/).

문서의 입력 형식과 의존성 버전에 따라 취약점 적용 범위가 달라진다. Docling과 Tesseract에서 최근 수정 공지를 확인했다. pyhwp의 현재 취약점 범위와 전체 의존성 폐쇄는 검증하지 못했다. Poppler는 배포처의 패치가 달라질 수 있다. 이 시험은 직접 만든 문서와 저장소의 고정 표본으로 한정했고 외부 파서가 판정 결과나 사용자 DB를 쓰는 경로는 추가하지 않았다. [Poppler 변경 기록](https://poppler.freedesktop.org/), [Poppler 보안 추적](https://security-tracker.debian.org/tracker/source-package/poppler), [pdfplumber의 표 복원과 의존성](https://github.com/jsvine/pdfplumber), [pdfminer.six 보안 공지](https://github.com/pdfminer/pdfminer.six/security/advisories).

## 재현

아래 `ALPHA`는 v0.3.1 제품 태그를 체크아웃한 폴더다. `DEV_PYTHON`은 CHIRON 고정 의존성이 있는 Python, `PDFPLUMBER_PYTHON`은 비교한 pdfplumber가 들어 있는 Python이다. `PDFTOTEXT`에는 Poppler 실행 파일, `OUTPUT_DIR`에는 비교 결과를 쓸 폴더를 지정한다. 두 파서 실행 경로는 벤치마크가 사용하고 제품 기본 설치에는 포함하지 않는다.

```sh
STUDY=verification/prebuilder-oss/documents
"$DEV_PYTHON" -I "$STUDY/replay_hybrid.py" --alpha "$ALPHA" --output "$OUTPUT_DIR/hybrid.json"
"$DEV_PYTHON" -I "$STUDY/compare_parsers.py" --alpha "$ALPHA" --candidate-python "$PDFPLUMBER_PYTHON" --poppler "$PDFTOTEXT" --output "$OUTPUT_DIR/parsers.json"
"$DEV_PYTHON" -I "$STUDY/compare_parsers.py" --alpha "$ALPHA" --docling-python "$DOCLING_HTML_PYTHON" --output "$OUTPUT_DIR/docling-html.json"
"$DEV_PYTHON" -I "$STUDY/probe_distributions.py" --archives "$REVIEWED_ARCHIVES" --record-python "$SIX_PYTHON" --offline-python "$PDFPLUMBER_PYTHON" --output "$OUTPUT_DIR/distributions.json"
```

`DOCLING_HTML_PYTHON`에는 [검토한 휠과 실행 의존성](runtime-inventory.json)을 설치한 실험용 Python을 지정한다. 후보의 HTML 백엔드만 사용했고 전체 기본 PDF 패키지는 설치하지 않았다. 마지막 명령은 [고정한 다섯 배포물의 지문](distributions.json)을 검사한다. HWP 문단 시험에는 six를 설치한 Python을 사용한다. Docling의 pip 시험은 검토한 휠만 있는 임시 폴더에서 오프라인 의존성 해결 상태를 확인한다.

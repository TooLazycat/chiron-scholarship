# 외부 구성 요소 및 권리

## v0.4.0.dev0 지원 서류와 양식 입력

문서 생성 기능에는 python-docx와 ReportLab, pypdf를 사용한다. 양식 입력을 선택하면 Playwright와 greenlet이 필요하다. 두 기능을 함께 설치한 macOS arm64용 Python wheel 9개의 버전, 배포 파일 해시와 라이선스를 기록했다. lxml과 Pillow, Playwright 등은 wheel 안에도 별도 고지문이 있어 원본 파일의 위치와 해시를 함께 남겼다. Chromium 실행 파일과 사용자 장비의 한글 글꼴은 따로 설치한다. 글꼴을 PDF에 넣을 때는 해당 글꼴이 허용하는 범위를 따라야 한다. [선택 기능의 배포 파일과 라이선스](verification/copilot-040/dependencies/optional.cdx.json), [wheel 내부 고지 파일](verification/copilot-040/dependencies/wheel-notices.json), [브라우저와 권고 조회 범위](verification/copilot-040/dependencies/README.md)

## v0.3.3 연구 환경

이번 개발로 추가 배포하는 제삼자 라이브러리 또는 모델 가중치는 없다. 실험에 사용한 패키지와 모델의 기존 라이선스, 검토한 버전 및 지문은 실험 기록에 연결했다. [실험별 출처](verification/033/README.md)

## 0.3.2 선택 모델과 문서 파서 실험

원본 BAAI BGE-M3와 Xenova ONNX 변환본의 모델 카드는 각각 MIT를 표시한다. 한국어 OCR은 Apache-2.0인 Tesseract.js 및 tessdata_fast를 썼다. 배포 키트에는 두 모델의 가중치가 들어가지 않는다. 학습 데이터 원문은 확보하거나 재배포하지 않았다. [원본 모델](https://huggingface.co/BAAI/bge-m3), [변환본](https://huggingface.co/Xenova/bge-m3), [OCR 엔진](https://github.com/naptha/tesseract.js), [한국어 모델 저장소](https://github.com/tesseract-ocr/tessdata_fast)

pdfplumber(MIT)는 한국어 PDF의 표 구조를, pyhwp(AGPL-3.0-or-later)는 업스트림 HWP 표본의 레코드를 각각 격리 환경에서 읽었다. 두 파서와 HWP 원본 파일은 제품에 포함하지 않는다. [pdfplumber](https://github.com/jsvine/pdfplumber), [pyhwp](https://github.com/mete0r/pyhwp), [HWP 검증 기록](verification/032-next/documents/hwp5.json)


## 0.3.2rc1에서 검토한 후보

연구에 사용한 외부 wheel, 사전, 브라우저, 모델 가중치 및 제3자 Agent Skill은 개발판에 동봉하지 않는다. 코드 라이선스와 모델 또는 사전의 이용 조건은 각각 후보별로 기록했다. 실험에 쓴 CHIRON 합성 PDF 두 개는 패키지에 포함한다. [후보별 라이선스와 공식 근거](verification/prebuilder-oss/catalog/candidates.json), [im-poet 검토 및 개인 자료 처리 범위](verification/prebuilder-oss/personal/README.md), [제품에 포함한 파일](scripts/public_distribution.py)

## v0.3.1 공개 알파

macOS arm64용 공개 ZIP의 외부 wheel 30개에서 라이선스 파일을 확인하고 원본 배포판 해시를 대조했습니다. 공개 설치본의 공고 데이터는 합성 표본 1건입니다. 기존 공고 218건을 담은 검증 키트는 팀 내부에서 사용합니다. [패키지 검사 범위](verification/v031/archive-audit.json), [배포 목록](verification/v031/distribution.json)

## 이전 후보의 배포 범위

v0.3.0rc2의 설치 스킬과 플러그인 안내는 프로젝트가 관리합니다. 런타임 의존성과 wheel의 라이선스 확인 범위는 아래 버전별 기록에 있습니다. 프로젝트 전체의 배포 라이선스와 각 공고 원문의 재배포 권리는 별도로 확인해야 합니다.

v0.2.2rc2는 아래에서 검토한 구성 요소를 사용했습니다. 공고 회귀 자료에는 확인에 필요한 공개 구조와 짧은 근거를 담았습니다. 팀 내부 검증에 필요한 소스와 평가 자료의 범위는 [rc2 결과](verification/rc2/README.md)에 있습니다. 문서 작성에 참고한 스킬 파일은 배포물에 포함하지 않습니다. [문서 작성 기준](docs/DOCUMENTATION.md)

## v0.2.2rc1

PyJWT는 MIT, cryptography는 Apache-2.0 또는 BSD-3-Clause, certifi는 MPL-2.0입니다. 세 설치 키트의 원본 wheel 해시와 라이선스는 [CycloneDX 목록](configs/release-sbom.cdx.json)에 있습니다. 모집 자료는 제목, URL, 구조화된 사실과 짧은 근거를 보관합니다. [공고 수집과 권리 범위](docs/LIVE-COLLECTION.md)

## v0.2.1rc1의 배포 범위

공통 CHIRON wheel에 포함한 표본은 출처 URL, 제목, 날짜, 필드별 짧은 근거와 관측 상태입니다. 등록 이용자 정보와 개인 DB, 원문 전체 및 원문 첨부파일을 포함하지 않습니다. 공고 제목 자체에는 기관이 공시한 명칭이나 사람 이름이 있을 수 있습니다. 기존 자료 출처에 대한 공중 재배포 및 대회 제출 권한은 전부 확인된 상태가 아닙니다. 이 개발 후보의 기술적 검증과 외부 공개 승인은 개별적으로 관리합니다.

pypdf 7.2.0은 BSD-3-Clause, MCP Python SDK 1.30.0은 MIT 조건입니다. 실행에 필요한 외부 wheel은 각 배포자의 원래 라이선스와 고지에 따라 사용합니다. 플랫폼용 플러그인에는 자체 런처와 매니페스트만 포함합니다. PDF 시험용 두 문서는 합성 자료입니다. [pypdf 배포 기록](https://pypi.org/project/pypdf/7.2.0/), [MCP SDK 라이선스](https://github.com/modelcontextprotocol/python-sdk/blob/main/LICENSE)

macOS ARM64용 오프라인 설치 자료는 공개 PyPI에 올라온 원본 wheel을 그대로 담았습니다. 세 ABI에 공통으로 적용되는 배포 조건은 아래와 같습니다. 각 wheel 내부에 저작권 고지와 라이선스 파일이 있으며, ABI별 목록에 버전, 다운로드 URL, SHA-256과 BLAKE2b-256을 기록했습니다. [Python 3.12 목록](configs/wheelhouses/macos-arm64-cp312.json), [Python 3.14 목록](configs/wheelhouses/macos-arm64-cp314.json), [Python 3.15 목록](configs/wheelhouses/macos-arm64-cp315.json)

| wheel 메타데이터와 고지에 적힌 라이선스 | 구성 요소 |
| --- | --- |
| MIT | annotated-types, anyio, attrs, h11, httpx-sse, jsonschema, jsonschema-specifications, mcp, pydantic, pydantic-core, pydantic-settings, PyJWT, referencing, rpds-py, typing-inspection |
| MIT-0 | cffi |
| BSD-3-Clause | click, httpcore, httpx, idna, pycparser, python-dotenv, sse-starlette, starlette, uvicorn, pypdf |
| Apache-2.0 OR BSD-3-Clause | cryptography |
| Apache-2.0 | python-multipart |
| MPL-2.0 | certifi |
| PSF-2.0 | typing-extensions |

## v0.2.0rc1 출처 기록

| 구성 요소 | 적용 범위 | 권리와 배포 기준 |
| --- | --- | --- |
| Python 표준 라이브러리 | 로컬 Python 런타임 사용 | Python Software Foundation License 계열. Python 런타임은 별도 설치합니다. |
| SQLite | Python 내장 `sqlite3`로 호출 | SQLite core는 public domain. 실행 환경에서 제공합니다. |
| MCP Python SDK 1.30.0 | 선택 gateway와 stdio 클라이언트 | 설치 배포물의 메타데이터와 라이선스로 MIT 확인. 원본과 전이 의존성을 이 압축 파일에 번들하지 않습니다. |
| Inha Public Notice / Opportunity Radar | 각 로컬 체크아웃의 기존 도구 호출과 공개 메타데이터 표본 재생 | 조사한 체크아웃에서 배포 라이선스 파일을 확인하지 못했습니다. RC에는 각 도구에서 관측한 공개 제목, 출처 URL, 날짜 근거와 조회 상태를 담았습니다. 기존 프로그램과 원본 응답 전체는 제외했습니다. 외부 배포나 출품용 연동 권리와 출품 이력은 별도 확인합니다. |
| 공식 웹사이트 및 원문 | 공개 링크, 최소 필드, 표본 검증 | 공개 접근과 재배포 권리는 별도입니다. RC 평가에는 재현에 필요한 짧은 근거 문구와 공개된 제목, 날짜, URL을 포함합니다. 전체 페이지, 전체 첨부, 브라우저 화면, 개인 DB는 제외했습니다. 대회 제출용 증빙은 해당 권리와 이용 조건을 확인한 뒤 사용합니다. |

[Python 라이선스](https://docs.python.org/3/license.html), [SQLite 권리](https://www.sqlite.org/copyright.html), [MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk)

공개 대학 후보는 한국대학사회봉사협의회 명단의 학교명과 홈페이지 등 사실 필드에서 구성했습니다. 기존 MCP의 공개 출처 정의는 등록값과 원본 커밋을 기록한 `configs/legacy_sources.json`에 담았습니다. 각 공공기관의 데이터, 제목과 근거 문구를 외부에 다시 공개하거나 공모전에 제출할 때는 해당 자료의 이용 조건을 별도로 확인합니다. 코어 wheel에는 CHIRON 코드, SQL과 설정만 들어갑니다. setuptools의 MIT 라이선스는 빌드 도구에 해당합니다. macOS PDFKit은 운영체제에서 제공하며 외부 기술 후보의 프로그램은 번들에 들어가지 않습니다. [대학 자료의 출처](benchmarks/fieldwork/README.md), [평가 자료별 공식 URL](benchmarks/evaluation/README.md), [setuptools 공식 배포 정보](https://pypi.org/project/setuptools/84.2.1/)

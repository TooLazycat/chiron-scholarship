# 환경과 의존성

0.4.0 공개판의 공고 읽기와 윤문 선택은 기본 Core에서 수행한다. 외부 윤문 지침은 개인 클라이언트에 설치하고 문서 출력용 추가 의존성은 별도로 설치한다. [공개판의 지원 환경](docs/RELEASE-0.4.0.md)

v0.4.0rc1의 기본 Core에는 새 외부 모델이나 브라우저가 필요하지 않다. 개인 stdio 연결에는 MCP 선택 기능이, PDF와 DOCX 생성에는 문서 선택 기능과 한글 글꼴이 필요하다. 후보의 지면을 검증할 때는 LibreOffice와 Poppler로 DOCX를 인쇄하고 PDF를 읽었다. [지면 시험 환경](verification/copilot-040/layout/README.md), [로컬 윤문 스킬](docs/ADAPTIVE-WRITING.md)

## v0.4.0 지원 업무에 사용하는 기술

2026년 12월 4일에 각 프로젝트의 공식 코드, 배포 메타데이터, 사용 설명서를 대조했다. 실제 설치 버전은 [패키지 설정](pyproject.toml)을 따른다. 패키지의 라이선스와 제품에 포함할 글꼴, 모델, 브라우저의 재배포 조건은 각각 확인해야 한다.

| 작업과 후보 | 장점과 비용 | 개발판의 선택 |
| --- | --- | --- |
| 파일 읽기와 pypdf (BSD-3-Clause) | 기존 M04의 크기 제한 및 원문 위치를 재사용할 수 있다. 텍스트 없는 스캔에는 별도 OCR이 필요하다. | 기존 PDF 선택 의존성을 재사용하며 출력한 PDF를 다시 열 때도 사용한다. [프로젝트와 라이선스](https://github.com/py-pdf/pypdf) |
| DOCX와 python-docx (MIT) | 구조화된 문단과 스타일을 쓰고 같은 파일을 다시 열 수 있다. XML 처리 의존성이 추가된다. | 문서 생성 선택 기능에 둔다. 사용자 템플릿은 지원하는 스타일만 읽고 원본은 보존한다. [프로젝트](https://github.com/python-openxml/python-docx) |
| PDF와 ReportLab (BSD) | 로컬에서 서류를 조판할 수 있다. 글리프가 없는 폰트로는 한글 서류를 완성할 수 없다. | 문서 생성 선택 기능에 둔다. 필요한 글자가 있는 임베딩 가능 글꼴을 확인한다. [배포 정보](https://pypi.org/project/reportlab/), [릴리스와 문서](https://docs.reportlab.com/) |
| 브라우저와 Playwright (Apache-2.0) | 실제 입력값과 선택값, 첨부를 다시 읽을 수 있다. 브라우저 실행 파일과 호환 버전이 별도로 필요하다. | 브라우저 선택 기능으로 분리한다. 외부에 쓰지 않는 합성 입력 시험을 실시한다. [라이선스](https://github.com/microsoft/playwright-python), [입력 API](https://playwright.dev/python/docs/input), [브라우저 설치](https://playwright.dev/python/docs/browsers) |
| 한국어 검색과 Kiwi | Python 바인딩과 모델의 현재 배포 메타데이터는 Apache-2.0이다. 버전에 맞는 모델, 메모리, 첫 로드 비용이 따른다. | 필수 의존성에 추가하지 않았다. 문항별 정답과 무관 문항 거절률을 경량 기준과 비교한다. [바인딩](https://pypi.org/project/kiwipiepy/), [모델](https://pypi.org/project/kiwipiepy-model/) |
| BM25와 rank_bm25 (Apache-2.0), BGE-M3 (MIT) | BM25는 단어 분리 방식에 영향을 받는다. 임베딩은 다른 표현을 찾을 수 있지만 모델 가중치, 메모리와 무관 질의 거절을 검증해야 한다. | 기본 설치는 외부 가중치를 내려받지 않는다. 과거 공고 제목 순위와 새 경험 선택 성능을 따로 평가한다. [BM25 구현](https://github.com/dorianbrown/rank_bm25), [BGE-M3 모델](https://huggingface.co/BAAI/bge-m3), [기존 비교 원자료](verification/033/retrieval/followup/README.md) |
| 다국어 MiniLM과 ONNX Runtime | 고정된 가중치와 토크나이저로 사용자의 문장을 로컬에서 벡터로 바꿀 수 있다. 변환 모델과 원본의 개정 번호, 실행 라이브러리, 자연어 보류 기준을 함께 확인해야 한다. | 격리한 연구용 경로에서 실제 경량 및 형태소 기준과 비교했다. 보류 실패를 기록하고 기본 검색에는 편입하지 않았다. [모델 카드](https://huggingface.co/sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2), [실험 원자료](benchmarks/career_matching/macos-arm64.json) |
| 경험 배정과 OR-Tools (Apache-2.0) | 문항 수가 늘고 필수 조건이 복잡해지면 외부 제약 풀이기를 비교할 수 있다. 운영체제별 바이너리가 추가된다. | 기본 제품에는 작은 후보 집합을 다루는 기존 배정 로직을 둔다. 지원금 조합 시험 결과는 채용 경험 배정의 성능 증거로 간주하지 않는다. [공식 프로젝트](https://github.com/google/or-tools), [기존 경험 배정 시험](verification/033/career/README.md) |

의존성 교체는 해당 기능 단위에서 시험한다. 렌더러를 바꾸면 동일한 근거와 한글 문장을 다시 열어 대조한다. 검색기를 바꾸면 잘못 고른 경험뿐 아니라 답을 보류해야 할 문항도 채점한다. 브라우저 버전을 바꾸면 첨부 검사, 네트워크 차단, 최종 제출 전 정지를 다시 확인한다. 공개용 wheel의 추가 파일, 권고와 해시는 고정한 버전별로 기록한다.

macOS arm64와 CPython 3.14에서 문서와 브라우저 선택 기능에 쓰인 Python 배포본 9개의 wheel 해시를 대조했다. 브라우저 실행 파일과 내장 Node의 지문은 Python 패키지 목록과 구분해 보관한다. [선택 기능 SBOM과 재현 절차](verification/copilot-040/dependencies/README.md)

## v0.3.3 설치와 실험 의존성

경량 제품의 기본 의존성 추가는 0개다. 빌더 점검은 기존 MCP 설치 프로필에 잠긴 jsonschema를 사용한다. 임베딩과 한국어 OCR은 연구 환경에서 실행했다. [버전별 권고 대조](verification/033/technology/pypa-review.json), [실험 기록](verification/033/README.md)

## 0.3.2 개발 환경

Python 기본 패키지의 외부 의존성은 0개다. BGE-M3 INT8 제목 비교는 별도 Python에서 ONNX Runtime을 사용했고, Tesseract.js는 별도 Node 프로세스에서 한국어 `traineddata`를 읽었다. 모델 파일과 이들 런타임은 제품 wheel과 기본 설치에 포함하지 않는다. [임베딩 실험](verification/032-next/models/bge-result.json), [OCR 실험](verification/032-next/models/ocr-result.json)


별도 문서 실험에는 pdfplumber 0.11.9, pyhwp 0.1b15 및 olefile 0.47을 사용했다. 제품에서는 기존 PDF 어댑터와 HWPX 파서를 사용하며 바이너리 HWP는 미지원으로 돌려준다. [표 판독](verification/032-next/documents/pdfplumber.json), [HWP 레코드 시험](verification/032-next/documents/hwp5.json)

## 0.3.2rc1 개발판

새로 시험한 수집 파서, 형태소 분석기, 임베딩 모델은 제품 설치 목록에 추가하지 않았다. 빌더는 기존 MCP 설치 환경의 Pydantic을 이용하고, 규칙 검토 및 근거 검색은 기존 Python과 SQLite 경로에서 실행한다. 연구용 wheel은 별도 환경에서 공급자가 공개한 파일 지문과 대조했다. 잠금 파일은 배포하는 패키지만 고정한다. [후보 버전과 의존성](verification/prebuilder-oss/catalog/candidates.json), [실제 비교](verification/prebuilder-oss/README.md), [제품 SBOM](configs/release-sbom.cdx.json)

복구한 설치본을 두 개의 빈 M1 환경에 설치해 비교했다. 제3자 배포판 30개의 이름과 버전이 모두 같았고 두 환경 모두 `pip check`를 통과했다. SQLite의 FTS5는 인터프리터에 포함된 기능이다. [설치본 실측](verification/repository-recovery-032/installed-comparison.json)

## v0.3.1 공개 알파

새 런타임 의존성은 없다. 2026년 12월 2일 Mac용 잠금 목록의 Python 배포판 30개를 PyPA 권고 DB 커밋 `4ce8decc63bec36f165a8e1ff3293f2db708c4e9`와 대조했다. 해당 패키지의 공지 134개 중 133개는 고정 버전이 명시된 영향 범위 밖이었고 한 건은 철회 상태였다. 이 수치는 해당 DB와 배포판 범위의 결과다. [패키지별 검사](verification/v031/dependency-audit.json), [SBOM](configs/release-sbom.cdx.json)

설치 에이전트는 기존 Git 또는 GitHub CLI로 승인된 소스를 확보합니다. 저장소의 릴리스 다운로드 도구를 사용할 때에는 `gh`가 필요합니다. 팀에서 보낸 ZIP은 별도로 받은 해시와 대조해 오프라인으로 설치할 수 있습니다. Python 직접 연결과 Node 기반 플러그인의 전제는 [설치 안내](docs/INSTALLATION.md)에 있습니다.

v0.3.0의 로컬 상태와 휴대용 파일에는 Python 표준 라이브러리의 SQLite, JSON과 파일 기능을 사용합니다. 기존 MCP SDK와 텍스트 PDF 파서를 재사용합니다. 장학금 정답지는 MCP 시험에 포함된 `jsonschema`로 검사합니다. 구형 HWP는 운영체제별 성능과 라이선스를 검토할 후속 파서 후보입니다. [데이터 구조 ADR](docs/decisions/0005-shared-local-memory.md), [첨부 자료 처리](docs/modules/collection-portability.md)

## v0.2.2rc2

rc2의 수집 변경과 문서 작성 규칙은 새 런타임 의존성을 추가하지 않습니다. 새로 설치한 M1 검증 키트는 CPython 3.14와 MCP SDK 1.30.0을 사용했습니다. 두 Windows 장비와 Ubuntu VM의 의존성은 각각 해당 운영체제와 Python ABI에서 wheelhouse를 준비한 뒤 확인합니다. [설치와 wheelhouse](docs/INSTALLATION.md), [검증 패키지의 해시](verification/rc2/kit-reproduction.json)

## v0.2.2rc1

MCP SDK 1.30.0, pypdf 7.2.0을 유지합니다. MCP 프로필은 요청 인증에 쓰는 PyJWT 2.15.1과 cryptography 50.0.2도 명시합니다. `certifi`는 이전 키트의 2026.7.22에서 2026.11.20으로 교체했습니다. 공식 wheel의 SHA-256은 `7422df25243767b9877031a2248cb14d09ddac9beee846f4cef3d5c9191d488f`입니다. [보안 권고](https://osv.dev/vulnerability/PYSEC-2026-4320), [PyPI 배포와 출처](https://pypi.org/project/certifi/2026.11.20/#files)

세 Mac용 키트의 30개 배포판, 고유 wheel 36개의 SHA와 라이선스를 확인했습니다. PyPA 보안 DB 커밋 `483e840b197034936ec87c81da21e3e4d88b0c45`의 공지 134개 중 새 버전이 영향 범위인 항목은 0개이며 1개는 철회된 공지였습니다. 이 결과는 해당 데이터베이스의 PyPI 정보와 검토 시점에 한정됩니다. [대조 기록](benchmarks/operational/dependency_advisories_022.json), [SBOM](configs/release-sbom.cdx.json), [오프라인 검사 스크립트](scripts/review_advisories.py)

SBOM의 30개 구성요소를 CycloneDX의 공식 1.6 태그와 연결된 SPDX, JSF 스키마로 오프라인 검증했습니다. JSON Schema 오류는 0건입니다. [검증한 스키마의 Git 지문](benchmarks/operational/sbom_validation_022.json)

## v0.2.1rc1 배포 프로필

코어는 표준 라이브러리와 SQLite만 사용합니다. MCP 프로필은 SDK 1.30.0, 텍스트 PDF용 pypdf 7.2.0을 추가합니다. 개발 프로필은 같은 기능에 Ruff를 추가합니다. `configs/distribution-constraints.txt`는 팀의 플랫폼별 wheelhouse 생성을 위한 버전 기준입니다. 기존 `requirements-mcp-macos.txt`는 v0.2.0rc1 비교 환경의 기록입니다. 설치된 Python ABI와 플랫폼에 맞는 원본 wheel들을 준비하여 `--require-hashes`로 오프라인 선택을 확인합니다. 플러그인 런처는 Node 표준 모듈을 사용하며, 공식 CLI 설정으로 Python을 직접 등록하는 경로는 런처용 Node가 필요하지 않습니다.

[고정 버전과 의존성](configs/distribution-constraints.txt), [오프라인 준비 도구](scripts/prepare_wheelhouse.py), [PyPA wheel 규격](https://packaging.python.org/en/latest/specifications/binary-distribution-format/), [pip 해시 검증](https://pip.pypa.io/en/stable/topics/secure-installs/)

| 대상 | 검증 및 선택 |
| --- | --- |
| 코어 | macOS arm64, CPython 3.12.16, SQLite 3.54.1. 코어 실행에 Python 외부 패키지와 모델 API가 필요 없습니다. |
| MCP | macOS arm64의 빈 3.12.16, 3.14.7 및 3.15.2 환경에 SDK 1.30.0과 모든 전이 의존성을 설치해 연결했습니다. pydantic 2.14.4와 pydantic-core 2.50.5의 공식 wheel을 사용합니다. 이전 프로젝트의 SDK들은 각 가상환경에 유지됩니다. |
| 빌드 | v0.1은 `80.10.2`였습니다. RC의 wheel과 내장 설정 파일을 검증한 `setuptools==84.2.1`로 빌드 전용 버전을 고정했습니다. 설치된 코어는 setuptools에 의존하지 않습니다. |
| 린트 | 기존 환경의 `ruff==0.16.10`을 실행했습니다. |
| 공식 CSV | 전국대학및전문대학정보표준데이터가 공개하는 필드에 맞춰 CSV 입력기를 작성했습니다. 합성 CSV로 테스트했으며 대규모 원본을 데이터베이스에 반영하기 전 이용 조건과 중복 기준을 확인합니다. |

배포 ZIP에 들어간 세 오프라인 키트의 공식 PyPI URL과 해시는 [3.12](configs/wheelhouses/macos-arm64-cp312.json), [3.14](configs/wheelhouses/macos-arm64-cp314.json), [3.15](configs/wheelhouses/macos-arm64-cp315.json)에 있습니다. 팀원용 설치 절차는 [온보딩](ONBOARDING.md)에 있습니다.

v0.1.0은 유료 모델 또는 크롤링 API 호출을 사용하지 않습니다. 기존 서비스의 네트워크 및 호스팅 비용은 CHIRON 비용의 실측값으로 포함하지 않았습니다. Cloud Run 비용은 지역, 할당 및 과금 방식에 따라 달라지므로 실제 배포 비용을 별도로 추정해야 합니다. 유료 크롤링 도구와 외부 모델은 필요성이 측정되고 별도 승인이 있을 때만 검토합니다.

- [Python SQLite 문서](https://docs.python.org/3.12/library/sqlite3.html)
- [MCP Python SDK 설치](https://py.sdk.modelcontextprotocol.io/get-started/installation/)
- [Setuptools 배포 정보](https://pypi.org/project/setuptools/84.2.1/)
- [공공데이터 포털](https://www.data.go.kr/data/15107736/standard.do)
- [Cloud Run 요금](https://cloud.google.com/run/pricing)
- [Firecrawl 요금](https://www.firecrawl.dev/pricing)

v0.2.0rc1의 OOXML, HWPX 및 일반 텍스트 파서는 표준 라이브러리로 실행합니다. 텍스트 PDF는 macOS에 들어 있는 PDFKit을 사용합니다. 플랫폼 기능이 없거나 OCR이 필요한 경우 상태를 반환합니다. 선택적 조사 후보는 [기술 검토 기록](docs/skills-v02.md)에 있습니다. [161개교 후보의 실제 출처와 제외 기준](benchmarks/fieldwork/README.md)

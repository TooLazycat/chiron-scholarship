# 외부 구성 요소 및 권리

| 구성 요소 | 적용 범위 | 권리와 배포 기준 |
| --- | --- | --- |
| Python 표준 라이브러리 | 로컬 Python 런타임 사용 | Python Software Foundation License 계열. Python 런타임은 별도 설치합니다. |
| SQLite | Python 내장 `sqlite3`로 호출 | SQLite core는 public domain. 실행 환경에서 제공합니다. |
| MCP Python SDK 1.30.0 | 선택 gateway와 stdio 클라이언트 | 설치 배포물의 메타데이터와 라이선스로 MIT 확인. 원본과 전이 의존성을 이 압축 파일에 번들하지 않습니다. |
| Inha Public Notice / Opportunity Radar | 각 로컬 체크아웃의 기존 도구 호출과 공개 메타데이터 표본 재생 | 조사한 체크아웃에서 배포 라이선스 파일을 확인하지 못했습니다. RC에는 각 도구에서 관측한 공개 제목, 출처 URL, 날짜 근거와 조회 상태를 담았습니다. 기존 프로그램과 원본 응답 전체는 제외했습니다. 외부 배포나 출품용 연동 권리와 출품 이력은 별도 확인합니다. |
| 공식 웹사이트 및 원문 | 공개 링크, 최소 필드, 표본 검증 | 공개 접근과 재배포 권리는 별도입니다. RC 평가에는 재현에 필요한 짧은 근거 문구와 공개된 제목, 날짜, URL을 포함합니다. 전체 페이지, 전체 첨부, 브라우저 화면, 개인 DB는 제외했습니다. 대회 제출용 증빙은 해당 권리와 이용 조건을 확인한 뒤 사용합니다. |

[Python 라이선스](https://docs.python.org/3/license.html), [SQLite 권리](https://www.sqlite.org/copyright.html), [MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk)

공개 대학 후보는 한국대학사회봉사협의회 명단의 학교명과 홈페이지 등 사실 필드에서 구성했습니다. 기존 MCP의 공개 출처 정의는 등록값과 원본 커밋을 기록한 `configs/legacy_sources.json`에 담았습니다. 각 공공기관의 데이터, 제목과 근거 문구를 외부에 다시 공개하거나 공모전에 제출할 때는 해당 자료의 이용 조건을 별도로 확인합니다. 코어 wheel에는 CHIRON 코드, SQL과 설정만 들어갑니다. setuptools의 MIT 라이선스는 빌드 도구에 해당합니다. macOS PDFKit은 운영체제에서 제공하며 외부 기술 후보의 프로그램은 번들에 들어가지 않습니다. [대학 자료의 출처](benchmarks/fieldwork/README.md), [평가 자료별 공식 URL](benchmarks/evaluation/README.md), [setuptools 공식 배포 정보](https://pypi.org/project/setuptools/84.2.1/)

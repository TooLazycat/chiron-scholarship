# 환경과 의존성

| 대상 | 검증 및 선택 |
| --- | --- |
| 코어 | macOS arm64, CPython 3.12.16, SQLite 3.54.1. 코어 실행에 Python 외부 패키지와 모델 API가 필요 없습니다. |
| MCP | 기존 Opportunity Radar 가상환경의 Python 3.14.7과 `mcp==1.30.0`에서 프로토콜 테스트를 실행했습니다. 기존 Inha는 독립 환경에 SDK 2.2.0을 유지합니다. |
| 빌드 | v0.1은 `80.10.2`였습니다. RC의 wheel과 내장 설정 파일을 검증한 `setuptools==84.2.1`로 빌드 전용 버전을 고정했습니다. 설치된 코어는 setuptools에 의존하지 않습니다. |
| 린트 | 기존 환경의 `ruff==0.16.10`을 실행했습니다. |
| 공식 CSV | 전국대학및전문대학정보표준데이터가 공개하는 필드에 맞춰 CSV 입력기를 작성했습니다. 합성 CSV로 테스트했으며 대규모 원본을 데이터베이스에 반영하기 전 이용 조건과 중복 기준을 확인합니다. |

MCP에 쓴 macOS 개발 환경의 선택 의존성은 `requirements-mcp-macos.txt`에 있습니다. 팀원용 설치 절차는 [온보딩](ONBOARDING.md)에 있습니다.

v0.1.0은 유료 모델 또는 크롤링 API 호출을 사용하지 않습니다. 기존 서비스의 네트워크 및 호스팅 비용은 CHIRON 비용의 실측값으로 포함하지 않았습니다. Cloud Run 비용은 지역, 할당 및 과금 방식에 따라 달라지므로 실제 배포 비용을 별도로 추정해야 합니다. 유료 크롤링 도구와 외부 모델은 필요성이 측정되고 별도 승인이 있을 때만 검토합니다.

- [Python SQLite 문서](https://docs.python.org/3.12/library/sqlite3.html)
- [MCP Python SDK 설치](https://py.sdk.modelcontextprotocol.io/get-started/installation/)
- [Setuptools 배포 정보](https://pypi.org/project/setuptools/84.2.1/)
- [공공데이터 포털](https://www.data.go.kr/data/15107736/standard.do)
- [Cloud Run 요금](https://cloud.google.com/run/pricing)
- [Firecrawl 요금](https://www.firecrawl.dev/pricing)

RC의 OOXML, HWPX 및 일반 텍스트 파서는 표준 라이브러리로 실행합니다. 텍스트 PDF는 macOS에 들어 있는 PDFKit을 사용합니다. 플랫폼 기능이 없거나 OCR이 필요한 경우 상태를 반환합니다. 선택적 조사 후보는 [기술 검토 기록](docs/skills-v02.md)에 있습니다. [161개교 후보의 실제 출처와 제외 기준](benchmarks/fieldwork/README.md)

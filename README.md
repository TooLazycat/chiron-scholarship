# PROJECT CHIRON

**Autonomous Career Intelligence System — v0.2.0rc1, Intelligent Collection Engine**

처음 보는 대학의 공식 홈페이지에서 게시판을 찾고, 두 번째 페이지에서 수집 규칙을 대조한 뒤, 상세 원문에서 마감 근거를 저장합니다. 게시판 구조가 바뀌거나 접근이 제한되면 읽은 범위와 실패 원인을 남깁니다. 독립 학교 표본에서 마감 제공률과 엔진의 직접 HTTPS 검증이 정식 릴리스 기준에 남아 있습니다. [후보 버전 검증 보고서](docs/RELEASE-0.2.0rc1.md)

```sh
python run_chiron.py demo-collection
python -m unittest discover -s tests -t .
```

공개 공고 218건을 인터넷 연결 없이 검색할 수 있습니다. 기존 인하대, 교외 정보원과 서울대에서 확보한 106건에 이번 대학 공식 페이지에서 제목과 게시일을 대조한 112건을 더한 표본입니다. 각 공고에 원문 URL과 필드별 확인 상태를 표시합니다.

```sh
python benchmarks/fieldwork/replay.py --include-legacy --data-dir data/public-sample
python run_chiron.py --data-dir data/public-sample search --keyword 장학 --limit 5
```

ZIP에서 코어를 오프라인으로 설치하려면 압축을 푼 뒤 `python scripts/install.py --venv .chiron-venv`를 실행합니다. 새 가상환경의 `chiron-core` 명령을 사용할 수 있습니다. 새 데이터 폴더에서 `inventory-import`로 기존 출처 정의를, `university-import`로 대학 후보를 등록합니다. 실제 운영 상태는 해당 출처에 수집 작업을 실행한 후 표시됩니다. [새 대학 추가와 수집](docs/modules/collection-engine.md), [워커 실행](docs/collection-jobs.md), [평가 재현](benchmarks/evaluation/README.md)

CHIRON은 교내외 공개 공고를 공통 DB에 저장하고, 개인별 커리어 기록을 바탕으로 지원 자격과 추천 이유를 보여줍니다. 선택한 공고의 지원서 초안에는 사용자가 확인한 경험을 연결합니다. 공고 조회 범위, 원문 근거, 조회 실패도 결과에 표시합니다.

## 1. 첫 실행

Python 3.12 이상과 JSON 함수를 지원하는 SQLite가 필요합니다. 압축을 푼 `project-chiron` 폴더에서 실행하세요. macOS에서 `python` 대신 `python3.12`를, Windows에서 `py -3.12`를 사용할 수 있습니다.

```sh
python run_chiron.py demo
python -m unittest discover -s tests -t .
```

`demo`는 임시 DB에서 합성 프로필 두 개를 등록하고, 같은 공고를 검색한 뒤, 서로 다른 추천과 근거가 포함된 초안, 마감 제안을 출력합니다. 실행이 끝나면 임시 DB를 정리합니다. 배포용 ZIP에는 설치 wheel, 공개 후보 명단, 검증 기록과 재현용 평가 자료가 들어 있습니다. 공고 DB는 지정한 데이터 폴더에서 생성합니다.

## 2. 공개 공고 가져오기

기존 소스 체크아웃과 해당 프로젝트에서 검증한 Python 실행 파일을 사용합니다. 아래 경로는 예시입니다. 각 경로를 실제 경로로 바꾸세요.

```sh
python -m pip install -e ".[mcp]"
python run_chiron.py sync-legacy inha --checkout /path/to/inha-reader --python /path/to/inha-venv/bin/python --source inha-academic --limit 30 --details 1
python run_chiron.py sync-legacy radar --checkout /path/to/opportunity-radar --python /path/to/radar-venv/bin/python --source job-alio --source nia --limit 30
python run_chiron.py search --category competition
python run_chiron.py coverage
```

`--registry-only`는 기존 서버의 등록 목록만 읽습니다. `import-legacy`는 같은 도구 응답을 JSON으로 재생합니다. 사전 범위, 실패 원인, 재현 모드는 [온보딩](ONBOARDING.md)과 [측정 결과](BENCHMARK.md)에 있습니다.

## 3. 개인 기록과 연결

`account-new`로 로컬 계정을 만들고 반환된 토큰을 보호된 파일로 보관합니다. `CHIRON_TOKEN_FILE`에 파일 경로를 지정하면 프로필 작성, 추천, 초안 검토, 지원 상태 관리에 사용할 수 있습니다.

| 경로 | 실행 |
| --- | --- |
| CLI | `python run_chiron.py --help` |
| 로컬 REST | `python run_chiron.py rest --port 8787` |
| 로컬 MCP | `chiron-mcp` 또는 `python run_chiron.py mcp` |
| MCP 개인 기능 | 전용 로컬 세션에서 `chiron-mcp --personal` |

[계정 설정과 실행 절차](ONBOARDING.md), [API와 모듈 계약](docs/modules/interfaces.md), [아키텍처](ARCHITECTURE.md), [로드맵](ROADMAP.md), [알려진 제약](KNOWN_ISSUES.md)

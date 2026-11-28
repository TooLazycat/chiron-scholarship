# PROJECT CHIRON

**Autonomous Career Intelligence System, v0.1.0**

CHIRON은 교내외 공개 공고를 공통 DB에 저장하고, 개인별 커리어 기록을 바탕으로 지원 자격과 추천 이유를 보여줍니다. 선택한 공고의 지원서 초안에는 사용자가 확인한 경험을 연결합니다. 공고 조회 범위, 원문 근거, 조회 실패도 결과에 표시합니다.

## 1. 첫 실행

Python 3.12 이상과 JSON 함수를 지원하는 SQLite가 필요합니다. 압축을 푼 `project-chiron` 폴더에서 실행하세요. macOS에서 `python` 대신 `python3.12`를, Windows에서 `py -3.12`를 사용할 수 있습니다.

```sh
python run_chiron.py demo
python -m unittest discover -s tests -t .
```

`demo`는 임시 DB에서 합성 프로필 두 개를 등록하고, 같은 공고를 검색한 뒤, 서로 다른 추천과 근거가 포함된 초안, 마감 제안을 출력합니다. 실행이 끝나면 임시 DB를 정리합니다. 개발 작업 폴더에는 공개 표본 DB가 초기화돼 있습니다. 배포용 소스 압축에는 운영 데이터 파일을 담지 않습니다.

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

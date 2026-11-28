# 온보딩

1. `python --version`에서 3.12 이상인지 확인합니다. `python -c "import sqlite3; print(sqlite3.sqlite_version)"`로 SQLite 버전을 확인합니다.
2. `python run_chiron.py demo`와 `python -m unittest discover -s tests -t .`를 실행합니다. MCP 계약 시험은 SDK가 없으면 건너뜁니다.
3. MCP를 쓸 때는 `python -m venv .venv`로 환경을 분리하고 가상환경의 Python으로 `python -m pip install -e ".[mcp,dev]"`를 실행합니다. macOS에서 측정에 사용한 선택 의존성은 `requirements-mcp-macos.txt`에 있습니다.
4. 공개 공고를 다룰 때는 `sync-legacy --help`, 검증에 사용한 자료를 재생할 때는 `import-legacy --help`를 확인합니다. 동작을 이해하려면 [벤치마크](BENCHMARK.md)의 범위와 실패 코드부터 읽습니다.
5. 테스트 DB는 `--data-dir`로 작업 DB와 분리합니다. 기본 경로는 `data/`입니다. `.env.example`의 변수는 셸에서 명시적으로 설정합니다.

## 개인 기능 빠른 실행

```sh
python run_chiron.py account-new
python run_chiron.py put-profile /path/to/profile.json
python run_chiron.py put-experience /path/to/experience.json
python run_chiron.py recommend
python run_chiron.py prepare OPPORTUNITY_ID /path/to/question.json
python run_chiron.py application OPPORTUNITY_ID
```

첫 줄의 토큰은 파일 권한으로 보호하고 두 번째 줄부터 `CHIRON_TOKEN_FILE`에 그 경로를 설정합니다. 토큰을 명령줄 인수, 커밋 또는 문서에 넣지 않습니다.

```json
{"major":"전력","enrollment":"enrolled","interests":["전력"],"preferred_categories":["internship"]}
```

```json
{"title":"합성 전력 실습","action":"측정 데이터를 정리했습니다.","tags":["전력"],"status":"user_confirmed"}
```

```json
{"question":{"prompt":"전력 실습에서 수행한 역할을 설명해 주세요.","limit":500,"unit":"characters"}}
```

개인 계정은 `profile`, `export`, `delete-experience --confirm`, `delete-account --confirm`로 관리합니다. 초안 승인은 `approve-draft --confirm`에서, 실제로 지원했다는 사용자의 확인은 `mark OPPORTUNITY_ID submitted --confirm`에서 기록합니다.

## 새로운 대학 게시판 추가

1. 이용 조건과 공식 호스트를 확인하고 `configs/site.example.json`을 복사해 출처를 정의합니다. 전국 후보 데이터 CSV는 `universities --help`로 구조를 확인합니다.
2. `board-discover`에 홈페이지와 파일 또는 `--live`를 입력해 게시판 후보를 확인합니다.
3. `board-develop`에 후보 게시판, 별도 페이지, 독립적으로 확인한 전체 URL→제목 JSON을 넣습니다.
4. 검증이 통과한 규칙을 로컬 운영자가 `board-activate SOURCE VERSION --approve`로 적용합니다. `board-collect`로 재사용하고 액티브 버전의 구조가 바뀌면 `board-repair`를 실행합니다.
5. 오작동하면 이전 검증 버전을 다시 지정합니다. 테스트 자료의 `mode=fixture` 규칙은 실제 네트워크 수집에 사용할 수 없습니다.

# PROJECT CHIRON

**Autonomous Career Intelligence System | v0.3.0rc1 | Local-first Career Intelligence**

CHIRON은 대학 공지와 교외 모집 공고를 모아 검색 결과에 원문과 확인 시각을 붙입니다. 개인 모드를 연결하면 같은 컴퓨터에 저장한 커리어 기록으로 공고를 추천받고 확인한 경험을 바탕으로 지원서 초안을 만들 수 있습니다.

v0.3.0에서는 같은 컴퓨터의 여러 AI가 승인된 로컬 커리어 기억을 사용합니다. Scholarship Mode는 학적과 성적 등 확인한 조건으로 장학금, 생활비 지원, 교내 근로를 비교합니다. [개발과 검증 상태](docs/CURRENT_STATE.md), [장학금 시연](docs/SCHOLARSHIP-MVP.md), [기존 rc2 장비 결과](verification/rc2/README.md)

## 내 에이전트에 설치하기

Python 3.12 이상과 사용할 클라이언트를 준비하세요. 비공개 저장소에 접근 권한이 있으면 해당 버전을 체크아웃하세요. ZIP을 받았다면 압축을 푼 `project-chiron` 폴더에서 실행하세요. 기본 연결은 공개 읽기 도구 7개를 제공합니다.

| 환경 | 변경 전 확인 | 설치 및 연결 |
| --- | --- | --- |
| macOS, Linux | `sh install.sh install --client codex --dry-run` | `sh install.sh install --client codex --yes` |
| Windows PowerShell | `py -3 scripts/install.py install --client codex --dry-run` | `py -3 scripts/install.py install --client codex --yes` |

`codex`를 `claude`나 `gemini`로 바꿀 수 있습니다. Windows용 `install.ps1`도 제공합니다. 기본 등록 범위는 현재 프로젝트입니다. 다른 작업 폴더에서 쓸 때는 설치 명령에 `--project-dir "폴더 경로"`를 추가하세요. 전송받은 ZIP의 출처와 SHA-256은 첫 실행 전에 확인하세요.

후보 ZIP을 받은 Apple Silicon Mac에서는 CPython 3.14로 `python3.14 scripts/install.py install --client codex --offline --yes`를 실행하세요. Windows와 Ubuntu에서 오프라인으로 설치하려면 해당 OS, CPU, Python용 wheelhouse가 필요합니다. 기존 rc2 실기 비교에는 해당 장비 키트의 `START-HERE.md`를 사용합니다. [설치 입력과 오프라인 의존성](docs/INSTALLATION.md), [후보 보고서](docs/RELEASE-0.3.0rc1.md)

설치 결과에서 진단을 확인하고 클라이언트를 다시 여세요. **“CHIRON에서 장학 공고 2개를 찾고 첫 공고의 원문과 마지막 확인 시각을 보여줘”**라고 요청하면 검색과 상세 조회를 함께 시험할 수 있습니다. 기본 표본은 2026년 11월에 관측한 공개 공고 218건입니다. 현재 접수 여부는 원문에서 다시 확인하세요.

파일을 읽고 명령을 실행할 수 있는 에이전트에는 **“첨부한 CHIRON ZIP을 이 프로젝트에 설치하고 MCP 연결까지 검증해줘”**라고 요청할 수 있습니다. [한국어 설치](docs/INSTALLATION.md), [English installation](docs/installation/EN.md), [에이전트 설치 절차](docs/AGENT-INSTALL.md)

## 설치 후 확인할 것

- 설치 상태와 실제 MCP 응답은 `python scripts/install.py doctor`로 확인합니다. 코어 명령을 설치한 환경에서는 `chiron-core doctor --json --probe`를 사용할 수 있습니다. [진단과 오류 해결](docs/TROUBLESHOOTING.md)
- 플러그인 방식은 배포 ZIP의 `dist/plugins/`에서 클라이언트에 맞는 패키지를 선택합니다. 로컬 설정 등록과 플러그인 설치 중 한 방식을 선택하세요. [플랫폼별 지원과 계정 조건](docs/PLATFORM-COMPATIBILITY.md), [플러그인 패키지](docs/PLUGIN-DEVELOPMENT.md)
- 개인 모드는 사용자가 승인한 클라이언트별 키로 같은 데이터 폴더에 연결합니다. 프로필과 작업 상태는 JSON과 Markdown으로 내보내거나 확인한 버전으로 반영할 수 있습니다. [개인 저장소](docs/LOCAL-MEMORY.md), [AI 앱 연결](docs/NATIVE-AI-CONNECTION.md), [업데이트와 제거](docs/UPDATE-AND-UNINSTALL.md)
- 전국 대학 100곳 이상의 검증은 진행 중입니다. 대학 후보 161곳, 공식 웹 목록과 상세를 대조한 22곳, 엔진에서 직접 HTTPS 상세 수집을 확인한 학교 수를 각각 집계합니다. [수집 성능](BENCHMARK.md)

게시판 수집기는 공식 HTML, 공개 API 또는 RSS에서 상세 URL을 추출합니다. 마지막 관측 후 재조회에 실패하면 검색 결과의 `freshness`에 실패 상태가 남습니다. 기본 218건과 별도로 134개 모집 공고를 가져오려면 `chiron-import-recruitment --data-dir ./chiron-data`를 실행하세요. 기존 기본 표본도 사용할 때는 같은 경로에서 먼저 `chiron-core --data-dir ./chiron-data init-sample`을 실행합니다. [수집 방법과 근거](docs/LIVE-COLLECTION.md)

로컬 HTTP를 시험하려면 MCP를 설치한 환경에서 공개 DB를 준비한 뒤 `chiron-remote-mcp --data-dir ./chiron-data`를 실행하세요. 기본 주소는 `http://127.0.0.1:8787/mcp`입니다. M1에서는 stdio와 실제 Streamable HTTP 소켓 모두에서 공개 도구 7개를 호출했습니다. [원격 MCP](docs/REMOTE-MCP.md), [운영 상태와 백업](docs/OPERATIONS.md), [9개 클라이언트 조합](docs/TESTING-MATRIX.md)

## 개발자로 시작하기

```sh
python run_chiron.py demo
python run_chiron.py demo-collection
python -m unittest discover -s tests -t .
python -m unittest tests.test_shared_local_memory
```

[온보딩](ONBOARDING.md), [아키텍처](ARCHITECTURE.md), [모듈 계약](docs/modules/interfaces.md), [수집기 개발](docs/modules/collection-engine.md), [협업 규칙](CONTRIBUTING.md), [문서 작성](docs/DOCUMENTATION.md), [제품 로드맵](ROADMAP.md)

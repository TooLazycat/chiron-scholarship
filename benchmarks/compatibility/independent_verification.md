# v0.2.1 호환성 재현

기준은 Git 태그 `v0.2.0rc1`의 커밋 `81c70a1cfc8ae2b2a8ad9fa2d9a92e8ac6934d38`입니다. 기준 실행은 별도 디렉터리에 해당 Git 객체를 내보내며, 후보는 지정한 소스 트리를 사용합니다. 각 실행은 비어 있는 임시 DB에서 시작합니다. 현재 사용자 설정이나 기존 데이터 폴더를 읽지 않습니다. [태그의 독립 실측](baseline_v020rc1.json)

## 공고와 검증 범위

공개 재생 자료의 전체 218개 항목을 100, 100, 18개씩 조회했습니다. 공개 조회 결과의 ID와 대표 URL을 SQLite와 대조했고 원문 공식 URL도 비교했습니다. 공식 URL을 별도로 제공한 행은 188건이며 30건은 미확인 상태의 빈 값입니다. 재생을 반복하고 동결 모드에서 재조회한 후 쓰기 거부와 DB 파일 불변까지 확인합니다. [218행 기준 자료](public_identity_218.json)

| 정렬과 해시 입력 | 기준 SHA-256 |
| --- | --- |
| ID순, 행마다 `ID<TAB>canonical_url<LF>` | `95d591a202f47514676c342a0904b262b93d08509ffd2d9f228a8010e58a22a8` |
| ID순, UTF-8 compact JSON으로 [ID, canonical_url, official_url] 전체 배열과 마지막 줄바꿈 | `509062fa7faf1417cf1d7c84f65cc3ac97891812a210ac0f5c999dc43fa1f2af` |

기준 버전은 대학 후보 161곳, 웹에서 날짜와 제목을 교차 확인한 학교 22곳, 공고 112건, 확정 마감 25건 중 20건 제공, 제공 중 20건 정확을 재현했습니다. 최초 독립 모집단 4개교 중 검증을 통과한 곳은 1곳입니다. 동일 게시판과 날짜 구절을 후보로 다시 측정한 값은 과거 표본 회귀입니다. 학습에 사용되지 않은 새 학교 평가와 운영망 실측은 별도의 근거가 필요합니다.

## macOS 의존성 검증

macOS 27.2.1 arm64에서 CPython 3.12.16, 3.14.7, 3.15.2에 맞는 파일을 각각 30개씩 검증했습니다. 같은 버전의 순수 Python wheel은 세 환경이 공유합니다. ABI별로 cffi, pydantic-core, rpds-py를 구분했고 cryptography는 공통 abi3 파일을 사용했습니다. 각 휠의 바이트를 공식 배포 페이지의 SHA-256, BLAKE2b-256과 대조한 뒤 새 가상환경에 `pip --no-index --no-cache-dir --only-binary=:all: --require-hashes` 조건으로 설치했습니다. 세 환경 모두 `pip check`, 네이티브 모듈 import, MCP stdio와 수집 게이트웨이 테스트 16건을 통과했습니다. 적용 버전은 MCP 1.30.0, pydantic 2.14.4, pydantic-core 2.50.5, pypdf 7.2.0입니다. 각 ABI 잠금 파일 해시와 배포처는 [의존성 검증 자료](dependency_matrix.json)에 있습니다.

기준 태그의 기존 환경은 pydantic 2.13.5로 175개 테스트를 통과했습니다. 같은 버전으로 새 환경을 설치하는 별도 시험에서는 브라우저가 pydantic wheel의 다운로드를 보류했습니다. 확보한 29개만으로 실제 설치를 시도했고 누락된 패키지에서 종료 코드 1을 확인했습니다.

## 동결 소스 회귀 결과

2026-11-28 UTC에 각 Python 버전에 대해 의존성이 없는 core 가상환경과 30개 원본 wheel을 설치한 SDK 가상환경을 각각 사용했습니다. 6회 모두 동일한 248개 테스트를 발견했고, 검사 전과 후의 런타임, 테스트, 설정, 클라이언트 플러그인 SHA-256이 일치했습니다.

| CPython | SQLite | Core 통과 / 스킵 / 실패 | SDK 통과 / 스킵 / 실패 | 독립 게이트 | 실측 JSON |
| --- | --- | --- | --- | --- | --- |
| 3.12.16 | 3.54.1 | 234 / 14 / 0 | 246 / 2 / 0 | 9/9 | [3.12 결과](candidate_macos_312.json) |
| 3.14.7 | 3.50.4 | 234 / 14 / 0 | 246 / 2 / 0 | 9/9 | [3.14 결과](candidate_macos_314.json) |
| 3.15.2 | 3.54.1 | 234 / 14 / 0 | 246 / 2 / 0 | 9/9 | [3.15 결과](candidate_macos_315.json) |

SDK 환경의 스킵 2건은 실제 Linux 파일 속성과 Windows DACL 보존 시험입니다. core 환경의 스킵에는 MCP, PDF 선택 의존성을 사용하는 시험도 포함됩니다. 모든 SDK에서 공개 stdio 도구 7개가 실제 호출에 성공했고, 기준 공고 218건 중 변경된 ID, URL은 0건입니다. 게시판 입력은 공식 페이지에서 관측한 제목과 링크의 순서를 일반 HTML 앵커로 재구성했습니다. 이전 독립 패널로 학교 규칙을 재검사했을 때 4개 사전 등록 학교 중 2곳이 검증을 통과했습니다. 자료가 확보된 학교는 2곳이었고, 두 번째 목록의 실제 게시물 27/27개와 첫 목록에 없었던 게시물 20/20개를 찾았습니다. 확정 마감 25건 중 20건에 값을 제공해 20건 모두 맞았고, 고정 마감이 없는 4건에서 날짜를 잘못 확정한 경우는 0건이었습니다.

## 실행

Python 3.12 이상과 MCP SDK가 설치된 별도 인터프리터 경로를 사용합니다. 출력 JSON에는 운영체제, Python, SQLite, SDK 버전, 실행한 테스트/건너뛴 테스트, stdio 도구 목록과 호출 및 전송 단계가 기록됩니다. Git 체크아웃에서 다음 명령으로 기준을 재현합니다.

```sh
python benchmarks/compatibility/gate.py --tag --sdk-python /path/to/python-with-mcp --tests --probe-network --strict-local --output /tmp/chiron-reference.json
```

소스 ZIP 또는 체크아웃에서 현재 코드의 결과를 독립적으로 확인하는 명령입니다. 환경에 맞는 출력 경로를 사용하세요.

```sh
/path/to/clean-core-python benchmarks/compatibility/gate.py --sdk-python /path/to/python-with-mcp --tests --probe-network --strict-local --output /tmp/chiron-candidate.json
python -m unittest benchmarks.compatibility.test_gate
```

`--strict-local`은 런타임, 설정, 플러그인, 테스트 파일이 측정 도중 변경되거나, 로컬 데이터, 프로토콜, 회귀가 기준에 미달하거나, 필수 측정을 건너뛴 경우 실패합니다. 공고 원문 네트워크와 REST의 실제 포트 검증은 결과에서 각각 확인할 수 있습니다. 운영 환경 전송 전체를 게이트로 삼을 때 다음 명령을 사용합니다.

```sh
python scripts/verify_environment.py --source benchmarks/fieldwork/snu/source.json --sdk-python /path/to/python-with-mcp --strict-chain --output /tmp/chiron-live.json
```

명령은 기존에 검증한 설정만 사용하고 새 임시 DB에서 실제 요청을 수행합니다. 서울대 외의 등록 소스는 해당 소스와 일치하는 검증 보고서를 `--rule`로 지정할 수 있습니다. robots를 확인한 뒤 목록 한 쪽, 상세 한 건, 링크가 있는 첨부 한 건을 최대 8회의 전송 요청, 30초 안에서 읽습니다. 실제로 읽은 상세와 일치하는 SQLite ID가 생긴 경우에만 stdio MCP로 그 ID를 조회합니다. 로컬 TCP REST의 상태, 검색 응답을 확인하며 상세가 있으면 같은 ID도 조회합니다. 첨부가 발견되지 않으면 시도 0건으로 기록하며 전체 체인 완료 여부는 미검증입니다. 실패 기록이나 재생 자료는 상세 성공 분자에 포함되지 않습니다.

이 macOS 작업 셸에서는 서울대 robots 조회에 앞선 DNS 해석과 REST 반복주소 포트 바인딩이 각각 실패했습니다. 네트워크 요청 1회, 상세 조회와 첨부 성공은 0건입니다. 관측된 오류와 단계별 미확인 범위가 파일에 있습니다. Windows/Ubuntu VM 실행기, 표준 앱과 일반적인 로컬 게스트 위치를 존재 확인만 했고 사용자 VM 실행, 설치는 수행하지 않았습니다. [직접 전송 관측](direct_probe.json)

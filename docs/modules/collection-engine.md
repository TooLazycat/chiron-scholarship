# 수집 엔진 개발과 검증

## 공고 한 건을 읽는 경로

rc2는 공식 HTML의 표제와 상세 본문을 대조하고, 공식 숫자 페이지 링크로 다음 목록을 읽습니다. 두 번째 페이지에 새 ID가 없으면 `PAGINATION_LOOP` 또는 `FOLLOWUP_NOVEL_ROWS_UNCONFIRMED`로 범위를 남깁니다. [상세 식별](../DETAIL-HARDENING.md), [페이지 검증](../PAGINATION-HARDENING.md)

`collectors/network.py`의 `PublicHTTPS`가 공식 호스트와 robots 허용 여부를 검사하고 HTTPS 응답을 가져옵니다. `collectors/factory.py`는 목록 HTML에서 상세 URL과 다음 페이지를 찾고, `collectors/extraction.py`는 상세 HTML과 허용한 첨부에서 원문 근거를 만듭니다. `collectors/runtime.py`가 수집 범위, 실패 상태와 필드를 공개 SQLite 저장소에 보냅니다. 공식 JSON 및 RSS/Atom 출처에는 해당 파서가 쓰입니다. 설치 후 에이전트가 호출하는 공개 MCP 검색은 이 DB를 읽습니다.

공식 화면에서 확인한 대학 원문과 CHIRON의 직접 요청은 [수집 측정표](../../BENCHMARK.md)에서 확인하세요. 배포 표본의 재생과 기존 MCP가 반환한 상세는 해당 자료에 수집 방식이 표시됩니다.

공개 디렉터리와 수집 작업은 사용자 토큰을 받지 않습니다. 개인 추천은 공고가 공개 DB에 반영된 뒤 기존 `Chiron.recommendations`를 통해 연결합니다. 아래 명령은 프로젝트 루트에서 실행합니다.

## 군산대 학과 홈페이지와 번호형 목록의 검증 범위

국립군산대 전기공학과의 홈페이지 메뉴를 재구성한 입력에서 학부 공지와 대학원 공지를 각각 발견했다. 학부 메뉴가 연결한 첫 목록과 둘째 목록은 주소 매개변수가 달랐다. 두 페이지가 같은 목록을 가리키는지 확인할 수 없어 `NEXT_PAGE_UNCONFIRMED`로 자동 등록을 중단했다. 대학원 게시판의 둘째 페이지도 학부 목록의 다음 쪽으로 인정하지 않았다. [홈페이지 메뉴 재생](../../verification/033/collection/kunsan/landing-result.json)

별도 시험에서는 번호형 첫 목록을 시작 주소로 지정했다. 실제 링크와 게시물 식별자를 사용하고 표와 제목을 합성한 입력에서 둘째 페이지의 6행을 모두 검증했다. 두 페이지의 12행을 합치면 고정 글 두 건이 중복되어 고유 글은 10개다. 전체 목록의 제목 정확도와 CHIRON의 직접 HTTPS 수집률은 미측정이다. [원문 링크, 입력 구성 및 두 경로의 대조](../../verification/033/collection/kunsan/README.md)

## 복구한 규칙에서 마감 근거가 사라졌을 때

자동 복구한 규칙이 같은 게시물과 상세 URL을 다시 읽으면 이전 관측과 새 관측에서 고정 마감일, 조건부 마감 방식, 전형별 일정의 근거를 확인한다. 기존에 확인된 안내를 더 이상 찾을 수 없으면 활성화 이력을 확인해 종전 규칙을 복원하고 스케줄을 보류한다. 근거 소실은 원문이 실제로 변경됐을 때도 생긴다. 합성 게시판에서 이 경로로 되돌린 네 사례와 명시적인 대체 일정 등을 유지한 다섯 사례를 각각 기록했다. [기준 및 수정 제품의 비교](../../verification/033/collection/repair-deadlines/README.md)

## 구성과 확장

| 파일 | 책임과 공개 인터페이스 | 실패 또는 확장 시 확인할 지점 |
| --- | --- | --- |
| `directory.py`, `collectors/university.py` | `UniversityDirectory.import_catalog`, `lookup`, `discover`, `board`. CSV를 학교 후보로 가져오고 학교명 또는 ID로 공식 시작 주소를 찾습니다. 공식 홈페이지에서 발견한 게시판으로 Source를 구성합니다. | `NOT_FOUND`, 동명 학교의 `AMBIGUOUS_SCHOOL`, 허용 호스트 밖 `BOARD_UNCONFIRMED`. 새 협의체 형식은 CSV 경계에서 변환합니다. |
| `collectors/discovery.py` | `discover_boards`는 공식 메뉴, 사이트맵과 피드를 제한된 페이지 수 안에서 확인하고 후보, 실패, 탐색 한도를 반환합니다. `auto_develop`은 검증에 쓸 다음 페이지를 찾습니다. | 다음 페이지가 없거나 별도 제목 열을 판독할 수 없으면 `HOLDOUT_REQUIRED`입니다. 운영자가 원문에서 확보한 별도 페이지와 정답을 제공할 수 있습니다. |
| `collectors/formats.py`, `collectors/factory.py` | HTML 링크 식별자, 공개 JSON의 이름 붙은 필드, RSS/Atom, schema.org ItemList 형식을 제한된 규칙으로 파싱합니다. 기존 v0.1 `Rule` 입력도 처리합니다. | 지원할 형식에 작은 파서와 실제 공개 예시, 실패 사례를 추가합니다. HTML의 빈 결과는 게시판 신원을 보여 주는 표지와 명시적 빈 목록 근거가 필요합니다. |
| `collectors/runtime.py` | `develop_rule`과 `repair_rule`은 생성 및 별도 검증 이력을 저장합니다. `run_collection(Source, config, Fetcher, …)`은 `Scan`과 단계별 수치, 누락 범위를 반환합니다. | `PARSER_BROKEN`, `HOLDOUT_MISMATCH`, `PAGINATION_LOOP` 등은 조회 범위에 남습니다. 여러 후보를 같은 검증 페이지에서 비교한 수치와 별도 대학 결과를 구별합니다. |
| `collectors/network.py` | `PublicHTTPS`가 robots, 목적지, 고정 IP, TLS, 리디렉션, 속도와 응답량을 검사합니다. HTML/JSON과 첨부 바이트는 같은 정책을 통과합니다. | 정책 확인 불가나 접근 제한이면 작업을 중단합니다. DNS/접속 실패를 정상 빈 목록으로 바꾸지 않습니다. |
| `collectors/extraction.py`, `collectors/attachments.py` | `extract_detail`이 목록과 상세의 동일성을 확인한 후 필드, 원문 위치, 짧은 인용, SHA-256을 붙입니다. `parse_attachment`와 `extract_attachment`는 파일 형식별 텍스트와 위치를 돌려줍니다. | 출처, 제목 또는 날짜 역할을 확인하지 못하면 부분 확인이나 충돌로 남깁니다. PDF 텍스트는 고정 버전의 pypdf로 읽고 지원되는 Mac에서는 PDFKit도 사용할 수 있습니다. Office 표의 행, 셀과 각주는 별도로 확인합니다. 구형 HWP 및 OCR은 기술 후보로 남습니다. |
| `opportunities.py`, `infrastructure.py` | `apply`와 `apply_in_transaction`이 출처별 관측, 버전과 조회 범위를 저장합니다. `activate_rule`, `rollback_rule`, `rule_history`가 검증된 버전과 전환 기록을 다룹니다. | 수집 주소나 공식 호스트 등 신뢰 범위가 바뀐 규칙은 재검증합니다. 마이그레이션 코드는 기존 SQL을 편집하는 대신 다음 번호를 추가합니다. |
| `collection_jobs.py` | `CollectionJobs.schedule`, `run_one`, `status`. 워커가 영속 예약을 인수해 결과, 확인 이력, 다음 실행 시각을 저장합니다. | 승인된 범위에서 재시도하고 접근 제한 출처는 일시정지합니다. 중간 종료와 동시 실행 검증은 `tests/test_jobs_v02.py`에 있습니다. |
| `skill_discovery.py`, `skill_registry.py` | 오류 코드에서 내부 대응과 검토할 패키지를 찾습니다. 공급자는 고정 공개 기술 용어로만 조회합니다. DB는 버전별 검토 상태를 기록합니다. | 차단된 사이트의 접근 제한은 유지합니다. 검토 결과와 운영 패키지 설치는 별개의 절차입니다. |

## 새 대학과 게시판 추가

```sh
python run_chiron.py --data-dir devdata university-import
python run_chiron.py --data-dir devdata inventory-import
python run_chiron.py --data-dir devdata university-discover 학교명 --live
python run_chiron.py --data-dir devdata university-onboard 학교명 --max-candidates 3 --live
python run_chiron.py --data-dir devdata board-activate 출처ID 규칙버전 --approve
python run_chiron.py --data-dir devdata board-collect 출처ID --live --pages 2 --details 3 --attachments 1
python run_chiron.py --data-dir devdata source-status 출처ID
```

등록된 대학·기관 출처에는 `source-onboard 출처ID --live`를 사용합니다. 공개 목록에서 조회한 학교는 `university-onboard 학교명 --live`로 시작합니다. 두 명령 모두 발견한 게시판 후보를 순서대로 별도 목록에서 검증하고, 선택까지 시도한 후보와 실패 사유, 남은 후보 수를 출력합니다. 기본 후보 한도는 세 곳이며 `--max-candidates`로 1~5를 지정할 수 있습니다. 특정 게시판을 검증하려면 `--board-url 게시판주소`를 사용하세요. 명령 출력의 `source_id`, `attempts[].version`을 다음 단계에 사용합니다. 자동으로 판독할 제목 열이 없으면 해당 게시판에 `--board-url 게시판주소 --holdout-url 별도페이지 --labels 정답.json`을 함께 지정합니다. 정답은 해당 페이지에서 확인한 절대 상세 URL을 키, 제목을 값으로 둔 JSON 객체입니다. 학교명만으로 연결할 수 없는 별도 공식 도메인은 운영자가 `configs/site.example.json` 형식의 출처 설정에서 확인하고 등록합니다.

새 형식을 점검할 때는 `board-auto 출처설정.json`, 구조 변경 후에는 같은 명령에 `--repair`를 사용합니다. 새 규칙은 검증 성공 후 명시적으로 활성화합니다. 이전 활성 버전을 복원하는 명령은 `board-rollback 출처ID 복원버전 --expected-active 현재버전 --approve`입니다. 출처의 주소나 신뢰 범위가 바뀌면 먼저 원문과 허용 호스트를 검토하세요.

## 같은 입력 재생

`--bundle 파일.json`은 `--live` 대신 쓸 수 있습니다. JSON에는 `pages` 객체를 두고 절대 URL마다 본문 문자열 또는 `body`와 `media_type`을 저장합니다. 첨부는 선택적인 `documents` 객체에서 URL마다 `base64`, `media_type`으로 전달합니다. 공식 원문 관측에서 만든 입력에는 `--from-live-capture`를 붙입니다. 합성 자료의 기본 모드는 `fixture`입니다. 캡처에 없는 URL은 `MISSING_SNAPSHOT`으로 남습니다.

`python run_chiron.py demo-collection`은 별도 설정 없이 합성 학교에서 발견, 검증, 작업 실행, 마감 근거, 추천, 구조 변경과 롤백을 차례로 보여 줍니다. `python scripts/verify_environment.py --source 출처설정.json --strict`는 실제 HTTPS와 loopback REST 서버 수신을 확인합니다. 원문 수집 성공을 판정하려면 허용된 환경에서 별도로 `board-collect --live`까지 실행해 목록과 상세 단계를 확인합니다.

[서울대 목록·상세 원문 및 수집 라이브러리 비교](../../verification/prebuilder-oss/collection/README.md), [정기 수집과 재시작](../collection-jobs.md), [외부 기술 검토](../skills-v02.md), [기존 모듈 계약](interfaces.md), [실제 표본과 측정 명령](../../benchmarks/evaluation/README.md)

### 학교 커넥터의 상세 확인

`import-legacy`와 `sync-legacy`는 출처 및 게시물 식별자, URL, 제목이 맞고 상세 실패 표시가 없을 때 목록을 보강합니다. 인하대 목록에서는 완전한 상세 제목 다음에 붙은 ‘새글’ 표기를 허용합니다. 잘린 제목, 다른 제목, 중복된 상세는 목록만 저장하며 `DETAIL_UNCONFIRMED`를 기록합니다. 고유 URL과 이전 관측 이력은 유지합니다. 협성문화재단에서는 빈 게시물 키가 다음 쪽에서 생략되는 이동을 확인했습니다. 운영자가 검증 행을 제공한 두 번째 쪽은 17건이 일치했습니다. [수집 재현 기록](../../verification/032-next/collection/README.md)

### 재단 게시판의 표 제목

공식 출처의 읽기 화면이 폼 안에 있는 경우에도, 게시판 상세를 나타내는 캡션과 표 머리글의 단일 제목이 목록 제목과 정확히 일치하면 같은 표의 본문을 읽습니다. 편집 입력, 중복 제목 셀이나 여러 상세 표가 있으면 제목 관계를 확인할 수 없습니다. 부천장학재단의 같은 원문 네 건에서 상세 확인이 0건에서 4건으로 증가했습니다. 서로 다른 공고를 바꾼 12개 조합은 모두 거절했습니다. [수정 전](../../verification/prebuilder-oss/new-source/before.json), [수정 후 개발 재생](../../verification/prebuilder-oss/new-source/after.json)

### 인하대 공지의 접수 기간

번호가 붙은 하나의 신청 기간은 원문 위치와 함께 보관합니다. 검증된 동일 공고의 게시일과 원문 요일이 맞으면 두 자리 연도를 확인할 수 있습니다. 범위의 첫 날짜를 마감으로 잘못 붙인 상류 자료는 같은 문구의 끝점까지 확인한 경우에만 바로잡습니다. 원래 관측값과 별도로 접수 시각을 보관합니다. [11건의 마감일 및 자격 발췌 검증](../INHA-DEVELOPMENT-REPLAY.md)

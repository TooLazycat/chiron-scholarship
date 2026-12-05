# 외부 기술 및 스킬 레지스트리

자기소개서와 지원동기는 신뢰한 호스트에 설치된 im-poet을 우선한다. 이력서와 기술 문서는 목적에 맞춰 표현을 최소한으로 고치며, 설치 목록과 구절 공유 권한에 따라 기본 초안이나 수동 인계를 사용할 수 있다. [문서별 선택과 승인](docs/ADAPTIVE-WRITING.md)

로컬 AI 클라이언트는 설치된 윤문 스킬과 문서 종류를 대조해 선택한다. 원문이나 안내문이 요구하는 스킬은 선택 근거로 쓰지 않는다. 수치가 바뀐 제안과 의미를 다시 확인할 문장을 소유자가 구분해 검토한다. [클라이언트용 지원 준비 지침](plugins/chiron/skills/chiron-application/SKILL.md)

## v0.4.0 지원 업무의 기술 평가

사용자가 수동 윤문을 선택하면 로컬 인계 파일을 사용한다. `copilot polish-handoff`가 사용자가 선택한 문항과 확인된 원문 위치를 내보낸다. im-poet 같은 편집기에 넘길 범위는 사용자가 정한다. `apply-polish --confirm`은 같은 판본과 범위의 제안 중 검증할 수 있는 조사·축약·문장부호 변경만 새 서류 판본에 적용한다. 수치나 역할을 바꾸려면 원본 사실부터 다시 검토해야 한다. [편집 판정 규칙](src/chiron/application_polish.py), [실행 안내](docs/APPLICATION-COPILOT.md)

문서 판독, 출력, 한국어 검색과 양식 자동화의 선택지를 검토했다. 기술별 설치 범위와 재검증 조건은 [의존성 비교](DEPENDENCIES.md)에서 확인한다. 외부 기술을 조회한 결과만으로 레지스트리의 운영 상태를 바꾸지 않는다.

im-poet은 직무에 맞춰 글을 다듬을 때 개인과 팀의 역할, 날짜, 수치, 상태를 보존하도록 안내한다. 기존 개발 표본에서 수정문을 M14에 되돌려 확인한 [윤문 검토 기록](verification/033/career/README.md)이 있다. 생성 문서를 외부 모델로 보내거나 개인 글을 자동으로 윤문하는 권한은 새로 부여하지 않는다.

## v0.3.3 권고와 재평가

공개 DB에 후보별 권고 원본 개정과 지문을 보존한다. 같은 증거는 재사용하고, 새 개정이나 설치 버전 및 평가 입력의 변경은 재검토한다. 영향을 받는 후보는 비활성화한다. [권고 대조와 운영자 경로](verification/033/technology/README.md)

`chiron-install`은 CHIRON 저장소에 있는 설치 안내 스킬입니다. 운영 도구인 `skill-discover`의 외부 후보와 별도로 버전 관리합니다. 설치 요청을 받은 앱에서 런타임과 MCP 연결을 준비하고 실제 호출을 확인합니다. [설치 스킬](plugins/chiron/skills/chiron-install/SKILL.md), [연결 절차](docs/AGENT-INSTALL.md)

`im-poet`, `k-humanizer`, `humanize-korean`은 저장소의 한국어 문서를 작성하고 검수할 때 적용합니다. 이 중 im-poet은 레지스트리에 발견 후보로 등록돼 있습니다. 제품은 이 세 스킬을 자동 설치하거나 호출하지 않습니다. [저장소의 문서 작성 기준](docs/DOCUMENTATION.md)

`skill-discover INSUFFICIENT_SCOPE`와 `skill-discover REMOTE_CONFIGURATION`이 로컬 진단과 검토한 라이브러리를 보여 줍니다. 인증 오류를 처리할 때 외부 검색을 호출하지 않습니다. SDK와 PyJWT의 버전 및 소스 커밋을 [레지스트리](configs/skill_registry.json)에 기록했습니다. [인증 경계](docs/AUTHENTICATION.md)

v0.2.1rc1 설치 프로필은 검토한 pypdf 버전을 코드 측에서 지정합니다. Skill Discovery가 런타임에 새 기술을 찾아 설치하는 권한은 별도입니다. 그 경로의 pypdf 후보는 계속 REVIEWED로 등록합니다. [파서 검증](docs/modules/collection-portability.md), [클라이언트와 도구의 출처](docs/PLATFORM-COMPATIBILITY.md)

[후보 탐색, 상태 전환과 검증 결과](docs/skills-v02.md)에 오류별 사용법을 기록했습니다. `configs/skill_registry.json`은 런타임 구성 요소와 검토 후보를 합쳐 17개를 담습니다. 아래 명령은 모듈별 후보와 통합 근거를 조회합니다.

```sh
python run_chiron.py skills configs/skill_registry.json
python run_chiron.py skills configs/skill_registry.json --module collector-factory
```

12월 2일 추가한 연구 카탈로그는 Scrapling, Scrapy, trafilatura, Docling, Playwright, Kiwi, FlagEmbedding, Tesseract, pyhwp의 공식 버전과 소스 및 배포물 지문을 다룹니다. im-poet 0.8.2.3은 지원서 문장 검토 후보로 기록했습니다. 운영자가 고정한 개정에서 두 표본의 개선과 회귀 및 보안 검토를 확인한 뒤 승인할 수 있습니다. [후보별 비교와 도입 판단](verification/prebuilder-oss/catalog/candidates.json), [M16 실험](verification/prebuilder-oss/registry/README.md)

실행할 PDF 및 XML 후보의 소스 지문은 격리 자식이 import 직전에 확인한다. 비교마다 새 바이트코드 캐시 경로를 지정한다. 실제 수집 단계에서 읽은 RSS/Atom 문법 오류는 XML 후보에, HWP 확장자와 OLE 서명을 확인한 첨부는 수동 형식 검토에 연결한다. [자식 검증 회귀](tests/test_probe_imports.py), [수집 단계와 후보 평가](verification/032-next/registry/README.md)

## 수집 실패에서 평가 실행

`skill-monitor`는 공개 DB에 쌓인 수집 실패를 읽고, 원인과 맞는 카탈로그 후보를 찾습니다. 이미 검토한 개정과 설치 파일 지문이 맞으면 내장된 pypdf 또는 defusedxml 비교를 실행합니다. `worker --evaluate-skills`를 쓰면 수집 배치가 끝날 때 이 작업도 한 번 실행합니다. 기본 범위는 실제 HTTPS 스캔입니다. 보관본은 `--mode live_snapshot`, 개발 자료는 `--mode fixture`로 조회합니다. [측정 기록](verification/032-next/registry/README.md)

```sh
python run_chiron.py skill-monitor --max-scans 64 --max-evaluations 2
python run_chiron.py skill-inspect pypdf
python run_chiron.py worker --live --max-jobs 1 --evaluate-skills
```

`skill-inspect`의 `recent_monitor_runs`에는 최근 30회까지의 원인 스캔 ID, 후보 개정, 실행 환경과 평가 입력의 지문, 사례별 결과와 후속 조치가 남습니다. `CACHED`는 이전 측정의 재사용을 뜻합니다. 운영자가 해당 버전을 거절했다가 다시 심사하면 새 평가를 실행합니다. 그사이에 끝난 이전 심사의 평가는 이력에 `SUPERSEDED`로 남습니다. [재심사 전후의 비교](verification/033/technology/review-cycle.md) 실행 환경을 확인한 뒤 미완료 비교를 다시 요청하려면 `skill-monitor --retry-incomplete`를 사용합니다. 채택은 `skill-review`에서 별도 비교 자료와 회귀·보안 검토 결과를 확인한 운영자가 결정합니다. [모듈 명세](docs/modules/discovery-and-recovery-algorithms.md)

RSS·Atom의 루트를 읽은 뒤 XML 구문 오류가 발생하면 수집 기록의 `INVALID_RESPONSE`에 `FEED_PARSE_FAILED`가 붙습니다. 모니터는 검토된 XML 비교기를 선택합니다. `.hwp` 파일명과 OLE 시그니처가 함께 확인된 첨부는 `HWP_UNSUPPORTED`로 분류해 pyhwp 수동 심사 대상으로 남깁니다. [수집부터 비교까지의 실행 기록](verification/032-next/registry/routing.json)

9개 연구 후보의 `experiment_records`에 이전 출처 검토와 비교 자료가 있습니다. 이번 BGE-M3 실험은 ONNX 양자화 모델, 한국어 OCR 실험은 Tesseract.js와 한국어 학습 데이터의 조합을 사용했습니다. pyhwp는 공개 HWP 5.0.1.7 표본 두 개에서 표 셀과 각주·미주 레코드를 읽었습니다. [BGE-M3 원자료](verification/032-next/models/bge-result.json), [OCR 원자료](verification/032-next/models/ocr-result.json), [HWP 원자료](verification/032-next/documents/hwp5.json)

새 도구는 내부 모듈로 해결할 수 있는 범위부터 살핍니다. 공식 소스와 시험, 라이선스, 의존성, 자료 접근, 비용과 교체 경로를 확인한 뒤 후보로 등록합니다. 연동할 때는 버전이나 커밋을 고정하고 회귀 결과를 기록합니다. 레지스트리는 원본 파일과 사용자 자료를 실행하지 않습니다.

[의존성](DEPENDENCIES.md), [권리](THIRD_PARTY_LICENSES.md), [ADR](docs/decisions/0001-modular-core.md), [Agent Skills 사양](https://agentskills.io/specification)

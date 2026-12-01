# PROJECT CHIRON v0.3.1 — Local-first Career Intelligence

**Public Alpha**는 파일과 터미널을 사용할 수 있는 AI 클라이언트에서 설치해 시험하는 버전입니다. Python 패키지와 클라이언트 매니페스트는 `0.3.1`, Git 태그는 `v0.3.1`입니다. GitHub에서는 Pre-release로 구분합니다. [버전별 다운로드](https://github.com/jhchoi0309/Project-CHIRON/releases/tag/v0.3.1)

## 한국어 안내

- 공개 공고 검색, 상세, 원문 근거와 변경 이력을 로컬 MCP에서 조회합니다. REST와 선택형 Streamable HTTP도 같은 Core를 사용합니다. 개인 모드를 승인하면 확인된 경험을 Career Memory에 저장하고, 장학금 자격 대조, 지원서 준비와 작업 인수인계를 이어갈 수 있습니다.
- 첫 설치에는 연결을 확인할 합성 예시 한 건이 들어 있습니다. 개인 추천과 장학금 추천에서 설치 예시를 제외합니다. 공개 검색으로 예시를 열면 출처가 합성인지 확인할 수 있습니다. `refresh-public`은 검토된 공식 게시판 한 곳에서 시작하며 DNS, robots 또는 원문 확인이 실패하면 그 사유를 기록합니다. 실제 자료를 확보한 범위는 수집 기록에서 확인하세요.
- 로컬 SQLite에는 사용자가 승인한 개인 기록을 보관합니다. 같은 OS 계정에서 권한을 받은 앱은 같은 데이터를 사용할 수 있습니다. 앱이 도구 응답을 모델에 보낼 때는 해당 서비스의 데이터 처리 정책도 적용됩니다.
- 공식 릴리스의 공개 ZIP, Python wheel, 클라이언트별 플러그인 여섯 종, 설치 스킬과 SHA-256 목록을 제공합니다. 내부 QA용 218건 표본은 별도입니다. ZIP에 동봉한 의존성은 Apple Silicon의 CPython 3.14용입니다. 다른 장비에서는 OS, CPU와 Python 버전에 맞는 wheel이 필요합니다. [설치 및 업데이트](AGENT-INSTALL.md)

rc6의 합성 개발 표본 52판정에서 규칙은 30건이 일치했고 적격 12건 중 3건을 찾았습니다. 잘못된 적격 확정은 나머지 40건 중 0건이었습니다. 모델 단독은 적격 12건을 모두 찾았고 40건 중 2건을 잘못 적격으로 판정했습니다. 하이브리드가 규칙에서 바꾼 최종 판정은 0/52입니다. 독립 공고에 대한 성능과 실제 선발 가능성은 아직 측정하지 않았습니다. [비교에 사용한 개발 자료](../verification/v030rc6/experiment/README.md)

## English release notes

CHIRON is a local-first career assistant. It connects one shared career memory and public opportunity store to supported MCP clients. It can explain scholarship eligibility with source references, prepare an application using confirmed experiences and hand off work between authorized clients. Local stdio, optional Streamable HTTP and the REST interface share one core.

The public kit includes one labeled fictional notice for installation checks. Personal recommendations exclude the installer example. Use the official-board refresh for real notices and check the reported coverage, evidence and observation time. The private QA kit contains 218 historical records. Only the macOS arm64 CPython 3.14 offline dependencies are bundled.

The frozen rc6 development panel found 3/12 eligible cases with rules and made 0/40 false eligible decisions. The standalone model found 12/12 with 2/40 false eligible decisions. The hybrid added no decision gain on those 52 cases. Independent scholarship scoring, native Windows and Ubuntu device trials, native model-selected tool calls and the competition builder require separate evidence. A successful local query may return a stored observation. [Install in English](installation/EN.md), [known issues](../KNOWN_ISSUES.md)

## 검증 기록

설치, 통신 및 게시 후 검사는 제품 커밋과 배포 해시에 연결합니다. 장비 또는 정답지가 필요한 단계는 각 표의 대기 상태로 남깁니다. [현재 상태와 검증 원본](CURRENT_STATE.md), [기능별 로드맵](../ROADMAP.md)

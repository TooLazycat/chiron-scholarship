# 외부 기술 및 스킬 레지스트리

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

새 도구는 내부 모듈로 해결할 수 있는 범위부터 살핍니다. 공식 소스와 시험, 라이선스, 의존성, 자료 접근, 비용과 교체 경로를 확인한 뒤 후보로 등록합니다. 연동할 때는 버전이나 커밋을 고정하고 회귀 결과를 기록합니다. 레지스트리는 원본 파일과 사용자 자료를 실행하지 않습니다.

[의존성](DEPENDENCIES.md), [권리](THIRD_PARTY_LICENSES.md), [ADR](docs/decisions/0001-modular-core.md), [Agent Skills 사양](https://agentskills.io/specification)

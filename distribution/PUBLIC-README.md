# PROJECT CHIRON vCHIRON_RELEASE_VERSION CHIRON_PACKAGE_CHANNEL

CHIRON_PACKAGE_PUBLICATION

이 배포본에는 설치 도구와 공통 MCP 서버, CHIRON이 작성한 합성 장학금 예제 한 건이 들어 있습니다. 새 설치에서 `장학`을 검색하면 `[합성 예시] 장학금 검색 연습`을 확인할 수 있습니다. 모집 기관, 실제 지원 자격과 지급액은 제공하지 않습니다. 기존 공개 DB와 개인 메모리는 보존합니다.

## 설치

로컬 파일과 터미널을 쓸 수 있는 AI 에이전트에 이 폴더를 열고 요청하세요.

> CHIRON 스킬과 MCP를 현재 사용 중인 AI에 설치하고 장학금을 검색해 연결을 확인해 줘.

English: Allow your local agent to open this folder and ask “Install the CHIRON skill and MCP for my current AI client and verify a scholarship search.” The included example is fictional. It cannot establish an actual award, verified eligibility or an open application period.

패키지의 `docs/RELEASE-CHIRON_RELEASE_VERSION.md`에서 이번 버전의 설치 옵션과 검증 범위를 확인할 수 있습니다. Application Copilot으로 실제 지원 서류를 준비하려면 문서 출력 기능을 설치하고 소유자가 확인한 포트폴리오를 등록하세요. [내 포트폴리오로 지원 준비하기](https://github.com/jhchoi0309/Project-CHIRON/blob/CHIRON_SOURCE_REVISION/docs/OWNER-APPLICATION-PILOT.md)

[한국어 설치 안내](https://github.com/jhchoi0309/Project-CHIRON/blob/CHIRON_SOURCE_REVISION/docs/AGENT-INSTALL.md)와 [English installation guide](https://github.com/jhchoi0309/Project-CHIRON/blob/CHIRON_SOURCE_REVISION/docs/installation/EN.md)에서 패키지에 맞는 절차를 확인하세요. 에이전트가 현재 앱을 식별하지 못하면 `codex`, `claude`, `gemini`, `antigravity` 중 사용할 앱 하나를 명시하세요.

저장소 접근 권한이 없는 경우 아래 명령을 압축을 푼 폴더에서 실행할 수 있습니다. Python 3.12 이상이 필요합니다. Python 3.14를 쓰는 Apple Silicon Mac에 맞는 오프라인 키트가 함께 있다면 설치 명령에 `--offline`을 추가하세요. 다른 환경의 온라인 설치에는 의존성 다운로드가 필요합니다.

```sh
sh install.sh install --client auto --scope user --dry-run
sh install.sh install --client auto --scope user --yes
sh install.sh doctor
```

```powershell
py -3 scripts/install.py install --client auto --scope user --dry-run
py -3 scripts/install.py install --client auto --scope user --yes
py -3 scripts/install.py doctor
```

MCP 등록 뒤에는 같은 앱에 스킬 두 개를 설치합니다. 예를 들어 Codex라면 `python3 scripts/install_skill.py install --client codex --scope user --yes`를 실행하세요. Windows에서는 `python3`을 `py -3`으로 바꾸고, 다른 앱에서는 MCP 설치 때 확인한 클라이언트 이름을 사용합니다. 이미 네이티브 플러그인을 설치한 앱은 패키지에 든 스킬을 사용합니다. Claude Desktop용 MCPB는 MCP 서버를 연결합니다. MCP stdio 프로세스 재접속은 AI 앱에서 모델이 도구를 선택했는지와 별도로 확인합니다. 공개 조회가 기본이며 개인 권한은 따로 선택합니다.

## 공식 공고 받기

설치를 마친 뒤 패키지 폴더에서 macOS와 Linux는 `sh install.sh refresh-public`, Windows는 `py -3 scripts/install.py refresh-public`을 실행하세요. 처음 설치할 때 지정한 `--prefix`가 있다면 갱신 때도 같은 값을 사용하세요. 서울대 지구환경과학부의 공식 공지 첫 페이지와 상세 최대 3건을 읽어 내 컴퓨터의 공개 DB에 저장합니다. `status`와 `diagnostics.failures`에서 확인 범위와 실패 원인을 볼 수 있습니다. AI에서 “서울대 지구환경과학부 장학 공고와 원문을 보여줘”라고 요청하세요.

After installation, run the refresh command above from the extracted folder. It checks the official SNU department board on demand. Search the stored notices using `source_id="snu-sees-notices"`. The installation example remains available under `fixture:install`. [Collection and coverage](https://github.com/jhchoi0309/Project-CHIRON/blob/CHIRON_SOURCE_REVISION/docs/LIVE-COLLECTION.md)

## 자료와 권리

현재 자료는 사용자 계정의 로컬 폴더에 저장합니다. 실행 중인 DB를 동기화 폴더에서 공유하지 마세요. 실제 대학 공고 원문, 팀 내부 검증 자료와 독립 평가 정답은 이 배포본에 들어 있지 않습니다. 직접 확보한 공고를 수집하는 절차는 [수집 안내](https://github.com/jhchoi0309/Project-CHIRON/blob/CHIRON_SOURCE_REVISION/docs/LIVE-COLLECTION.md)에 있습니다.

[같은 커밋의 전체 개발 자료](https://github.com/jhchoi0309/Project-CHIRON/tree/CHIRON_SOURCE_REVISION), [업데이트와 제거](https://github.com/jhchoi0309/Project-CHIRON/blob/CHIRON_SOURCE_REVISION/docs/UPDATE-AND-UNINSTALL.md), [외부 구성 요소의 라이선스](https://github.com/jhchoi0309/Project-CHIRON/blob/CHIRON_SOURCE_REVISION/THIRD_PARTY_LICENSES.md). 포함된 외부 wheel은 원래 배포자의 라이선스와 고지를 담고 있습니다.

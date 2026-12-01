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

macOS arm64와 CPython 3.14.7에서 제품 시험 554개 중 552개가 통과했다. Linux와 Windows에만 해당하는 두 시험을 생략했고 실패는 0개였다. 별도 설치한 QA wheel에서 공고 ID와 URL 218/218쌍, REST 3/3경로, MCP stdio와 Streamable HTTP의 공개 도구 각각 7/7을 대조했다. 네이티브 Codex 도구 호출은 9개 환경 중 1개, 실제 모델의 자연어 도구 선택은 0개다. 서울대 공식 게시판의 직접 수집은 robots 확인에 필요한 DNS 조회에서 멈췄고 새로 저장한 공고는 0건이었다. [Mac 실행 결과](../verification/v031/mac-device.json), [9개 환경](../verification/v031/matrix.json)

On the M1 Mac, 552 of 554 product tests passed. Two OS-specific tests were skipped and none failed. The QA installation restored all 218 canonical IDs and URLs, reached three REST endpoints and called seven public tools on each MCP transport. Native Codex tool invocation was verified on one of nine target environments. Native model-selected tool use and the 20-notice blind evaluation remain unmeasured. The Mac's direct official-board run stopped during DNS resolution for the robots check.

GitHub 공개 시각은 2026년 12월 2일 01:51:12 KST이다. 게시한 설치 파일을 새 Mac 사용자 환경에서 시험했다. 설치는 한 번의 측정에서 9.444초가 걸렸고 Codex를 재시작한 후에도 한글 검색과 근거 조회가 동작했다. [설치 후 재시작 시험](../verification/v031/published-install.json) [게시 기록](../verification/v031/github-publication.json), [작업 보고서와 장비별 후속 검사](../verification/v031/README.md)

저장소 링크와 요청 한 문장으로 시작한 독립 Mac 설치는 4분 32초가 걸렸다. 한 익명 환경에서 Python의 GitHub 인증서 확인이 실패해 시스템 TLS 검증을 사용하는 curl과 태그의 해시 검증기로 설치를 완료했다. [측정 결과](../verification/v031/blind-install.json), [검증한 대체 절차](TROUBLESHOOTING.md)

## 공개 파일과 제품 소스

제품 커밋은 `13a8d814a75d58b34c5c038f580eb86c543a6747`이다. Apple Silicon에서 독립된 두 체크아웃으로 빌드해 공개 패키지와 내부 QA 패키지의 바이트를 각각 대조했다. 공개된 파일 열 개를 다시 내려받아 각 파일의 크기와 SHA-256, 설치 ZIP 내부 파일 152개를 대조했다. [게시 후 다운로드 검사](../verification/v031/postpublication-distribution.json) GitHub가 태그에서 별도로 만드는 소스 아카이브는 이 표의 설치 파일에 포함되지 않는다.

| 파일 | 바이트 | SHA-256 |
|---|---:|---|
| [checksums.json](https://github.com/jhchoi0309/Project-CHIRON/releases/download/v0.3.1/checksums.json) | 1,501 | `68fd081fb2b32d452f8d292bbab33349d388452b20691b4ac54a203c257e68b8` |
| [chiron-antigravity-0.3.1.zip](https://github.com/jhchoi0309/Project-CHIRON/releases/download/v0.3.1/chiron-antigravity-0.3.1.zip) | 12,638 | `5ef3e26655602aee45520b1817499c36664acb2f94933650820519a865e72945` |
| [chiron-claude-code-0.3.1.zip](https://github.com/jhchoi0309/Project-CHIRON/releases/download/v0.3.1/chiron-claude-code-0.3.1.zip) | 13,040 | `a99fc3240a58201207f0aac3fa5581d11fa28fc001ded0d034391093a9485adb` |
| [chiron-claude-desktop-0.3.1.mcpb](https://github.com/jhchoi0309/Project-CHIRON/releases/download/v0.3.1/chiron-claude-desktop-0.3.1.mcpb) | 7,231 | `781d16b07ea43f6ad054c268fe15f202c79bbbf38978350f1fb8384e40295148` |
| [chiron-codex-marketplace-0.3.1.zip](https://github.com/jhchoi0309/Project-CHIRON/releases/download/v0.3.1/chiron-codex-marketplace-0.3.1.zip) | 14,191 | `6a249be0252a9ade0e5ea7bb001a5832c9667ad2ad8a3a2a5b9179c3f18b197b` |
| [chiron-gemini-0.3.1.zip](https://github.com/jhchoi0309/Project-CHIRON/releases/download/v0.3.1/chiron-gemini-0.3.1.zip) | 12,726 | `aa8c169cd6cd0a83c187697011d45d44dbdd6543abb4c6cfd1a1a7798e74dbe9` |
| [chiron-installer-skill-0.3.1.zip](https://github.com/jhchoi0309/Project-CHIRON/releases/download/v0.3.1/chiron-installer-skill-0.3.1.zip) | 4,454 | `04d35ef3c9453eaf2df241a7f2ad8e72b1eaa0e6b1f6a864b9bc62913277aa88` |
| [chiron-openai-0.3.1.zip](https://github.com/jhchoi0309/Project-CHIRON/releases/download/v0.3.1/chiron-openai-0.3.1.zip) | 13,507 | `0dc8aee4bf1a0c87201bac6b45fc338af655ab718f48e134ec3b3a111750d9c2` |
| [project-chiron-v0.3.1.zip](https://github.com/jhchoi0309/Project-CHIRON/releases/download/v0.3.1/project-chiron-v0.3.1.zip) | 9,577,386 | `6b8b802837090bbd81e4117a5efafdcaf5f8169fdfdcda3bc8c481deda090735` |
| [project_chiron-0.3.1-py3-none-any.whl](https://github.com/jhchoi0309/Project-CHIRON/releases/download/v0.3.1/project_chiron-0.3.1-py3-none-any.whl) | 285,995 | `c56701084db6061956feccd9abf610acc0d129665abe9dffdff81a31a666a934` |

[엔진별 감사](modules/public-alpha-engine-audit.md), [공개 및 내부 빌드 원본](../verification/v031/distribution.json), [대상 장비별 절차](DEVICE-VERIFICATION.md)

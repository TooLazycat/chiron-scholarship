# v0.3.0rc2 설치와 검증 기록

2026년 12월 1일 KST에 MacBook Air M1에서 확인했습니다. 이 기록과 배포 매니페스트의 제품 소스는 `3a542a6292ec788a05c3b5a1be05a11e50616dc4`입니다. 이전 후보 소스는 `6ac0df6`, 검증 커밋은 `fa735cc`입니다.

| 검사 | 결과 | 원자료 |
| --- | --- | --- |
| Mac 전체 회귀 | 377개 중 375개 통과, 실패 0개. Windows DACL과 Linux 전용 2개 생략. 이전 rc1의 358개도 다시 실행해 356개 통과, 같은 전용 시험 2개 생략 | [새 설치와 장비 검사](mac-device.json) |
| 원래 공고와 통신 | 개발 키트에서 218/218의 ID와 URL 일치. 실제 REST 3/3, stdio와 Streamable HTTP에서 각각 7/7 및 재접속 | [장비 검사](mac-device.json) |
| 공개 ZIP | 두 번 빌드한 ZIP과 wheel이 바이트 단위로 일치. 매니페스트 139개 항목 검증. 합성 공고 1건, 개인 DB 생성 없음 | [빌드](reproducibility.json), [공개본 검사](public-manifest.json), [파일별 SHA-256](checksums.json) |
| 실제 Codex | CLI 0.171.0. 공개본의 오프라인 설치 9.372초. 두 세션 모두 도구 7개 호출, 동일 합성 공고 ID 확인. 공식 URL 없음, 근거 상태 UNVERIFIED | [공개본 플러그인](public-codex-plugin.json), [기존 218건으로 실행한 RPC](mac-codex.json) |
| 사용자 데이터 | rc1 업그레이드 11.180초, 재설치 2.447초, 복구 10.805초, 제거 2.945초. 27개 검사 통과. 공고 218건의 ID와 URL, 합성 개인 자료와 다른 앱 설정 보존, 중복 등록 0건 | [수명주기](lifecycle.json) |
| Antigravity | CLI 1.4.12에서 스킬 2개와 MCP 서버 1개의 플러그인 등록과 제거 확인. 실제 도구 호출은 미검증 | [네이티브 등록](antigravity-native.json) |
| 대표 클라이언트 9개 조합 | L3 1/9, L4 0/9. Mac Claude Code와 Gemini CLI의 실행 파일 확인 단계에서 중단. Windows 및 Ubuntu 여섯 조합은 미실행 | [전체 표](client-matrix.json), [Claude Code](mac-claude.json), [Gemini CLI](mac-gemini.json) |
| 배포 전 점검 | Git 객체와 공개 배포 파일에서 지정한 민감 파일명, 실제 홈 경로 및 자격증명 패턴 검출 0건. 포함된 의존성 wheel 30개의 해시와 권리 고지 확인 | [검사 범위](privacy.json), [공개본 내용](public-manifest.json) |

첫 통합본에서는 예전 ZIP의 검증 응답에 필드가 추가돼 기존 시험 하나가 실패했습니다. 과거 매니페스트의 응답 형식을 복원하고 동일한 검사 전체를 다시 실행했습니다. [최초 실패](preflight-regression.json)

공유 메모리는 사용자별 권한이 다른 로컬 SDK 세션에서 검사했습니다. 학적과 소득 등 실제 개인 기록을 사용한 클라우드 모델 평가는 별도 과제입니다. 개발에 쓴 공고 발췌문의 마감 제공 4/4, 자격 제공 3/4와 자격 정확도 3/3은 [이전 후보의 재평가](../v030rc1/README.md)에 해당합니다. 독립 장학금 정답 20건, 대학 직접 HTTPS, 카카오 빌더 연결은 이번 설치 검증의 성능 수치에 포함하지 않습니다.

[설치와 제거](../../docs/UPDATE-AND-UNINSTALL.md), [설치용 에이전트 안내](../../docs/AGENT-INSTALL.md), [문서 검사](documentation.json)

이 프로젝트를 처음 본 에이전트가 저장소 안내와 해시가 확인된 공개 ZIP으로 새 테스트 홈에서 두 스킬과 MCP를 설치했습니다. 실제 Codex를 재시작해 합성 공고의 상세와 근거를 다시 읽기까지 2분 22초가 걸렸습니다. GitHub 다운로드와 모델의 자연어 선택은 이 시험에 포함하지 않았습니다. [독립 설치 기록](cold-install.json)

## 게시 후 첫 설치

GitHub에 게시한 파일 10개를 내려받아 크기와 SHA-256, 원본과의 바이트 일치를 확인했습니다. [배포 기록](github-publication.json)

별도의 Mac 테스트 홈에서 공개 저장소 링크로 시작해 로그인 없이 공식 ZIP을 받았습니다. 설치부터 확인까지 포함한 전체 시간은 4분 32초였습니다. Codex CLI 0.171.0을 두 번 실행했으며, 두 세션 모두 스킬 2개와 공개 도구 7개를 찾았습니다. 두 세션에서 각각 ‘장학’ 검색, 상세 조회, 근거 조회를 호출해 같은 합성 공고 ID를 확인했습니다. 테스트 환경에 현재 앱을 알려 주는 값이 없어 설치 시 앱 이름을 직접 지정했습니다. [독립 설치 측정](public-github-install.json), [TLS 환경 설정](../../docs/TROUBLESHOOTING.md)

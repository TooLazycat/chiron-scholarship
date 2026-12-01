# v0.3.0rc1 실측 기록

2026년 12월 1일 KST에 검증했습니다. 후보 소스와 wheel, ZIP의 공통 커밋은 `6ac0df6c7726f175fae2bdb4c17f7b67c693d09e`입니다. 기준은 rc2 병합 `85cbde5`입니다.

| 검사 | MacBook Air M1 실측 |
| --- | --- |
| 환경 | macOS 27.2.1 arm64, Python 3.14.7, MCP SDK 1.30.0 |
| 이전 기준 | rc2 전체 339개. 337개 통과, 2개 생략, 실패 0개 |
| 후보 회귀 | 358개 중 356개 통과, 2개 생략, 실패 0개. 깨끗하게 복제한 체크아웃과 설치 환경으로 실행 |
| 새 설치 | 받은 ZIP을 한글과 공백이 있는 경로에 풀고 해당 wheelhouse로 오프라인 설치. 공개 DB 설치, 개인 폴더 초기화와 클라이언트별 설정은 별도 실행 |
| 공개 DB | 218/218개 공고의 ID와 대표 URL 일치 |
| 통신 | REST 3개 요청 3/3. stdio와 Streamable HTTP에서 각각 공개 도구 7/7 및 재연결 |
| 같은 저장소 | 서로 다른 권한의 로컬 MCP 세션 3개에서 기억과 지원 일정 조회, 변경과 충돌 판정, 재접속 검사 |
| 실제 AI 클라이언트 | Codex 0.171.0의 공개 도구 RPC로 L3 1/9. L4 0/9 |
| 재현 빌드 | 서로 다른 두 경로에서 만든 wheel과 ZIP의 바이트 일치. ZIP 내부 구성원 442개 해시 검증 |

[M1 실행 JSON](mac-device.json), [ZIP 설치 JSON](mac-zip.json), [Codex JSON](mac-codex.json), [9개 조합 JSON](client-matrix.json), [배포 SHA-256](checksums.json), [ZIP 구성원 검증](manifest.json)

Claude Code와 Gemini CLI는 이 Mac에서 실행 파일을 찾지 못했습니다. Claude Desktop 4.29.0에서는 로그인 완료 전 화면까지 확인했습니다. MCPB를 포함한 배포본 다섯 개는 공통 런처를 시험했습니다. Windows와 Ubuntu 실기, 앱의 원격 등록 및 자연어 평가를 기다립니다. [Claude Code 기록](mac-claude-code.json), [Gemini CLI 기록](mac-gemini-cli.json), [플랫폼 사용 안내](../../docs/NATIVE-AI-CONNECTION.md)

## 공고와 장학금

서울대 지정 게시판의 엔진 직접 HTTPS는 DNS 조회가 실패해 robots 확인에서 멈췄습니다. 신규 공고의 순차 저장과 MCP 확인은 시도하지 못했습니다. 한국장학재단의 직접 요청도 robots 확인 단계에서 멈췄습니다. 공식 웹을 별도로 읽어 확인한 장학금, 근로와 지급 공지 4건은 저장 관측값입니다. [서울대 요청 단계 JSON](mac-direct.json), [장학금 출처](../../docs/SCHOLARSHIP-MVP.md)

기존 다섯 대학의 본문 발췌문을 다시 평가했습니다. 마감 제공은 3/4에서 4/4, 반환 마감 정확도는 3/4에서 4/4, 자격 제공은 2/4에서 3/4, 정확도는 1/2에서 3/3으로 달라졌습니다. 공통 마감이 없는 한 공고에는 v0.3.0rc1에서 공통 마감을 반환하지 않았습니다. 이 자료는 개발에 사용했습니다. [rc1 원자료](replayed-fields-rc1.json), [기존 표본과 판정](../../BENCHMARK.md)

별도의 합성 장학금 한 건과 가상 프로필 두 개에서는 금액 제공이 0/1에서 1/1, 자격 판정 일치가 1/2에서 2/2였습니다. 실제 장학금의 독립 정답 20건, 잘못된 적격 판정률, 실제 사용자 시간 절감과 모델 비용은 미측정입니다. [합성 기준 점수](scholarship-synthetic-rc2.json), [합성 후보 점수](scholarship-synthetic-rc1.json), [독립 정답지](../../benchmarks/scholarship/README.md)

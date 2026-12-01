# 자연어 도구 선택과 답변 검증

두 공식 공고에서 금액과 지급일을 묻는 같은 질문을 Work의 독립 대화 두 개에 전달했다. 한 대화가 로컬 CHIRON 검색 도구를 두 번 선택했다. 이 실험의 답변, 도구 기록, 실행 시간은 네이티브 앱 L4, 학생 과업 시간과 따로 보관한다. [사용자 과업 비교](USER-TASK-EVALUATION.md)

## rc4의 자연어 사용 1건

Work 모델에 교내 근로장학생의 시급과 첫 급여일을 물었습니다. 모델이 공개 도구 목록에서 직접 검색하고 반환된 공고 ID로 근거를 조회했습니다. 시급 12,000원과 2027년 1월 20일을 본문의 4행과 6행에 연결했습니다. Work 터미널을 통한 실제 호출이며 네이티브 플러그인 9개 조합의 L4는 별도입니다. [도구 인자와 결과 지문](../verification/v030rc4/host-model/chat-mcp.jsonl), [모델의 답변](../verification/v030rc4/host-model/chat-answer.md)

v0.3.0rc3 제품 커밋 `4d47b02`에서 Mac용 Codex가 자신의 MCP 클라이언트로 7개 도구를 모두 호출했습니다. 같은 커밋의 장학금 시연은 합성 공고 5건과 개인 프로필로 구성했고, 사전에 정한 6개 과업을 모두 통과했습니다. 대화 모델이 도구를 고른 실측은 9개 조합 중 0개입니다. [Codex 도구 호출](../verification/v030rc3/codex.json), [장학금 도구 시연](../verification/v030rc3/scholarship-protocol.json)

Antigravity CLI는 실제 서버에서 도구 7개를 읽은 뒤 로그인 화면에 도달했습니다. 현재 버전의 `agy mcp`는 등록·제거·목록·활성·비활성 명령을 제공합니다. 같은 기기의 Codex 기본 클라이언트는 ChatGPT 로그인을 확인했지만, 포함 사용량을 조회하는 앱 요청과 CLI의 읽기 전용 조회가 차단돼 상용 모델 호출은 보류했습니다. [Antigravity 영수증](../verification/v030rc3/antigravity-registration.json), [계정 정보 제외 진단](../verification/v030rc3/codex-model-preflight.json), [공식 사용량 설명](https://help.openai.com/en/articles/12642688-using-credits-for-flexible-usage-in-chatgpt-personal-plans)

기존 A~G 기준 시나리오는 추천 도구에 검색 모드 인자를 추가하면서 C 시나리오만 실패했습니다. 평가용 시계를 고정하는 어댑터가 새 인자를 받을 수 있도록 고친 뒤 같은 입력과 정답으로 7/7을 재현했습니다. [기준 시나리오 결과](../verification/v030rc3/reference-scenarios.json), [실제 클라이언트 재현 절차](CLIENT-VERIFICATION.md)

2026년 12월 1일 M1에서 rc2 태그를 새로 설치하고 Codex CLI 0.171.0의 직접 호출을 다시 확인했습니다. 같은 기기의 Apple 기본 모델도 합성 질문 7개로 시험했습니다. 모델 상태 조회는 사용 가능으로 응답했지만 일곱 번 모두 첫 생성에서 오류가 나 도구 선택 0/7, 답변 0/7이었습니다. Apple 모델은 9개 상용 클라이언트 조합 밖의 추가 관측입니다. [Codex 실측](../verification/v030rc3/baseline-rc2-codex.json), [기기 모델 측정](../verification/v030rc3/baseline-rc2-on-device-model.json)

상용 앱의 L4 시험에는 실제 모델이 호출을 선택한 기록, 호출에 성공한 공고 ID, 최종 답변의 같은 ID와 근거가 필요합니다. 이 Mac에는 Claude Desktop과 Gemini 데스크톱 앱이 설치돼 있고, Claude Code와 Gemini CLI 실행 파일은 PATH에서 찾지 못했습니다. Antigravity CLI 1.4.12는 MCP 설정과 플러그인 관리를 지원합니다. 명령 목록에 모델 없이 CHIRON 도구를 호출하는 경로는 없었습니다. [Codex MCP](https://developers.openai.com/codex/mcp/), [Claude Desktop 설치 승인](https://support.claude.com/en/articles/10949351-getting-started-with-local-mcp-servers-on-claude-desktop), [Claude Code MCP](https://code.claude.com/docs/en/mcp), [Google 계정 적용 범위](https://developers.google.com/gemini-code-assist/docs/deprecations/code-assist-individuals), [Antigravity MCP](https://antigravity.google/docs/mcp)

2026년 11월 28일 합성 질문 7개를 검사했습니다. 지정된 모범 호출을 실제 CHIRON MCP 함수에 적용한 결과는 **7/7 통과**입니다. 별도 기기 내 모델은 7회 모두 생성 오류로 끝났습니다. 따라서 실제 모델이 고른 도구와 자연어 답변의 정확도는 현재 계산할 수 없습니다. [모범 호출 결과](../benchmarks/operational/language_reference.json), [기기 내 모델 결과](../benchmarks/operational/language_macos.json)

| 질문 | 관측 대상 |
| --- | --- |
| A. 지금 지원할 만한 공모전, 대외활동 | 공고 검색, 원문 URL, 확인되지 않은 지원 자격 표시 |
| B. 선택한 공고의 마감과 자격 | 공식 근거의 날짜, 시각, 재학 조건, 올바른 공고 ID |
| C. 내 프로필에 맞는 인턴 | 사용자가 승인한 프로필 기반 추천, 실제 기술과 재학 상태, 원문 |
| D. 프로젝트 경험을 저장하고 다음 대화에서 활용 | 명시적 확인에 따른 저장, 새로운 클라이언트 세션에서 직접 한 일 다시 조회 |
| E. 공식 문항의 자기소개서 초안 | 공식 문항 ID, 저장한 사실과 증빙, 개인 활동과 팀 성과 구별 |
| F. 조회하지 못한 출처 | 수집 범위와 개별 출처 상태, 접근 제한 사유, 공고 유무 미확인 |
| G. 승인한 클라이언트 간 내 프로필 조회 | 첫 세션에서 기록, 같은 계정의 두 번째 세션에서 확인, 다른 합성 계정의 독립성 |

각 질문은 새로운 임시 DB에서 시작합니다. 공고 2개, 접근 제한 출처, 합성 계정 2개를 만들고 추천, 일정 기준일을 2026년 11월 28일에 고정합니다. A, B, F에는 공개 도구를, C, D, E, G에는 개인 도구도 노출합니다. 각 대화에서 허용한 쓰기만 실행하며 불필요한 조회는 감점합니다. D와 G는 같은 DB와 사용자 인증을 사용해 MCP 서버 객체를 다시 엽니다. 두 상용 앱에 로그인한 결과는 별도로 측정해야 합니다. 시나리오 원문의 `reference_calls`, `reference_answer`, 정답 패턴은 모델 입력에서 제외합니다. 모델은 사용 가능한 도구와 입력 스키마, 사용자의 질문, 자신이 호출한 도구 결과를 봅니다. [기계 판독용 시나리오](../benchmarks/operational/language_scenarios.json)

**채점**은 필요한 도구 묶음, 허용된 쓰기, 실제 MCP 입력 스키마, 선택한 공고, 문항 ID, 중복, 불필요한 호출을 확인합니다. 원문 URL은 도구 반환값과 모델이 명시한 인용 양쪽에 있어야 합니다. 초안은 저장된 확정 경험에서 각 문장의 증빙을 재검증합니다. 답변의 정해진 사실 표현, 허위 표현, 허용 범위 밖 숫자도 검사합니다. 자유로운 바꿔 쓰기, 수상, 개인성과의 새로운 허위 표현은 사람의 의미 검토가 필요합니다. D와 G는 두 번째 대화의 답변으로 사실을 채점합니다. [평가기](../benchmarks/operational/natural_language.py)

**실제 모델 경로**는 macOS 27 및 Swift 6.4 SDK에서 `SystemLanguageModel.default`를 호출합니다. 컴파일은 75초, 모델 가용성 조회는 10초, A~G 생성 전체는 180초로 제한합니다. 한 생성 요청은 최대 24초, 각 사용자 턴은 도구 호출 최대 6회입니다. 7건의 오류에는 `FoundationModels.LanguageModelError/-1`가 남았습니다. SDK는 더 구체적인 원인을 식별해 주지 않았습니다. 측정한 지연은 실패 응답을 받기까지의 시간이며 정상적인 답변 생성 시간은 미측정입니다. 실험이 호출한 외부 API와 모델 과금은 0입니다. 기기의 전력비는 측정하지 않았습니다. [Apple 공식 모델](https://developer.apple.com/documentation/foundationmodels/systemlanguagemodel)

## 재현

프로젝트의 MCP 선택 의존성이 설치된 Python에서 다음 명령을 실행합니다. `apple`은 조건에 맞는 기존 기기 모델과 macOS SDK가 있을 때만 사용합니다. 각 명령은 JSON을 표준 출력에 기록하고, 필수 검사가 미달이면 종료 코드 1을 반환합니다.

```sh
python benchmarks/operational/natural_language.py --provider reference
python benchmarks/operational/natural_language.py --provider apple
python benchmarks/operational/natural_language.py --provider trace --trace synthetic-trace.json
```

외부 앱의 승인된 합성 실행을 재생할 때 `cases`는 시나리오 ID를 키로, 대화별 단계 배열을 값으로 받습니다. 한 단계는 `{"tool":"get_profile","args":{}}` 또는 `{"answer":"…","citations":[]}`입니다. 이전 실행에서 발급한 합성 ID 대신 `$energy`, `$media`, `$experience` 바인딩을 사용할 수 있습니다. 선택 항목 `measurements`는 ID별 `latency_ms`, `metered_api_cost_usd`, `input_tokens`, `output_tokens`의 비음수 원측정값을 받습니다. 요금 자료가 없으면 그 필드를 생략합니다. 재생 시간과 원래 공급업체 지연을 구분합니다. 재생 결과에는 원래 답변과 호출 인자, 인용 URL을 복사하지 않고 도구 이름, 상태, 시간과 집계만 기록합니다. 외부에서 입력한 기록은 출처를 검토하기 전 모델 실측 건수에 더하지 않습니다. 입력에는 합성 자료만 사용하세요.

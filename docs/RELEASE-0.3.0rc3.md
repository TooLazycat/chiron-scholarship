# PROJECT CHIRON v0.3.0rc3 — Eligibility & Recommendation Intelligence

2026년 12월 1일 MacBook Air M1의 로컬 개발 후보입니다. 제품의 이전 기준은 rc2 태그 `3a542a6`, 작업 브랜치는 `develop/eligibility-recommendation`입니다. 게시된 rc2의 태그와 설치 파일은 그대로 유지합니다.

제품 소스는 `4d47b0226c8c011fe7ae6d4d094bcbf3e65cdca9`입니다. 공개 설치 구성과 개발 검증 구성 모두 서로 다른 임시 폴더에서 두 번 빌드해 ZIP과 wheel의 바이트가 일치했습니다. [구성별 SHA-256](../verification/v030rc3/distribution.json)

## 제품에서 달라진 점

- 관심사와 단어가 하나도 겹치지 않는 장학금도 명시적 범위의 후보로 읽고, 자격을 평가한 뒤 순위를 매깁니다. 추가 확인, 지원 불가, 접수 시기와 사용자 관련도를 구별합니다. [추천 추적](../verification/v030rc3/recommendation.json)
- 자격조건의 적용 학기, 학점 만점, 제외와 예외를 확인합니다. 충족 여부와 별도로 공고의 요건 전체가 확보됐는지 판단합니다. 원문이 불완전하거나 두 표의 행을 연결해야 하는 경우 보류합니다. [조건 평가 명세](modules/eligibility-algorithm.md)
- 공개 MCP에서 기존 근거 도구로 조건 발췌문을 받아 구조화한 제안을 제출할 수 있습니다. 원문 해시와 범위가 달라지면 이전 확인을 재사용할 수 없습니다. 저장은 명시적인 로컬 운영자 작업입니다. [팀원용 계약](../benchmarks/scholarship/EXTRACTION-CONTRACT.md)
- 지원서에서 수치와 성과의 주체를 확인하고 문장별로 확인된 경험과 버전을 돌려줍니다. 학생이 가용 시간과 준비할 일을 제공하면 로컬에서 준비 일정을 역산합니다. [개인 메모리 및 초안](modules/personal-intelligence-algorithms.md), [시간과 일정](modules/intelligence-engines.md)
- 장학금 유형, 금액 단위, 한도와 지급 시기를 구분합니다. 공개 웹과 연결된 MCP로 확인한 개발 자료를 별도로 불러올 수 있습니다. [자료 범위와 재생 방법](SCHOLARSHIP-SOURCES-rc3.md)

## 실제 공고에서 확인한 개선

인하대 장학공지 11건에서 기존 커넥터가 모든 항목을 한 줄로 전달했습니다. 두 번호 사이에서 항목의 끝을 확인할 수 있을 때만 문장을 분리하도록 수정해 마감 제공이 1/11에서 7/11, 자격 발췌 제공이 0/11에서 10/11로 늘었습니다. 날짜와 시각을 같은 시간대에서 대조한 마감은 7/7 일치했고 원래 문자열까지 일치한 값은 3/7이었습니다. 자격 발췌 10건은 모두 사전에 선택한 문장을 포함했지만 그 전체 문자열과 일치한 건은 0건입니다. [측정 방법과 다른 필드](../BENCHMARK.md)

실제 구조화 날짜와 본문을 함께 넣은 11건에서 충돌 없이 제공한 마감은 5/11 → 7/11, 그중 원문과 같은 순간을 가리킨 마감은 4/5 → 7/7이었습니다. 최종 마감 11건의 상태는 검증 3건, 부분 확인 4건, 충돌 1건, 미반환 3건입니다. 공고 46131의 구조화된 마감과 본문의 마감은 서로 다른 날짜였습니다. 기존 필드와 보완 관측을 함께 저장하고 잘못 조합된 접수 기간은 충돌 상태로 반환합니다. 전체 필드를 복원한 재생과 본문만 재생한 경우의 제공률은 따로 읽어야 합니다. [원문 재생 및 실제 SQLite와 MCP 대조](../verification/v030rc3/scholarship/product/inha-connector.replay.json)

## 측정과 배포 범위

독립 정답 20건은 팀이 보관합니다. 이 후보의 수치는 합성 개발 자료, 실제 원문 재생, 수작업으로 검토한 관측, 프로그램의 직접 HTTPS 요청을 구분해 읽어야 합니다. Mac 자체 HTTPS의 세 시도는 robots 조회 DNS에서 멈췄습니다. 팀은 Windows 장비에서 같은 수집기로 재검증할 수 있습니다. 실제 AI 제품에서는 프로토콜, 클라이언트 RPC, 모델의 자연어 도구 선택을 별개로 집계합니다. [검증 원자료](../verification/v030rc3/README.md), [장비 절차](DEVICE-VERIFICATION.md)

공개용 구성은 합성 공고 1건을 포함합니다. 개발 검증용 구성은 기존 공개 공고 218건의 ID와 URL을 대조하는 데 사용합니다. 개인 Career Memory는 로컬 SQLite에 있고 업데이트와 공고 수집이 분리되어 있습니다. ZIP은 검증 후 풀어서 기존 설치 관리자를 실행합니다. 설치 스킬, Python wheel, 플랫폼별 플러그인은 같은 제품 버전을 사용합니다. [설치 및 제거](INSTALLATION.md), [9개 환경 검증 기준](TESTING-MATRIX.md), [공모전 빌더](BUILDER.md)


## 전체 회귀 시험

기준 rc2는 377개 중 375개 통과, OS 전용 2개 생략입니다. 최종 rc3는 444개 중 442개 통과, OS 전용 2개 생략, 실패 0개입니다. Mac에서 기존 공고 218개의 ID와 대표 URL 지문을 대조하고 실제 REST 3/3, stdio 7/7, Streamable HTTP 7/7을 확인했습니다. Python 3.12와 3.15에서는 코어 사례 35개씩을 별도로 실행했습니다. [최종 장비 원본](../verification/v030rc3/mac-device.json), [보조 Python 시험](../verification/v030rc3/core-python.json)

## 실제 제품과 설치

MacBook Air M1에서 새 공개 ZIP을 오프라인 설치하는 데 15.415초가 걸렸습니다. 이전 버전에서 업데이트, 복구, 재설치, 제거까지 27/27개 확인 항목이 통과했습니다. 실행형 패키지 6종의 런처로 시작한 실제 stdio에서 장학금 검색과 동일 공고의 근거를 읽었습니다. 나머지 일곱 번째 구성은 설치를 안내하는 스킬입니다. [새 설치](../verification/v030rc3/public-release-install.json), [수명 주기와 DB 보존](../verification/v030rc3/public-release-update.json)

실제 앱의 도구 호출은 Mac의 Codex 한 곳에서 통과했습니다. 추가로 Antigravity CLI에서 등록 후 새 프로세스의 도구 목록 7개를 확인했으며 호출 기록은 0건입니다. 모델이 자연어를 받아 도구를 고른 9개 조합은 모두 미검증입니다. [제품별 실측](../verification/v030rc3/client-matrix.json), [Antigravity](../verification/v030rc3/antigravity-registration.json)

설치 시 코어 버전은 `0.3.0rc3`, 플러그인 매니페스트는 `0.3.0-rc.3`입니다. 공개 ZIP 144개 항목을 해시로 검증했습니다. 공개 설치본에 포함된 플랫폼별 오프라인 의존성은 macOS arm64 CPython 3.14용입니다. Windows 및 Ubuntu의 이번 제품 설치, 팀의 독립 장학 20건, 실제 상용 모델 단독과 하이브리드의 비교는 다음 검증 대상으로 남습니다.

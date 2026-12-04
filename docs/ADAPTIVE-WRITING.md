# 지원 서류의 로컬 윤문

로컬에서 지원 서류를 생성한 뒤, 현재 AI 클라이언트에 어떤 문서와 문항을 보여 줄지 선택한다. 특정 자기소개서 문항만 고르면 다른 문항이나 이력서의 구절은 전달되지 않는다. 클라이언트에는 해당 직무, 선택한 문항과 분량, 사용자가 확인한 경험 구절이 보인다. 원본 파일 경로와 전체 프로필은 전달 목록에서 제외한다. 구절 안에 직접 적은 개인 정보는 편집할 원문에 남으므로 공유 전 범위를 확인한다. [지원 준비 흐름](APPLICATION-COPILOT.md)

| 문서 | 설치 목록에서 먼저 선택하는 스킬 | 편집할 때 보는 기준 |
|---|---|---|
| 자기소개서 | im-poet | 각 문항의 질문에 답하는지 읽고 개인이 한 일을 문장에 남긴다. |
| 이력서 | k-humanizer | 담당 역할, 범위와 기술명을 짧은 항목 안에서 읽을 수 있게 한다. |
| 경험 및 직무기술서 | k-humanizer | 무엇을 어떻게 확인했는지 설명하고 개인과 팀의 성과를 구분한다. |
| 직무 포트폴리오 | im-poet | 처음 보는 사람이 과제와 작업 결과를 따라갈 수 있게 설명한다. |

문서당 스킬 하나를 선택한다. 이력서와 경험기술서에는 `k-humanizer`, `humanize-korean`, `im-poet` 순서로 설치 목록을 살핀다. 자기소개서와 포트폴리오에는 `im-poet`, `k-humanizer`, `humanize-korean` 순서다. 이는 문서별 편집 목적에 맞춰 정한 기본 순서다. 승인된 클라이언트가 실제로 사용할 수 있는 스킬 이름만 전달한다. 선택할 스킬이 없으면 기본 생성본으로 검토하거나 로컬 편집자에게 직접 인계할 수 있다. Core가 외부 편집 모델을 호출하거나 스킬을 설치하는 과정은 없다.

## 제안을 확인하고 새 판본으로 반영하기

승인된 로컬 클라이언트는 `request_application_writing`으로 편집할 구절을 받아 현재 세션에서 제안을 작성한다. `review_application_writing`은 제안을 원본 및 최신 지원서와 대조한다. 로컬 소유자가 다음 명령으로 같은 검토를 실행할 수 있다. 예시에서 `writing-request.json`은 새로 만들 파일이고 `proposal.json`은 편집자가 돌려준 제안이다.

```sh
chiron-core copilot writing-request my-job writing-request.json --kind cover_letter --question q1 --skill im-poet --confirm
chiron-core copilot review-writing my-job proposal.json
chiron-core copilot review-writing my-job proposal.json --apply-verified --confirm
chiron-core copilot verify my-job
```

제안은 인계 파일의 `proposal_template`에 있는 스키마, 지문과 범위를 그대로 사용한다. 바꿀 구절만 `edits`에 `id`와 전체 수정문 `text`로 담는다. 클라이언트는 도구 목록과 인계 응답 양쪽에서 이 두 필드의 형식을 읽을 수 있다. 그대로 둘 문장은 생략할 수 있다. 검토 결과에는 원문과 제안 문구, 판정 이유가 함께 나온다.

| 결과 | 다음 처리 |
|---|---|
| `verified` | 소유자가 구체적인 변경을 확인하면 새 PDF와 DOCX를 만든다. |
| `owner_review` | 독립적으로 같은 뜻임을 입증하지 못했다. 지원자가 검토하고, 새로운 사실은 포트폴리오 원문에서 확인한다. |
| `rejected` | 수치가 달라졌거나 수정 후 문항의 전체 분량이 제한을 벗어났다. 원문과 채용 양식을 다시 대조한다. |
| `unchanged` | 기존 문구를 사용한다. |

검토 또는 거절 항목이 남은 묶음은 반영을 보류한다. 검증한 항목만 반영하려면 해당 항목을 골라 제안 파일을 다시 검토한다. 신청서의 판본, 공고, 프로필이나 원문 근거가 달라졌다면 새 인계를 받아야 한다. 이전 서류와 원본 포트폴리오는 별도 판본으로 보존한다. 의미 검사는 소수의 한국어 동사 표현과 보호한 인용을 다룬다. 같은 수치가 남아 있어도 개인의 성과를 팀 전체의 성과로 바꾼 문장이나 새로운 인과관계, 비유는 자동으로 승인하지 않는다. [구절 검증](../src/chiron/application_polish.py), [문서별 선택 및 검토](../src/chiron/adaptive_writing.py)

## 평가한 범위

설비 계측과 고객지원 직무 두 곳에서 지원 서류 네 종류씩을 만들었다. 실제 Work 편집 세션이 총 34개 구절에서 31개 수정을 제안했다. 확인 가능한 표현 수정 21개를 반영하고 의미를 확인해야 하는 10개는 원문으로 두었다. 네 문항의 분량을 확인했고 기존 파일 16개의 해시와 새 PDF 및 DOCX 16개의 회사명, 직무명, 반영한 문구를 대조했다. [합성 원문](../verification/copilot-040/writing/portfolio.md), [요청과 응답을 재생하는 코드](../verification/copilot-040/writing/compare.py), [집계 결과](../verification/copilot-040/writing/study.json)

별도 Work 모델 세션이 어느 쪽이 수정본인지 표시하지 않은 문서 8쌍을 한 번씩 읽었다. 문장 자연스러움은 7쌍에서 수정본을 선호했고 설비 계측 이력서 한 쌍은 동점이었다. 직무 적합성과 개인 역할의 명확성은 8쌍 모두 동점이었다. 평가자는 고객지원 안내문에 실제로 교정한 표현을 예시로 보여 주고, 설비 인계서에는 특정 점검 항목을 선택한 근거를 보이면 더 읽기 쉽겠다고 적었다. 그런 사례는 원문에서 추가로 확인해야 한다. 사람의 수정량, 문서 선호와 채용 효과는 측정하지 않았다. 양쪽 문서의 문장 차이에서 수정 방향을 짐작할 수 있고, 이 실험은 내용과 문체를 읽었으므로 서류의 시각적 완성도는 [별도 평가](../verification/copilot-040/layout/)에서 다룬다. [평가 문서 원본](../verification/copilot-040/writing/blind-documents.json), [독립 모델 응답](../verification/copilot-040/writing/reader-response.json)

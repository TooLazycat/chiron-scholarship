# Scholarship Mode 개발과 시연

## 번호로 적힌 자격조건

예를 들어 공고가 “다음 중 하나” 아래에 재학생과 휴학생을 열거하면 각 항목을 둘 중 하나의 선택지로 읽는다. 원문에 있는 항목을 모두 읽었는지, 다른 제한이나 추가 첨부가 있는지도 확인한다. [갈대 공고에서 달라진 판정](../verification/v030rc6/README.md)

## 자격을 더 확인해야 할 때

학생에게 학적을 물어야 하는 경우와 공식 원문의 제외 조항을 찾아야 하는 경우를 나눠서 안내한다. 허용되는 학적 중 하나가 확인됐다면 다른 대안을 다시 묻지 않는다. 자격이 맞아도 접수 기간을 확인할 수 없으면 현재 신청 가능한 목록과 구분해 표시한다. [실제 도구로 재현한 예와 측정 범위](../verification/v030rc5/README.md)

## 동시에 신청하거나 수혜할 수 있는 공고

장학금, 생활비 지원, 교내 근로, 인턴 공고 중 2~5건을 선택하면 조합별 신청과 수혜 제약, 겹치는 면접·근무 시간, 확인이 필요한 공고를 볼 수 있습니다. 같은 기간의 일회성 확정 단가 등 계산 조건을 갖춘 경우에만 합계를 제공합니다. [금융 조합의 입력과 한계](modules/financial-combinations.md), [실제 공고에서 확보한 조건 범위](INHA-DEVELOPMENT-REPLAY.md)

rc3에서 공식 모집 자료 33건을 별도 개발 세트에 추가했습니다. 사용자의 전공과 단어가 겹치지 않아도 신청 요건과 모집 시기를 확인할 수 있습니다. 지급 주기와 최대 금액을 따로 표시하며, 원문이나 사용자 정보가 부족하면 추가 확인 목록에서 확인할 수 있습니다. [33건의 출처와 가져오기](SCHOLARSHIP-SOURCES-rc3.md), [후보와 금융 조건](modules/retrieval-and-ranking-algorithms.md), [팀원 추출 계약](../benchmarks/scholarship/EXTRACTION-CONTRACT.md)

팀의 [아이디어 원본](idea-money-urgent-students.md)에서 제시한 자격 대조와 원문 확인을 첫 시연으로 채택했습니다. 금액은 명시 금액, 중복 제한과 지급 시기를 함께 표시합니다. 실제 수령액과 팀의 독립 20건 성능은 미확인입니다.

등록금이나 생활비가 필요한 학생이 장학금, 생활비 지원과 교내 근로를 찾아 자격을 대조하고 신청을 준비합니다. 기존 공고 저장소와 자격 평가, Career Memory, MCP Gateway를 사용합니다. 학생마다 다르게 확인하는 정보는 개인 저장소의 성적과 학적, 지원구간, 수혜 이력입니다.

## 공고를 확보한 경로

| 경로 | 확인한 범위 |
| --- | --- |
| 공식 웹 원문 | 한국장학재단 국가장학금과 근로장학금, 인하대 미래자동차사업단의 근로장학생, 광양시 생활비 장학금 지급 자료를 읽었습니다. 4건을 출처와 확인 시각을 남긴 관측값으로 가져왔습니다. 광양 자료는 지난 접수와 지급에 관한 보도입니다. |
| 공공데이터포털 | 한국장학재단의 파일 데이터 `15028252`는 CSV, 월간 갱신, 이용허락범위 제한 없음으로 표시됩니다. 2026년 12월 1일 메타데이터에서 10월 14일자 자산을 확인했습니다. Public Data Lens에서 6월 12일자 파일의 관측값 1,850행과 22개 열을 확인했습니다. 최신 파일의 원본 바이트는 미확보입니다. |
| Inha Public Notice MCP | `inha-scholarship`을 최근 144시간과 한도 5로 조회했습니다. 이 범위에서 반환 0건과 출처 오류 0건입니다. |
| Opportunity Radar MCP | 링커리어에서 목록 2페이지와 48건을 반환했습니다. 상세 표본 2건은 주소와 제목이 맞았고 자격 필드는 0건이었습니다. 한 본문에서 자격 표제를 확인했으므로 최초 누락은 해당 상세 필드의 추출입니다. 두 응답 모두 관련 첨부 링크를 반환하지 않았습니다. CHIRON은 식별이 맞는 상세 본문에서 읽은 증거를 부분 확인으로 저장합니다. |
| CHIRON 직접 HTTPS | M1에서 한국장학재단을 자체 요청했을 때 robots 확인 단계에서 멈췄습니다. 결과 코드 `ROBOTS_UNVERIFIED`, 직접 상세 수집 0건입니다. |

후속 수집 후보는 대학 장학과 근로 게시판, 지방자치단체와 지역 인재육성재단, 기업과 민간재단의 공식 모집 페이지입니다. 공공데이터의 이름과 URL은 탐색 후보로 사용합니다. 실제 지원 판단에는 접수 시각과 대상의 원문을 다시 검토합니다. [공공데이터포털](https://www.data.go.kr/data/15028252/fileData.do), [국가장학금](https://www.kosaf.go.kr/ko/notice.do?mode=view&seqNo=21508), [국가근로](https://www.kosaf.go.kr/ko/notice.do?mode=view&seqNo=21507), [인하대](https://fvt.inha.ac.kr/fvt/boardview/5/342), [광양시](https://gwangyang.go.kr/kor/board.es?act=view&bid=0057&list_no=310512&mid=a11007000000)

```sh
python scripts/prepare_scholarship_data.py catalog "공공데이터포털에서 받은.csv" --limit 10
python scripts/prepare_scholarship_data.py official --data-dir ./scholarship-public
python run_chiron.py --data-dir ./scholarship-public search --mode scholarship
```

결과의 `freshness`에서 저장된 관측값과 원문 재검증 여부를 확인합니다. 자격 증거의 상태가 부분 확인이고 모집의 필수 조건 전체가 확인되지 않았다면 적격을 단정하지 않습니다.

## 공통 조건과 판단

AND, OR, NOT의 하위 조건과 수치 범위를 JSON 트리에 보관합니다. 명시된 학적과 학년, 학업 기준, 학자금 지원구간의 적용 학기와 복합 연결어를 읽습니다. 선언형 조건에는 전공, 학교, 거주 기간, 연령 기준일, 수혜 이력도 표현할 수 있습니다. 팀이 확인할 때는 원문의 캠퍼스, 학기와 기준일을 확인합니다. 부정이나 예외가 불명확한 문장과 서로 다른 원문은 확인이 필요한 상태로 남깁니다.

| 상태 | 뜻 |
| --- | --- |
| `ELIGIBLE` | 필수 조건이 확인되고 해당 조건을 만족 |
| `INELIGIBLE` | 확인한 필수 조건을 만족하지 않음 |
| `NEEDS_VERIFICATION` | 조건의 범위 또는 사용자 확인 자료가 부족 |
| `CONFLICTING_EVIDENCE` | 서로 다른 확인 근거가 충돌 |
| `NOT_APPLICABLE` | Scholarship Mode에 해당하지 않는 공고 |

지원 가능성과 선발 결과를 분리해 표시합니다. 원문에서 확인한 지원금 또는 시간당 금액에는 근거를 붙입니다. 중복 수혜 제한과 지급 예정일, 제출 서류를 함께 표시합니다. 근로비는 공고의 시급과 최대 근무 시간을 모두 확인한 경우에 한해 조건부 상한을 보여 줍니다. 대출은 별도 유형으로 분류하고 합산 수령액은 계산하지 않습니다.

## 시연 실행

```sh
PYTHONPATH=src python -m unittest -v tests.test_shared_local_memory
```

합성 장학금 및 지원 공고 다섯 건과 가상의 계정을 사용합니다. SDK가 세 개의 로컬 MCP 서버 프로세스를 차례로 연결합니다. 첫 통신에서 소유자가 승인한 이력서 인용, 학적, 성적과 지원구간을 입력하고, 두 번째 통신에서 맞춤 장학금과 지급 예정일을 확인합니다. 셋째 읽기 전용 세션은 초안 컨텍스트와 준비 일정을 이어 읽습니다. 저장한 작업 상태, 사용자 확인, 지원 일정의 버전 충돌, 재시작 이후 이어받기는 실제 프로토콜 호출로 확인합니다. [MCP 시연 테스트](../tests/test_shared_local_memory.py)

| 순서 | MCP 호출 |
| --- | --- |
| 사실 입력과 확인 | `import_career_document`, `confirm_career_document`, `update_scholarship_profile` |
| 맞춤 발견 | `find_scholarships` |
| 공식 근거와 자격 | `check_opportunity_eligibility`, `get_opportunity_evidence` |
| 지급 시점과 중복 제한 비교 | `find_scholarships(urgent=true)` |
| 지원 준비와 이어서 작업하기 | `get_application_context`, `review_application_draft`, `set_application_status`, `save_application_event`, `get_work_state` |

지원서의 원문과 사실 검토를 분리합니다. 자동 검토는 저장된 확인 인용, 팀과 개인의 역할, 글자 수를 대조합니다. 연결한 모델이 바꿔 쓴 문장의 뜻을 결정론적으로 확인하기 어려우면 검토 필요로 반환합니다. 신청 사유나 학업계획서에서 확인하지 않은 가정 형편, 수상 또는 숫자를 보태지 않습니다.

팀원은 [장학금 정답지 안내](../benchmarks/scholarship/README.md)에 따라 개발용 10건과 독립 평가용 20건을 만듭니다. 마감, 자격, 금액, 재현율과 근거는 적용 가능 여부와 분모를 함께 기록합니다. 관측값을 보강하는 시험, 합성 MCP 시연, 팀원 독립 평가의 결과는 따로 집계합니다.

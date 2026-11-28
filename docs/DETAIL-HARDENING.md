# 상세 공고 식별과 필드 추출 검증

2026년 11월 29일 KST에 rc1 개발 커밋 `205b84e`에서 세 학교의 실패를 추적했다. 비공개 Actions 실행은 당시 순천대와 국민대 상세 HTML의 SHA-256 및 단계 결과를 기록했고 원본 바이트를 보관하지 않았다. 아래 회귀 시험은 공식 페이지에서 다시 확인한 DOM의 필요한 태그와 필드만 담은 작은 투영본을 쓴다. 무관한 날짜, 문장과 주변 레이아웃은 일부 대체했다. 프로젝트의 직접 HTTPS 결과는 장비별 수집 보고서에서 확인한다. [Actions 실행](https://github.com/jhchoi0309/Project-CHIRON/actions/runs/46162002022) / [공개 테스트 자료](../tests/fixtures/notice_details/)

| 학교와 공고 범위 | rc1에서 끊긴 지점 | rc2에서 검증한 동작 |
| --- | --- | --- |
| 순천대 대학공지, `nttSn=281325130` | CI에서 상세를 수신하고 파싱했으나 마감, 자격을 모두 누락했다. 공식 DOM에서는 안내 표 전체를 `form`이 감싼다. rc1 리더는 그 하위의 날짜 및 참가 대상 문단을 모두 건너뛴다. | 표 설명과 정적 헤더가 모두 같은 목록 제목을 가리킬 때만 해당 표를 읽는다. 참가기한 12월 1일 18:00 KST, 별도 선착순 조건, 두 참가 집단을 각각 인용문과 함께 저장한다. 행사 날짜와 개인 제출 자료의 날짜는 접수 종료일에 쓰지 않는다. |
| 서울대 지구환경과학부 공지, `bbsidx=18704` | CI 수집기의 상세 식별 단계가 실패했다. 다시 확인한 첫 목록 링크에서는 제목만 보이고, 상세 H1에는 장학 분류가 앞에 붙으며 문서 title에는 사이트 경로가 뒤따른다. rc1의 허용된 구분자로는 두 문자열 모두 일치하지 않는다. | 실제 요청 URL의 동일성, 문서 제목 시작 부분에 기재된 전체 목록 제목, 분류 다음에 기재된 전체 헤딩을 확인한다. 본문 경계를 `bbs_contents`로 한정한다. |
| 국민대 경영대학 장학공지, `/scholarship/12540` | 지정한 상세에서 신원 미확인 오류가 기록됐다. 실물 DOM의 표제는 `.view-thead > p`에 있고 문서 title에는 게시판 이름만 있다. rc1은 이 정적 문단을 제목으로 읽지 않았다. | 표제와 같은 컨테이너의 상세 본문을 함께 확인한다. 게시판 링크와 유사 제목만으로는 통과시키지 않는다. 신청기간의 마감은 11월 10일 17:00 KST다. 원래 CI의 국민대 목록은 대학 전체공지, 상세는 경영대학 공고이므로 당시 목록에서 해당 글을 찾은 건수는 0/1이었다. |

검증에 사용한 공식 페이지 [순천대](https://www.scnu.ac.kr/SCNU/na/ntt/selectNttInfo.do?nttSn=281325130), [서울대 목록](https://sees.snu.ac.kr/community/notice?page=0), [서울대 상세](https://sees.snu.ac.kr/community/notice?bbsidx=18704&md=v&page=1), [국민대 상세](https://biz.kookmin.ac.kr/community/kookmin/scholarship/12540?pn=0).

## 재현 결과

macOS arm64, Python 3.14.7, MCP SDK 1.30.0에서 같은 세 개의 회귀 자료를 적용했다. 서울대 투영본의 합성 날짜는 실제 공고의 마감일 평가에서 제외했다. 실제 공고의 확인된 마감 두 건 중 rc1은 0/2를 제공했고 rc2는 2/2를 제공했다. 반환값 정확도는 rc1에서 계산할 수 없고 rc2에서는 2/2였다. 순천대의 자격과 조기마감 조건은 각각 0/1에서 1/1로 개선됐다. 위 수치는 개발에 사용한 상세 구조에서 나온 결과다.

`tests.test_notice_details`의 7개 테스트는 rc1 엔진으로 모두 실패했고 rc2에서는 7개가 모두 통과했다. 잘못된 게시물 ID, 가까운 제목의 기호 차이, 무관한 곳의 표제, 숨겨진 표, 폼 입력 컨트롤, 서로 어긋난 표 설명과 헤더를 검사했다. 별도 합성 학교에서 새 제목, 다른 날짜 및 Unicode/HTML 엔티티를 사용해 같은 추출 경로를 확인했다.

실제 SQLite 및 MCP stdio 시험은 고정 목록과 순천대 상세 투영본을 수집 런타임에 공급해 임시 DB에 저장한 뒤 SDK의 `search_opportunities`, `get_opportunity`, `get_opportunity_evidence`를 호출했다. 마감일, 선착순, 지원 대상의 값과 각각의 원문 인용, SHA-256 및 관측 시각이 일치했다. 원문의 두 참가 집단을 자연어 근거로 유지하며 자동 자격 확정은 보류한다. 선착순의 정원 충족 여부는 추가 실시간 확인이 필요하다.

루트에서 SDK가 설치된 프로젝트 Python으로 실행한다.

```text
python -m unittest tests.test_notice_details tests.test_extraction tests.test_runtime_collection -v
```

수집 엔진 변경은 [상세 파서](../src/chiron/collectors/extraction.py), 원문 구조와 경계 조건은 [회귀 테스트](../tests/test_notice_details.py)에서 관리한다.

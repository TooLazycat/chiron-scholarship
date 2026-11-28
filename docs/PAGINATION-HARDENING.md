# 중부대 페이지 이동과 수집 규칙 복구

## 기존 실행에서 확인한 범위

2026년 11월 29일 KST에 대조한 비공개 실행 `46162002022`의 중부대 측정값은 홈페이지 경로와 지정 게시판 경로로 나뉜다. 홈페이지 경로는 요청 5회 뒤 게시판 후보를 찾았고 `two_listing_pages`에서 `HOLDOUT_REQUIRED`로 멈췄다. 후보 주소와 HTML은 실행 결과에 보존되지 않았다. 별도로 일반공지 주소를 지정한 시험은 요청 3회로 목록과 상세를 수신했고 상세 제목과 본문을 확인했다. 그 시험의 `target_on_list`는 `false`였다. [기존 실행 원본 JSON](https://github.com/jhchoi0309/Project-CHIRON/blob/13e3f452fc58aa3629402f4288aee03774b4283c/verification/run-46162002022.json)

같은 날 중부대 일반공지에서 관측한 2쪽 링크의 `href`는 같은 `board.es`, `mid`, `bid`에 `nPage=2`를 붙였다. 숫자 링크의 `onclick`과 별개로 HTML에 이 주소가 있었다. 각 쪽에서 고정 공지 1건과 일반 공지 10건의 게시물 ID를 확인했다. 공통 고정 공지는 `355956`이고, 일반 공지의 ID는 두 쪽 사이에 겹치지 않았다. 목록 표시는 헤더 `div.dhead`와 본문 `div.dbody` 안의 `ul` 행 및 `li` 열로 구성됐다. 중부대 홈페이지에서 그때 선택했던 후보의 상세한 실패 원인은 재확인이 필요하다. [일반공지 첫 쪽](https://ipsi.joongbu.ac.kr/board.es?bid=0023&mid=a10504010000) · [두 번째 쪽](https://ipsi.joongbu.ac.kr/board.es?bid=0023&mid=a10504010000&nPage=2)

## 재현 결과

| 단계 | 수정 전 | 수정 후 |
| --- | --- | --- |
| 같은 게시판의 숫자 링크 | `nPage`를 필터 변경으로 판단해 후속 URL 0/1 | 게시된 인접 링크 1/1 인식 |
| 두 번째 쪽 정답 열 판독 | `nPage`만 고치면 `HOLDOUT_REQUIRED`. HTML `table`만 판독 | 같은 부모 아래 헤더와 본문이 명시된 목록형 표를 교차 확인. 둘째 쪽 URL과 시험 제목 11/11 일치 |
| 페이지별 ID | 이전 엔진은 첫 쪽에서 중단 | 첫 쪽 11건, 둘째 쪽 신규 10건, 두 쪽 21건. 반복 고정 공지 1건 |
| 반복 응답과 복구 | 주소가 달라지면 동일 공고를 되돌려 줘도 정상 규칙으로 진단할 수 있었음 | 새로운 ID를 검증할 수 없는 쪽을 표시하고 조회 범위를 미확인으로 유지. 수정 규칙은 독립적인 두 번째 쪽의 신규 ID 2건 이상 필요 |

위 수치는 공개 페이지에서 사람이 관측한 구조와 ID에 **합성 제목**을 결합한 오프라인 회귀 시험 결과다. 원본 전체 HTML 바이트, 상세 본문과 원래 10개 대학 전체의 재수집 성능은 이 시험의 측정 범위 밖이다. 이 Mac의 CHIRON 직접 요청은 `ROBOTS_UNVERIFIED`의 하위 원인 `DNS_ERROR`에서 종료되어, 이 경로로 수신한 중부대 목록은 0/1이었다.

## 수정과 재검증

`factory.py`는 페이지 키의 실제 숫자와 게시된 링크에 근거해 다음 쪽을 선택한다. 같은 게시판, 검색 범위, 페이지 순서와 게시물 ID를 검사한다. 잠재적 페이지 매개변수가 숫자가 아니거나 여러 번 지정되면 게시물 동일성 비교에서 그 값을 보존한다. 화면의 `새글` 표시와 링크 자체의 제목 표기가 일치할 때 공고 제목에서 상태 표시를 분리한다.

`discovery.py`는 게시물 URL 규칙과 독립적으로 제목 열을 읽는다. 목록형 표는 같은 컨테이너에 속한 헤더와 본문, 일치하는 열 개수, 제목 칸의 링크 1개를 요구한다. `HOLDOUT_REQUIRED`의 하위 원인 `NEXT_PAGE_UNCONFIRMED`와 `HOLDOUT_TITLE_COLUMN_UNCONFIRMED`로 두 실패 지점을 식별할 수 있다.

`runtime.py`는 두 번째 쪽이 기존 공고만 반환하면 그 자리에서 멈춘다. 반복 쪽에 이어지는 링크가 있으면 `PAGINATION_LOOP`, 끝난 것으로 보이지만 새 공고가 없으면 `FOLLOWUP_NOVEL_ROWS_UNCONFIRMED`를 남긴다. 수집한 공고를 보존하고 조회 범위는 일부 확인으로 보고한다. 복구 시 기존 규칙을 다시 검사하고, 독립 관측을 통과한 대체 규칙의 활성화는 기존 승인 정책을 따른다. 게시물 링크 키를 바꾸는 합성 장애 1/1건에서 두 쪽을 읽어 후보를 검증했고, 활성화 뒤 같은 규칙을 재사용했다. 실시간 사이트 장애에 대한 복구율은 아직 측정하지 못했다.

저장소 루트에서 설치한 개발용 Python으로 다음 검사를 실행한다. 시험은 고정 자료를 사용한다.

```shell
python -m unittest tests.test_pagination_rc2 tests.test_factory tests.test_runtime_collection tests.test_collector_repair_022 tests.test_jobs_repair tests.test_collection_portability.PublishedPagination
```

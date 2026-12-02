# 군산대 전기공학과의 페이지 이동과 수집 규칙 복원

2026년 12월 2일 국립군산대학교 전기공학과 학부 공지 게시판의 번호 링크와 게시물 주소를 확인했다. 첫째 목록과 둘째 목록에서 각각 상단 고정 글 두 개와 처음 나오는 번호 글 네 개를 골랐다. 고정 글 두 개의 `dataSid`는 양쪽 목록에서 같고 상세 주소의 `startPage`는 각각 1과 2였다. [첫째 목록](https://www.kunsan.ac.kr/electrical/board/list.kunsan?boardId=BBS_0000325&menuCd=DOM_000007904001000000&orderBy=REGISTER_DATE+DESC&paging=ok&startPage=1), [둘째 목록](https://www.kunsan.ac.kr/electrical/board/list.kunsan?boardId=BBS_0000325&menuCd=DOM_000007904001000000&orderBy=REGISTER_DATE+DESC&paging=ok&startPage=2), [고정 글 상세](https://www.kunsan.ac.kr/electrical/board/view.kunsan?boardId=BBS_0000325&dataSid=1386448&menuCd=DOM_000007904001000000&orderBy=REGISTER_DATE+DESC&paging=ok&startPage=2)

재생 입력에는 관측한 주소, 번호 링크와 게시물 식별자를 넣었다. 표의 HTML과 제목은 합성했다. 검증 대상은 첫 페이지 주소를 등록한 뒤 일어나는 규칙 추론, 둘째 페이지 대조와 수집이다. 홈페이지 메뉴에서 연결되는 별도 진입 주소, 실제 제목 추출, 게시판 전체와 수집기 직접 HTTPS는 측정하지 않았다. [입력과 실행 코드](study.py)

| 같은 입력의 관측값 | 기준 4a309ec | 수집기 수정본 |
|---|---|---|
| 규칙 자동 검증 | 둘째 페이지를 찾지 못해 중단 | 둘째 페이지의 주소와 합성 제목 6/6 일치, 새 글 4개 |
| 두 페이지에서 선택한 글 12행 | 수집 미실행 | 공개 식별자 10/10 일치, 중복 2행 |
| 여섯 반례에서 잘못 승인한 경우 | 0/6 | 0/6 |
| 게시물 키 변경 후 원래 구조로 복귀시킨 합성 시험 | 최초 규칙이 없어 미실행 | 대체 규칙 활성화, 다음 수집에서 퇴행 감지, 원래 규칙 복원 |

번호를 따르는 조건은 `paging=ok`이고 비어 있지 않은 단일 `boardId`가 유지되는 경우다. 다음 쪽 번호와 표시된 번호가 일치해야 한다. 게시판이나 검색어 변경, 쪽 건너뛰기, 맞지 않는 번호, 페이징 해제와 앞 페이지의 글만 되풀이한 경우를 각각 거절했다. 저장하는 공고 식별자 생성 방식은 유지한다. [기준 결과](baseline.json), [수정본 결과](candidate.json), [회귀 시험](../../../../tests/test_pagination_rc2.py)

[원본 이력 복원 절차](../../../../checkpoints/v0.3.3/README.md#복원)를 따라 두 버전을 담은 저장소를 준비한다. 기준 소스는 `4a309ec02f716b93a61a86dbe97a0361c30fe9fb`, 비교한 수집기 소스는 `ad93383e4481c667eade3eca60a70dd48c393fdf`에서 고정했다. macOS arm64, CPython 3.14.7에서 아래와 같은 절차로 각각 빈 데이터 폴더에서 실행했다.

```sh
work=$(mktemp -d)
python_bin=python3.14
for ref in 4a309ec ad93383; do
  mkdir -p "$work/$ref"
  git archive "$ref" src | tar -x -C "$work/$ref"
  PYTHONPATH="$work/$ref/src" "$python_bin" -P verification/033/collection/kunsan/study.py > "$work/$ref.json"
done
diff verification/033/collection/kunsan/baseline.json "$work/4a309ec.json"
diff verification/033/collection/kunsan/candidate.json "$work/ad93383.json"
```

최신 번들을 복원한 저장소에서 위 두 커밋으로 실행한 결과는 각각 보관한 기준 JSON 및 후보 JSON과 바이트 단위로 일치했다.

## 학과 홈페이지에서 시작한 별도 점검

학과 홈페이지에서 같은 메뉴에 있는 학부 공지, 대학원 공지와 포토갤러리 링크 세 개를 골랐다. 웹에서 확인한 URL, 화면의 링크 이름, 학부 메뉴의 리다이렉트 도착 URL과 도착 페이지의 글 두 건 및 번호 링크를 최소 HTML로 재구성했다. 홈페이지 전체, 원본 HTML과 직접 HTTPS 응답은 이 시험의 입력에 포함하지 않았다. [학과 홈페이지](https://www.kunsan.ac.kr/electrical/index.kunsan), [학부 공지 메뉴](https://www.kunsan.ac.kr/index.kunsan?menuCd=DOM_000007904001000000), [대학원 공지 메뉴](https://www.kunsan.ac.kr/index.kunsan?menuCd=DOM_000007904008000000)

기준과 수정 제품 모두 공지 메뉴 2개를 발견했고 갤러리를 선택하지 않았다. 학부 메뉴를 열면 같은 학교의 목록 주소로 이동하지만, 도착 주소의 `contentsSid`와 `cpath`가 둘째 페이지에서 사라지고 `paging`과 `orderBy`가 생긴다. 수집기는 두 주소가 같은 목록인지 확정하지 못해 `NEXT_PAGE_UNCONFIRMED`로 중단했다. 양쪽 제품 모두 같은 호스트, 같은 경로에 있는 대학원 게시판의 둘째 페이지도 학부 목록으로 인정하지 않았다. [학부 메뉴 도착 주소](https://www.kunsan.ac.kr/electrical/board/list.kunsan?boardId=BBS_0000325&menuCd=DOM_000007904001000000&contentsSid=2605&cpath=/electrical), [대학원 둘째 페이지](https://www.kunsan.ac.kr/electrical/board/list.kunsan?boardId=BBS_0000331&menuCd=DOM_000007904008000000&paging=ok&startPage=2)

위 표에서 개선된 부분은 같은 번호 형식인 학부 첫 페이지에서 둘째 페이지로 가는 경로다. 홈페이지 공지 메뉴에서 자동 등록까지 이어지는 경로는 두 제품 모두 미완료다. 이 한 학교에서 관측한 주소만으로 문맥 검사에서 두 매개변수를 전역으로 제거할 수 없다. [고정 입력과 실행 코드](landing.py), [기준 결과](landing-baseline.json), [수정본 결과](landing-result.json)

```sh
PYTHONPATH=src python3.14 -P verification/033/collection/kunsan/landing.py
```

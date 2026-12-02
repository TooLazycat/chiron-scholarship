# 개인 경험 검색, 주장 검토 및 일정 비교

2026년 12월 2일 Apple M1, 메모리 8 GB, macOS arm64에서 각 비교군을 별도 Python 3.12.16 프로세스로 실행했다. 임시 작업 폴더와 합성 입력만 사용했다. 시간은 질의별 15회 중 중앙값을 구하고 이를 다시 질의 간 중앙값으로 집계했다. RSS는 프로세스 전체 고수위여서 라이브러리 자체의 메모리 사용량으로 환산할 수 없다. 제품 회귀는 MCP 의존성이 설치된 Python 3.14.7에서도 확인했다.

## 개인 경험 회수와 근거

확인한 경험 9개, 관련 문항 10개, 무관 문항 5개를 사용했다. 이름 끝의 ‘로’가 조사가 될 수 있는 프로젝트 두 개와 공고 제목의 일반 단어가 겹치는 경험을 포함했다. 같은 질문의 첫 경험과 첫 근거 필드를 비교했다. 전부 개발용 합성 자료이며 팀원 보관 평가 자료는 사용하지 않았다. 공개 v0.3.1은 제품 커밋 `13a8d814a75d58b34c5c038f580eb86c543a6747`, 중간 체크포인트는 `e34817c3bf9ff0de6a6d5b0d4de63631e37fece2`에서 읽었다.

| 검색과 초안 방식 | 첫 경험 일치 | 경험 및 첫 근거 모두 일치 | 무관 문항에서 경험을 반환 | 질의 중앙값 | 프로세스 최대 RSS |
|---|---:|---:|---:|---:|---:|
| 공개 v0.3.1 | 2/10 | 0/10 | 5/5 | 45.1 μs | 29.0 MiB |
| 중간 체크포인트 | 8/10 | 8/10 | 5/5 | 88.5 μs | 29.3 MiB |
| 현재 개발 코드 | 10/10 | 10/10 | 0/5 | 85.6 μs | 27.8 MiB |
| SQLite FTS5 trigram과 현재 초안기 | 10/10 | 10/10 | 0/5 | 47.5 μs | 28.1 MiB |

FTS5는 확인한 경험의 임시 인덱스를 한 번 만들고 질문의 3문자 조각으로 조회했다. 표의 질의 시간은 인덱스 생성 후에 측정했다. 9행의 생성에는 2.71 ms가 들었다. 현재 요청은 보통 한 문항을 처리한다. 정확도 이득을 확인하지 못한 현 단계에서 매번 인덱스를 만들거나 개인 경험의 검색용 사본을 유지할 근거가 부족하다. 제품에는 한국어 조사와 같은 형태의 프로젝트명을 구별하고, 문항에 별도 주제가 있으면 공고 제목만 겹치는 경험을 제외하는 수정만 반영했다. 포괄적인 소개 문항과 문항을 지정하지 않은 조회에서는 공고 제목을 이용할 수 있다. [합성 자료](cases.json), [공개 알파](alpha.json), [체크포인트](checkpoint.json), [현재 코드](current.json), [FTS5](sqlite.json)

사용자 확인 사실 3문장과 숫자 변경, 부정 추가, 주체 생략, 확인되지 않은 바꿔 쓰기를 포함한 6문장을 검토했다. 공개 알파와 현재 코드는 확인 문장 3/3을 받아들이고 나머지 6개를 모두 검토 대상으로 남겼다. 현재 코드는 수치가 달라진 두 문장에서 원래 필드의 출처 ID를 2/2 제시했다. `difflib.SequenceMatcher` 점수 0.90 이상을 사실 확인 기준으로 쓴 비교군은 확인 문장 3개와 함께 검토 대상 문장 4개도 받아들였다. 편집 거리 점수를 사실 승인에 쓰지 않는다. `im-poet`을 사용한 실제 모델의 윤문 품질은 이번 실험에서 측정하지 않았다. [주장별 결과](difflib.json)

## 일정과 조합

마감 전에 순서가 정해진 작업을 나누지 않고 배치하는 문제를 15분 단위로 생성했다. 독립 비교기로 SQLite 재귀 CTE가 가능한 모든 시작 시각을 열거하고, 뒤 작업부터 가장 늦은 해를 골랐다. 계획 가능 41건, 불가능 55건에서 기존 CHIRON의 판정과 배치 시각이 96/96 일치했다. CHIRON 중앙값은 8.85 μs, SQL 비교기는 입력 행을 채우는 시간을 포함해 14.48 μs였다. 작업 1~4개와 구간 1~3개, 총 12칸의 검증이다. 다중 자원이나 촘촘한 의존 관계에 대한 최적성을 측정한 결과로 확대할 수 없다. M12의 소수 공고 조합에는 비용 없는 기존 열거를 유지한다. 신청 및 수혜 조건이 다른 금액은 최적화기에 하나의 값으로 제공할 수 없다. [일정 실험](planning.py), [결과](planning.json), [장학 조합](../../../docs/modules/financial-combinations.md)

시간 문자열 9개에서 `dateutil.parser.isoparse`와 CHIRON이 사용하는 Python 시간 파서에 같은 오프셋 요구 조건을 적용했다. 결과가 7개 일치했다. dateutil은 24시 표기를 다음 날로 옮겼고 초 단위 시차를 거절했다. 패널 전체 중앙값은 현재 CHIRON 7.42 μs, dateutil 38.08 μs였다. 기존 입력 계약과 처리 시간이 바뀌어 이 경로에서는 도입을 보류한다. [dateutil 결과](dateutil.json)

## 오픈소스 후보의 출처와 적용 조건

| 후보 | 고정한 버전 및 기능 | 사용 조건과 적용 판단 |
|---|---|---|
| im-poet | 0.8.2.3, 2026-12-01 커밋 `8a4059164c9750c55cdde4848d67f71640e7bec7`. 한국어 편집 과정에서 역할과 경험의 표현을 보존하도록 지침을 제공한다. 본문 SHA-256 `7f146a90eccfd1084e498a41c2b1b93e5691e5ef531cc3c7c793b95eee633fe6`. 로컬 파일 지문 26/26 일치. | MIT, 로컬 배치 320,638바이트. 모델 가중치와 학습 데이터가 없는 호스트용 지침이다. 실행 시간, 모델별 응답, 교정 후 사실 보존율과 OS별 실제 설치는 미측정이다. 사용자 자료를 호스트에 줄 때는 기존 권한 경계와 문장별 재검토가 필요하다. 제품 자동 활성화는 보류한다. [공식 소스](https://github.com/jhchoi0309/im-poet/tree/8a4059164c9750c55cdde4848d67f71640e7bec7) |
| SQLite FTS5 및 재귀 CTE | 시험 바이너리 SQLite 3.53.1, Fossil 지문은 sqlite.json에 기록했다. trigram은 겹치는 3문자 조각, rank는 FTS5 순위 함수를 사용한다. SQL 열거는 일정의 독립 비교기에 썼다. | 퍼블릭 도메인, 모델 없음. 실험의 추가 다운로드 0바이트. FTS5는 Python 버전과 따로 SQLite 빌드 옵션에 의존한다. Mac M1의 실측 외 Windows와 Linux 실행은 미검증이다. 기존 경험 선택기와 일정 함수로 바로 복귀할 수 있다. [FTS5](https://sqlite.org/fts5.html), [시험 릴리스](https://sqlite.org/releaselog/3_53_1.html), [알려진 취약점](https://sqlite.org/cves.html) |
| CPython difflib | 3.12.16 표준 라이브러리 `SequenceMatcher`, 재귀적으로 연속 일치 구간을 찾는 문자열 유사도. 사용 파일 SHA-256은 difflib.json에 있다. | Python 라이선스, Windows, macOS, Linux용 표준 라이브러리, 모델 및 별도 다운로드 없음. 숫자, 부정, 주체를 바꾼 문장에 취약하여 사실 승인기로 사용하지 않는다. [공식 설명](https://docs.python.org/3/library/difflib.html), [라이선스](https://docs.python.org/3/license.html) |
| RapidFuzz | 3.14.7, PyPI 빌드 커밋 `9eda587d993b86f04ba2433d4e07ddcb1a2b851a`. C++ 기반 편집 거리와 유사 문자열 검색. | MIT, Python 3.11 이상, 플랫폼별 바이너리와 선택적인 NumPy, 모델 없음. CPython 3.12 Mac arm64 wheel 1.3 MB, SHA-256 `6de3112f10d4e08927da47b97f2548fa5675f6a7c9e4b3b384e88478ba939480`. Windows, macOS, Linux 3.12~3.14 배포 파일은 PyPI에서 확인할 수 있다. 이 장비에는 검증할 배포물이 없어 시간과 메모리는 미측정이다. difflib 결과를 RapidFuzz 결과로 간주하지 않는다. 검토용 후보 검색과 사실 확인은 별도 기능이다. [공식 배포물](https://pypi.org/project/RapidFuzz/3.14.7/), [소스](https://github.com/rapidfuzz/RapidFuzz/tree/9eda587d993b86f04ba2433d4e07ddcb1a2b851a) |
| python-dateutil | 4.0.0, PyPI 빌드 커밋 `a78cbd81d5d03b5f126eb36edb92bca78972c804`. 로컬 isoparser 파일 Git blob `3f3d597b8bd9287d3aab6e8e526ea732717e338e`가 공식 소스와 일치했다. | BSD-3-Clause, Python 3.11 이상, tzdata 의존. 순수 Python 공통 wheel 92.9 kB, SHA-256 `a5e246f79eb80475e691bf93862cead98decd8a498cf53ba0516fcdc0f50dc1c`. 모델 없음. Mac arm64에서 시험했고 VCS 소스와 PyPI 발행 증명을 확인했다. 외부 파서를 제거하면 기존 timestamp 처리 경로가 그대로 동작한다. [배포 및 발행 증명](https://pypi.org/project/python-dateutil/4.0.0/), [소스](https://github.com/dateutil/dateutil/tree/a78cbd81d5d03b5f126eb36edb92bca78972c804) |
| Google OR-Tools | 안정판 9.15.6755, 태그 v9.15의 커밋 `551ad10d94835c99e5e1e684500d3db398c0e345`. CP-SAT로 선후 관계, 자원, 시간 구간을 모델링한다. 10.0.0rc1은 시험판이다. | Apache-2.0, absl-py, NumPy, pandas, protobuf, immutabledict 의존. 모델 없음. Windows, macOS, Linux용 Python wheel이 있으며 M1 CPython 3.12는 21.9 MB, SHA-256 `1e16686c2b457fa6242c474ab890ee1712347ab53678e0d2fab307ae03e97a4b`. 이 장비에서 해당 wheel을 실행하지 않아 성능과 RSS는 미측정이다. 현재 한 사람의 순차 일정과 2~5개 공고 조합에서 이 의존성을 도입할 이득은 확인하지 못했다. [공식 일정 모델](https://developers.google.com/optimization/scheduling/job_shop), [배포 파일](https://pypi.org/project/ortools/9.15.6755/), [소스](https://github.com/google/or-tools/tree/551ad10d94835c99e5e1e684500d3db398c0e345) |

공식 저장소의 공개 상태, 배포 버전과 이용 조건은 2026-12-02에 확인했다. PyPA advisory-database 저장소에서 python-dateutil, rapidfuzz, ortools 키워드 결과는 각각 0개였다. 일부 실시간 권고 API와 직접 패키지 다운로드는 이 환경의 접근 제약으로 확인할 수 없었다. 이 검색만으로 CVE 부재나 전이 의존성의 안전성을 확정할 수 없다. 설치나 배포를 승인할 때에는 당시 바이너리의 전체 잠금 내역과 권고를 다시 조회해야 한다. 외부 저장소 설치 스크립트 또는 지원서 윤문 스킬은 이 실험에서 실행하지 않았다.

## 재현

`src` 인자는 비교할 checkout의 소스 디렉터리다. 공개 태그 및 체크포인트를 각각 별도 경로에 펼쳐서 같은 스크립트, 입력, Python 실행 파일로 실행한다. `dateutil` 비교군은 검토한 4.0.0이 있는 격리 검증 환경에서 실행한다. 저장된 속도와 RSS는 재실행 때 달라질 수 있다.

```sh
python -I -B verification/prebuilder-oss/personal/compare.py src chiron
python -I -B verification/prebuilder-oss/personal/compare.py src fts5
python -I -B verification/prebuilder-oss/personal/compare.py src difflib
python -I -B verification/prebuilder-oss/personal/compare.py src dateutil
python -I -B verification/prebuilder-oss/personal/planning.py src
```

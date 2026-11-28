# PROJECT CHIRON 개발 체크포인트

2026년 11월 28일 KST, v0.2.0rc1 개발 브랜치 `develop/v0.2.0-engine`. 출발 커밋은 `27aa957`입니다. 체크포인트 ZIP의 `CHECKPOINT-MANIFEST.json`에서 이번 전체 Git 커밋과 파일별 SHA-256을 확인할 수 있습니다.

## 저장한 결과

- macOS arm64에서 Python 3.14.7과 MCP SDK로 전체 171개 테스트를 실행해 171개 통과했습니다. Python 3.12.16 표준 라이브러리 환경은 168개 통과, 선택 SDK 검사 3개 건너뜀, 실패 0개였습니다.
- 공식 대학 목록 및 상세에서 확보한 112개 공고를 새 DB에서 검색할 수 있습니다. 로컬 `data/rc1/public.sqlite3`에는 기존 106건과 이번 112건을 합친 고유 공고 218건이 있습니다. 이동용 ZIP에는 공개 평가 자료와 재현 코드만 들어 있습니다.
- 예약 수집, 구조 변경 진단, 독립 검증에 성공한 규칙의 자동 교체, 후속 재수집과 롤백을 합성 게시판에서 확인했습니다. [실행 방법](docs/collection-jobs.md)
- 대학 후보 161곳, 실제 공고 제목과 게시일 대조 22개교, 엔진 직접 HTTPS 상세 확인 0개교입니다. 신규 4개교 독립 평가의 검증 통과는 1곳입니다. 마감 판독과 교외 수집 상태의 분모는 [검증 보고서](docs/RELEASE-0.2.0rc1.md)에 있습니다.

## 재개 지점

1. 마지막 린트에서 발견한 `benchmarks/fieldwork/replay.py`의 import 순서(I001)와 `src/chiron/core.py`의 지역 변수 이름(F402)을 정리한 뒤 린트와 테스트를 다시 실행합니다.
2. 최종 커밋의 소스로 고정된 setuptools 84.2.1과 같은 빌드 시각을 사용해 wheel 두 개를 만들고 SHA-256을 대조합니다. `scripts/package_release.py`로 재현 가능한 릴리스 ZIP을 만듭니다.
3. 새 디렉터리에 최종 ZIP을 풀어 매니페스트, `scripts/install.py`, 설치된 CLI, 두 데모, 공개 자료 재생과 평가를 확인합니다. 릴리스 보고서와 배포본 이름을 최종 결과에 맞춥니다.
4. 직접 HTTPS는 robots 조회의 DNS 오류, REST 수신은 로컬 소켓 바인딩 권한으로 미검증입니다. 허용된 네트워크에서 `python scripts/verify_environment.py --source benchmarks/fieldwork/snu/source.json --strict`로 다시 확인합니다.

## 이동 후 바로 실행

```sh
python run_chiron.py demo-collection
python benchmarks/fieldwork/replay.py --data-dir data/public-sample
python run_chiron.py --data-dir data/public-sample search --keyword 장학 --limit 5
python -m unittest discover -s tests -t .
```

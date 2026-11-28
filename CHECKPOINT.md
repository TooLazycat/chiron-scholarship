# PROJECT CHIRON 개발 체크포인트 이력

v0.2.1rc1 소스와 현재 게이트는 [배포 검증 보고서](docs/RELEASE-0.2.1.md)와 [개발 기록](DEVELOPMENT_LOG.md)에서 확인할 수 있습니다. 아래 기록은 v0.2.0 개발 중간 상태입니다.

2026년 11월 28일에 개발을 잠시 멈춘 커밋은 `f522775`입니다. 당시 별도로 전달한 체크포인트 ZIP의 `CHECKPOINT-MANIFEST.json`에 그 시점의 파일별 SHA-256이 있습니다. 이후 완성한 RC의 설치 방법, 최종 테스트 수와 남은 운영 검증은 [릴리스 보고서](docs/RELEASE-0.2.0rc1.md)에 있습니다.

## 당시 저장한 결과

- macOS arm64에서 Python 3.14.7과 MCP SDK로 전체 171개 테스트를 실행해 171개 통과했습니다. Python 3.12.16 표준 라이브러리 환경은 168개 통과, 선택 SDK 검사 3개 건너뜀, 실패 0개였습니다.
- 공식 대학 목록 및 상세에서 확보한 112개 공고를 새 DB에서 검색할 수 있습니다. 로컬 `data/rc1/public.sqlite3`에는 기존 106건과 이번 112건을 합친 고유 공고 218건이 있습니다. 이동용 ZIP에는 공개 평가 자료와 재현 코드만 들어 있습니다.
- 예약 수집, 구조 변경 진단, 독립 검증에 성공한 규칙의 자동 교체, 후속 재수집과 롤백을 합성 게시판에서 확인했습니다. [실행 방법](docs/collection-jobs.md)
- 대학 후보 161곳, 실제 공고 제목과 게시일 대조 22개교, 엔진 직접 HTTPS 상세 확인 0개교입니다. 신규 4개교 독립 평가의 검증 통과는 1곳입니다. 마감 판독과 교외 수집 상태의 분모는 [검증 보고서](docs/RELEASE-0.2.0rc1.md)에 있습니다.

## 재개 후 처리한 항목

린트 2건을 수정하고 ZIP 검증기를 추가했습니다. 두 독립 빌드와 새 가상환경의 설치를 확인했습니다. 최종 ZIP의 공개 표본으로 218건을 재현합니다. 직접 HTTPS와 REST 소켓은 운영 검증 대상으로 남아 있습니다.

## 이동 후 바로 실행

```sh
python run_chiron.py demo-collection
python benchmarks/fieldwork/replay.py --include-legacy --data-dir data/public-sample
python run_chiron.py --data-dir data/public-sample search --keyword 장학 --limit 5
python -m unittest discover -s tests -t .
```

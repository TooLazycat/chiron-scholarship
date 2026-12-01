# PROJECT CHIRON 개발 체크포인트 이력

현재 설치 통합은 [v0.3.0rc2 릴리스](docs/RELEASE-0.3.0rc2.md)와 [설치 절차](docs/AGENT-INSTALL.md)에서 이어갑니다. 이전 v0.3.0rc1의 제품 커밋은 `6ac0df6`, 검증 기록 커밋은 `fa735cc`입니다. [rc1 원본](verification/v030rc1/README.md)

v0.2.2rc2 실장비 검증의 고정 소스는 `0c9a6a15eb250beec8d815efc9e9e1ddac21fd3b`입니다. GitHub의 개발 이력에는 이 커밋과 그 뒤의 문서 및 시험 기록이 함께 있습니다. 장비 결과를 비교할 때는 이 커밋과 ZIP의 SHA-256을 맞추세요. [키트 해시와 M1 측정](verification/rc2/README.md), [Windows 데스크톱의 다음 시험](docs/DEVICE-VERIFICATION.md)

v0.2.2rc2의 재개 지점은 [v0.2.2rc2 검증 보고서](docs/RELEASE-0.2.2rc2.md)와 [재현 명령](ONBOARDING.md)입니다. v0.2.1rc1의 기준 커밋은 `1540673`입니다. 아래 내용은 v0.2.0의 개발 이력입니다. [이전 기준 실측](benchmarks/operational/BASELINE.md)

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

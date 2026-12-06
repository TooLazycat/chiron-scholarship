# 2026년 12월 6일 자격 검증 인수인계

공고의 자격 근거를 검토할 범위가 넓어졌다. 다음 작업은 본문과 첨부에서 같은 신청자에게 적용되는 조건, 대안과 예외를 묶는 일이다. 기본 정책의 판정은 출처 계열을 나눈 튜닝 260쌍에서 그대로였다.

## 시작점과 재현

| 대상 | 식별자 |
| --- | --- |
| 시작 main | `00b2822cbf606b69bf26512d8897e0136d76e9c3` |
| 기준선과 비교 규약 | `2d78093f9e4ade8c3f9294de3db4850a01056074` |
| 첫 구현 | `d06d859873cf4912199cb1de727e594f162d5616` |
| 보강한 제품 | `cd41fb656b36c6058b94fc99c13a959a6ca04ac9` |
| 제품 트리 | `9ae7a7d608fe888be632e214b5a37a577692dae8` |
| 검증 브랜치 | `fix/document-review-and-qualification-time` |

이 문서와 최종 영수증을 담은 커밋은 위 제품 직후에 놓인다. [해당 브랜치의 PR 기록](https://github.com/jhchoi0309/Project-CHIRON/pulls?q=is%3Apr+head%3Afix%2Fdocument-review-and-qualification-time)에서 검증 커밋과 병합 커밋을 구분한다. 병합 부모는 시작 main과 검증 커밋 순서이고 병합 트리는 검증 커밋과 같아야 한다. 후속 개발은 최신 `main`에서 시작한다.

저장소 루트에서 개발 의존성이 설치된 환경과 깨끗한 검증 브랜치를 사용한다. 아래 첫 명령은 검증 커밋에서 실행한다. 전체 판정, 절 탐색, 설치 검증은 각 문서에 적힌 제품과 등록 지문을 사용한다.

```sh
python scripts/integration_gate.py check --base 00b2822cbf606b69bf26512d8897e0136d76e9c3 --ruff "$(command -v ruff)" --receipt ../gate-1206.json
PYTHONPATH=src python -m unittest tests.test_document_review tests.test_research_tuning tests.test_qualification_snapshot tests.test_qualification_records tests.test_research_rejection_proof tests.test_scoped_necessity
python verification/scoped-eligibility/controls/run_controls.py > ../controls-1206.json
cmp ../controls-1206.json verification/generalization-1206/time/final.json
```

[세 판본의 비교](../../verification/generalization-1206/README.md), [본문 주석 및 실행 명령](../../verification/generalization-1206/sections/README.md), [튜닝 재등록과 채점](../../verification/generalization-1206/final/README.md), [설치와 복원](../../verification/generalization-1206/qa/README.md)

## 구현과 판정 한계

CHIRON은 공고의 공식 근거를 로컬 자격 기록과 대조해 사용자가 지원을 결정하고 준비하도록 돕는다. M04와 M05는 보존한 본문에서 표제, 표, 목록과 주변 문장을 찾는다. M07의 검토 결과는 항상 부분 상태다. M08과 M09는 판정 시점에 알 수 있는 자격만 사용하며 철회한 증거를 되살리지 않는다. M17은 검토 후보와 확정한 조건을 따로 센다. 외부 모델, 개인 프로필 전송과 추가 쓰기 권한은 필요하지 않다.

- **개발 튜닝 v2**. 대표 자격 문장은 10/20에서 17/20, 읽기 전용 검토 가능은 2/20에서 19/20이다. 범위 밖의 행을 고른 공고도 3건에서 7건으로 늘었다. 14건에 첨부 누락이 있고 1건은 상세 공고의 신원을 확인하지 못했다. 조건 재현율 0/102, 완전 트리 일치 0/20, 기본 정답 104/260, 국소 증명 102/260이다. 적격과 조건부 정답이 없다.
- **합성 통제**. 미래에 저장한 학적으로 잘못 거절한 사례가 1/11에서 0/11로 줄었다. 기준일이 없는 자격으로 거절하던 실험 정책도 유보해 양성 통제는 1/2에서 0/2로 낮아졌다. `publisher_proof`와 `scoped_necessity`는 계속 끈다. 시각 없는 일반 프로필이나 과거 진행 정보 전체를 복원하지 못한다.
- **과거 기록**. 공식 개발 10건은 44/70, 유보 65/70, 조건 정밀도 27/32와 재현율 27/37, 완전 트리 0/10, 만료 8/10, 모델 제안 승인 0/5다. 과거 독립 20건의 74/140과 1/73은 보관자 보고다. [팀원 연구의 641/700과 601/660](../../verification/generalization-1206/teammate.md)은 별도 실험이다. 원문 복원, 합성 프로필과 정답 구성의 제약이 있다.

## 다음 순서와 담당

1. 오너는 Core, 클라이언트, 배포와 Builder를 맡는다. 같은 공고의 첨부 원본과 정정 전후 판본을 확보하고 지원자 유형별로 조건의 연결을 검증한다. 같은 목록이라는 이유만으로 필수 AND를 만들거나 예외가 없다고 가정하지 않는다.
2. 팀원은 공고 수집, 정답 관리와 검수, 프롬프트 연구, 독립 채점을 맡는다. 먼저 [이슈 #31](https://github.com/jhchoi0309/Project-CHIRON/issues/31)에서 `chiron.readiness-contract/2-draft.1`의 SHA-256 `7825a6af1b6671adcc7795bc7e34c4e54fdf35d57b5fdc850d7158fe7e02b1ab`에 동의하거나 수정 의견을 남긴다. 아직 합의 전이다. 동일 모듈과 규약을 양측이 동시에 수정하지 않는다.
3. 기존 독립 100건은 팀원이 이미 채점했고 일부 결과가 개발에 쓰였다. 다음 미사용 평가에는 새 출처 계열과 적격, 부적격, 실행 가능한 조건부, 유보와 충돌 사례가 필요하다. 추천을 요구한다는 사실만으로 조건부로 판정하지 않는다. 오너는 제품과 트리, 자료와 첨부 지문, 시각과 프로필 매핑, 정책, 프롬프트와 모델, 채점 규약과 코드를 고정한다. 예측 지문을 남긴 뒤 보관자만 별도로 채점하고 집계를 공유한다. 개발자는 독립 정답을 열지 않는다.

공개판은 v0.4.0이며 별도 보존한 v0.4.1rc2는 `f0e4316`에서 만들어졌다. 이번 `0.4.2.dev0`은 검증용이다. 팀원 동의 전 [PR #21](https://github.com/jhchoi0309/Project-CHIRON/pull/21)을 합치지 않는다. 공모전 동결본, 배포, 태그와 브랜치를 변경하거나 추가 비용을 발생시키지 않는다. [이전 인계](2026-12-05-2200-KST.md)

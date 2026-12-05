# 실제 개발 공고 10건의 전후 비교

2026년 12월 5일 기준 main `fb38557`과 후보 제품 `8080f3b`을 별도 체크아웃에서 비교했다. 같은 공개 개발 공고 10건, 합성 프로필 7개, 공식 본문, 채점기와 판정 시각(2026년 12월 4일 0시, 한국 시각)을 사용했다. 기준 실행은 이전 검증 제품 `01f8587`의 70개 예측 및 추출 기록 지문 `962782072301ef507b5706d72a9e4ad582adbe3f586318d090d361d539fa8d5c`를 재현했다.

| 지표 | 기준 | 후보 |
| --- | ---: | ---: |
| 마감된 공고를 마감으로 판정 | 3/10 | 8/10 |
| 검증 상태인 마감일이 팀 정답의 한국 날짜와 일치 | 3/10 | 8/10 |
| 검증 상태인 마감 시각이 팀 정답의 절대시각과 일치 | 1/6 | 3/6 |
| 조건식 반환 | 9/10 | 10/10 |
| 정형 조건의 값과 논리 경로 일치 | 22/37 | 27/37 |
| 자유 서술 조건을 포함한 값과 논리 경로 일치 | 25/67 | 31/67 |
| 전체 자격 판정 일치 | 44/70 | 44/70 |
| 자격 판정 유보 | 65/70 | 65/70 |
| 부적격 정답 중 부적격 판정 | 5/31 | 5/31 |
| 적격 이외 정답에서 잘못된 적격 확정 | 0/70 | 0/70 |
| 부적격 이외 정답에서 잘못된 부적격 확정 | 0/39 | 0/39 |
| 적격 재현율 | 측정 불가(정답 0건) | 측정 불가(정답 0건) |
| 기존 합성 반례 판정 일치 | 30/30 | 30/30 |

마감일은 날짜만 확인한 경우에도 점수를 준다. 정확한 시각은 정답에 시간대와 시각이 명시된 6건으로 분모를 고정했다. 한양대는 원문에 ‘12시’라고만 적혀 있어 날짜만 확정했고, 시각 일치 점수는 받지 못했다. MSU 원문의 ‘오전 12:00’은 한국 시각 자정으로 처리했다. 팀 정답에는 해당 건의 날짜만 있어 시각 지표에서 제외했다. 인천대와 충남대의 월·일 및 오전 시각을 제품이 연도가 확정된 마감으로 연결하지 못해 2건의 접수 상태는 미상으로 남았다. 이 표본은 모두 이미 마감된 공고여서 모집 중인 공고를 마감으로 잘못 분류하는 비율은 측정할 수 없다. [기준 마감 비교](before-deadlines.json) · [후보 마감 비교](after-deadlines.json) · [공고별 원문 위치와 시각 정밀도](../temporal/after.json)

새로 일치한 정형 조건은 한림대 1개, MSU 2개, 인하대 2개다. 원문에서 입증 가능한 일부 조건이 추가됐지만 이들 공고에서 7개 프로필의 최종 판정은 모두 이전과 같았다. 최종 준비 상태도 추가 확인 65건과 지원 불가 5건이었으며 기존 M08 판정과 불일치한 사례는 없었다. [자격조건별 원인과 남은 불일치](../eligibility.md) · [기준 판정](before.json) · [후보 판정](after.json) · [기준 준비 상태](before-readiness.json) · [후보 준비 상태](after-readiness.json)

동결 평가기가 과거 모델 응답에 대응시킨 후보 요청 지문은 `785bb1b71d671b464f0bd5b6851d56aa7f0a0c33d431a7d11858c286f3d66eab`이다. 기존 녹화 시점과 요청이 달라 재생 건수는 0건이다. 새 요청에 실제 모델이 응답한 별도 실험은 [하이브리드 검증](../hybrid/README.md)에 기록했다.

개발 10건에는 조건부 준비 상태의 독립 정답이 없어 조건부 정밀도와 재현율을 측정할 수 없다. 신규 독립판의 사례 작성은 정답 관리자가 [준비 상태 채점 규약 초안](contract.md)에 동의한 후 시작한다.

## 실행하기

저장소 루트에서 아래 명령을 실행한다. `git fetch`는 로컬에 팀원 공개 개발 자료의 Git 객체가 없을 때만 필요하다. 실행기는 공고별 결과를 임시 디렉터리에 기록하며 저장된 평가 파일과 비교할 수 있다. [평가 자료와 채점기 지문](../../copilot-040/real-eligibility/necessary-study/registration.json)

```bash
git fetch https://github.com/TooLazycat/chiron-scholarship.git 5ca95c1548d5e4cb5c5f9648c507515739da7884
evaluation_dir=$(mktemp -d)
for product in fb3855776048164e13f306d82de928c21c8f43c7 8080f3ba08f8e21950be061bfe02b0cfc6690fdd
do
    python verification/persistent-eligibility/measure_development.py --candidate "$product" --workdir "$evaluation_dir/engines" --output "$evaluation_dir/$product.json"
    python verification/persistent-eligibility/observe_readiness.py --candidate "$product" --workdir "$evaluation_dir/engines" --output "$evaluation_dir/$product-readiness.json"
    python verification/readiness-041/development/score_deadlines.py --candidate "$product" --workdir "$evaluation_dir/engines" --output "$evaluation_dir/$product-deadlines.json"
done
```

# 팀원 214/260 재현과 게시판 정보의 영향

2026년 12월 6일 팀원 [공개 연구](https://github.com/TooLazycat/chiron-scholarship/tree/7f10ee62a5ddc52635d38d54d3d82a2caea0257d/benchmarks/scholarship/full-document-review)의 저장 응답 40개를 재생했다. 신규 모델 호출은 0회다. 튜닝 v2 공고 20건과 합성 프로필 13개의 예측을 먼저 저장하고 지문을 계산한 뒤 승인된 튜닝 정답만 대조했다. 두 응답을 묶은 지문 20건, 엔진 판정, 최종 판정, 사유와 공개 집계가 모두 일치했다. [원본 57개 파일의 Git 객체와 SHA-256, 재생 결과](audit.json)

| 경로 | 정답 | 공고별 평균 정확도 | 부적격 재현 | 유보 | 오탈락 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 기존 엔진 | 104/260 | 40.00% | 2/158 | 258/260 | 0/102 |
| 엔진과 저장 응답, 검증 시 게시판 정보 제외 | 129/260 | 49.62% | 27/158 | 233/260 | 0/102 |
| 엔진과 저장 응답, 게시판 정보 포함 | 214/260 | 82.31% | 112/158 | 148/260 | 0/102 |

검증 시 게시판 정보를 제거하면 9개 공고의 85쌍이 부적격에서 유보로 바뀐다. 110쌍 개선 중 85쌍이 해당 입력에 의존했다. 이미 생성된 응답은 고정했으므로 이 실험에서 확인한 것은 검증 때의 입력 효과다. 세 경로 모두 잘못된 적격은 0/260이고 미출력은 없다. 적격과 조건부 정답이 없어 그 재현율은 측정할 수 없다.

## 판정 계약과 반례

- 기존 엔진의 확정 판정을 유지하고 나머지 쌍에서 저장 응답 A와 B를 대조한다. 기본 실행에서는 적격과 조건부 출력을 끈다. 원문과 제목 외에 도메인별 게시 기관을 적은 `posted-on-tuning-v2.json`도 인용 출처로 쓴다. 따라서 214/260은 당시의 혼합 판정 점수다. 전체 문서 모델 단독 성능, 새 Core의 정확도나 102개 조건의 검증 재현율로 사용할 수 없다.
- 235/260과 오탈락 8건은 학년 기준을 보강하기 전 팀원의 보고다. 이번에 재현한 결과와 구분한다. 공개 점수 파일에는 `00b2822`와 `source_dirty=true`가 함께 기록됐다. 현행 실행기는 당시 출력에 없던 `allow_conditional` 필드도 쓴다. 과거 작업 디렉터리와 정확한 모델 생성 환경까지 복원됐다는 의미는 없다.
- 합성 반례에서 공고는 전국 모든 대학 재학생을 허용하고 소속 제한이 없다고 명시했다. 푸른대학교 게시판에 올라온 이 공고를 하늘대학교 재학생에게 적용했다. 게시판 문구만 인용한 잘못된 소속 조건 두 벌을 같은 내용으로 넣자 팀원 경로가 지원 불가를 반환했다. 게시판 입력을 빼면 추가 확인이었다. 합성 제안은 모델의 실제 독립 응답이 아니다. 게시 기관을 신청자의 필수 소속으로 쓰려면 본문의 명시적 적용 근거가 필요하다.
- [권리 안내](https://github.com/TooLazycat/chiron-scholarship/blob/7f10ee62a5ddc52635d38d54d3d82a2caea0257d/README.md)에는 전체 프로젝트의 공개 라이선스가 명시되지 않았고 GitHub의 분류도 `NOASSERTION`이다. 팀원 코드, 프롬프트와 저장 응답의 재배포 허가는 확인되지 않았다. 이 폴더에는 지문과 측정 결과만 남겼다.

## 재현

기존 `00b2822`의 별도 사본에서 팀원 커밋 `7f10ee62a5ddc52635d38d54d3d82a2caea0257d`의 `src/chiron/collectors/extraction.py`, `src/chiron/full_document_review.py`, `scripts/research_full_review.py`를 대조했다. 세 파일을 적용한 격리 사본의 `src`와 `scripts` 트리가 팀원 커밋과 같음을 확인했다. 아래 명령은 해당 사본의 루트에서 실행한다. `P`는 허용된 튜닝 v2의 `packet`, `F`는 같은 커밋의 `full-document-review`, `OUT`은 빈 출력 폴더로 지정한다. 독립 자료는 필요 없다.

```sh
TEAM_ROOT="$(pwd)"
M=93f1c160a3830c2f1ab28642fcdcb686af23d1691b07b82fd974abf1daf0c7ba
replay() {
  python -I -B "$TEAM_ROOT/scripts/research_full_review.py" --partition tuning \
    --manifest "$P/manifest.json" --manifest-sha256 "$M" \
    --inputs "$P/inputs.json" --profiles "$P/profiles.json" \
    --responses "$F/responses-tuning-v2" "$@"
}
replay --posted-on "$F/posted-on-tuning-v2.json" --output "$OUT/posted.json"
replay --output "$OUT/plain.json"
shasum -a 256 "$OUT/posted.json" "$OUT/plain.json"
```

`records`의 공고별 프로필 키를 튜닝 정답과 일치시킨 뒤 `engine`과 `decisions`를 정답의 `decisions`와 각각 대조했다. 20개 공고마다 정확히 13쌍을 요구했다. 각 공고의 분모가 같아 공고별 평균 정확도와 전체 정확도가 일치한다.

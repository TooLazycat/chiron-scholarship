# CHIRON v0.3.3 개발 이력 복원

세 번들의 원본 커밋과 부모 관계를 그대로 보존한다. 최신 번들로 v0.3.2 제품 커밋 `7a23d3e`, 검증 커밋 `951d887`, 초기 v0.3.3 체크포인트 `4a309ec`, 제품 검증 `0310085`, 내부 문서 갱신 `94fcca7`까지 복원할 수 있다.

| 번들 | 용도 | 크기(바이트) |
| --- | --- | ---: |
| [CHIRON-v0.3.3-4a309ec.bundle](CHIRON-v0.3.3-4a309ec.bundle) | 최초 인계본과 당시 브랜치 | 5,091,857 |
| [CHIRON-v0.3.3-0310085.bundle](CHIRON-v0.3.3-0310085.bundle) | 제품과 검증 기록 | 5,545,405 |
| [CHIRON-v0.3.3-94fcca7.bundle](CHIRON-v0.3.3-94fcca7.bundle) | 최신 전체 이력과 내부 문서 | 5,550,311 |

## 복원

일반 개발은 GitHub의 `main`에서 시작한다. 커밋 단위로 이전 제품을 재현하려면 `main`을 복제한 저장소의 `checkpoints/v0.3.3/`에서 다음 명령을 실행한다. 세 번들과 [SHA256SUMS.txt](SHA256SUMS.txt)를 같은 디렉터리에 내려받아도 된다. `develop/033-recovery-advancement`는 최신 번들 안에 보존한 브랜치 이름이다.

```sh
shasum -a 256 -c SHA256SUMS.txt
git clone --branch develop/033-recovery-advancement ./CHIRON-v0.3.3-94fcca7.bundle restored
git -C restored fsck --full --strict
git -C restored rev-parse HEAD 'HEAD^{tree}'
```

최신 원본 커밋은 `94fcca789d37ebda9beafd3ee3572196a7b6e0e5`이며 트리는 `ba5ad2c31a5d4e58ca8aecd5964a6e680a4100b9`이다. GitHub [코드 검토본](https://github.com/jhchoi0309/Project-CHIRON/commit/503ede72ad8ca24e17882e270ed84b881b56dbb6)은 같은 파일 트리를 담고 별도 커밋 ID를 사용한다. [품질 검사 결과](integration-94fcca7.json)와 [독립 저장소 복원 결과](restore-94fcca7.json)에서 검증한 범위를 확인할 수 있다.

## GitHub 병합과 대조 결과

[PR #17](https://github.com/jhchoi0309/Project-CHIRON/pull/17)이 2026년 12월 2일 보존 커밋 `cd2ab7d`를 `main`에 병합했다. 병합 커밋 [`ea25946`](https://github.com/jhchoi0309/Project-CHIRON/commit/ea25946e68e82bb57257cb3e238611a12dd9a7af)의 전체 파일 트리가 `cd2ab7d`와 같다. 개발 브랜치를 정리한 뒤에도 이 디렉터리에서 같은 세 번들을 받을 수 있다.

[병합된 PR #16](https://github.com/jhchoi0309/Project-CHIRON/pull/16)에서 v0.3.2와 v0.3.3의 코드 및 내부 문서 297개 변경 파일을 검토할 수 있다. 원격 PR에서 받은 경로 목록을 로컬 기준 커밋 `9664890`과 `94fcca7` 사이의 전체 변경 파일 목록과 대조했다. 바뀐 Markdown 55개와 구조도 3개는 원격 본문까지 다시 받아 바이트 일치를 확인했다.

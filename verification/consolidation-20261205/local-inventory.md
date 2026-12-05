# 로컬 브랜치와 작업 상태

2026-12-05 20:16 KST 작업공간에서 Git 체크아웃 36개와 이들이 공유하는 Git 저장소 17개를 확인했다. 외부를 포함해 등록된 워크트리는 41개, 실제 접근 가능한 작업트리는 38개다. 브랜치 이름은 36종, 로컬 브랜치 참조는 복제본 포함 52개, 같은 이름과 커밋을 합치면 45개다. 17개 저장소의 Git stash는 모두 비어 있었다. 현재 운영 기준은 원격 main이다.

## 미커밋 작업과 보존 대상

- `develop/033-intelligence` `fd0328e`. 추적 파일 수정 44개, 미추적 38개. benchmarks 1, docs 12, src 19, tests 6, verification 34, 루트 문서 10. 원래 작업트리에서 소유자가 검토한다.
- `develop/application-copilot-040` `30b1371`. 추적 파일 수정 0개, 미추적 14개. .github 1, benchmarks 3, docs 1, src 5, verification 4. 원래 작업트리에서 소유자가 검토한다.

외부 등록 워크트리 중 사라진 경로는 기존 등록 정보만 보존했다. 이력 고유 개수는 Git 커밋 기준이므로, 같은 파일 변경을 다른 SHA로 기록한 경우도 포함한다. 파일 개수와 범주는 공통 조상 이후 브랜치 끝에서 달라진 경로를 합산했다. 파일 내용을 열거나 미커밋 작업을 옮기지 않았다.

## 로컬 브랜치 인벤토리

기준 커밋은 기존 main `f9024f4`와 비교 대상 `ab2197c`다. 포함된 브랜치는 중복 병합할 필요가 없고, 고유 계보와 미커밋 작업은 별도 승인 전 보존한다. 별도 계보 여섯 개의 HEAD 트리를 비교 대상의 모든 조상과 대조했다. `94fcca7`은 통합 이력의 `503ede7`과 전체 파일 트리가 일치한다. 다른 다섯 개는 동일한 전체 트리가 없었다. 20:16에 확인한 로컬 `main`은 `a757a39`, `d4572c2`, `2249c99`에 각각 두 개씩 남아 있었다. 모두 원격 기준 `f9024f4`의 조상이다. 기본 작업 사본은 `a757a39`에서 깨끗했다. 이 사본은 통합을 완료한 뒤 fast-forward로 동기화할 대상으로 두고, 보관용 복제본은 그때의 이력을 유지한다. 아래 목록은 통합 전 시점의 기록이다.

| 브랜치 | HEAD | 복제본 수 | 기존 main 밖 커밋 | 비교 대상 밖 커밋 | 계보 | 공통 조상 대비 고유 변경 |
| --- | --- | ---: | ---: | ---: | --- | --- |
| `archive/v041-final-f5f2bb2` | `f5f2bb2` | 1 | 0 | 0 | 포함 | 없음 |
| `archive/v041-prior-491e5d5` | `491e5d5` | 1 | 0 | 0 | 포함 | 없음 |
| `bemyagent-v040-candidate` | `1b3b231` | 1 | 0 | 0 | 포함 | 없음 |
| `checkpoint/local-040-before-main-integration` | `1dae9a5` | 1 | 2 | 2 | 별도 계보 | 95개 (평가와 검증 36, 문서 35, 제품 12, 기타 8, 스크립트 3, 워크플로 1) |
| `develop/032-engine-validation` | `951d887` | 2 | 4 | 4 | 별도 계보 | 120개 (평가와 검증 63, 제품 25, 문서 23, 기타 9) |
| `develop/033-continuation-snapshot` | `4a309ec` | 1 | 12 | 12 | 별도 계보 | 213개 (평가와 검증 134, 제품 41, 문서 28, 기타 9, 스크립트 1) |
| `develop/033-intelligence` | `fd0328e` | 1 | 7 | 7 | 별도 계보 | 148개 (평가와 검증 86, 제품 28, 문서 24, 기타 9, 스크립트 1) |
| `develop/033-recovery-advancement` | `94fcca7` | 1 | 46 | 46 | 별도 계보 | 297개 (평가와 검증 212, 제품 41, 문서 29, 기타 9, 스크립트 6) |
| `develop/040-workflow-intelligence` | `32b8057` | 1 | 0 | 0 | 포함 | 없음 |
| `develop/adaptive-eligibility` | `9b1715a` | 1 | 0 | 0 | 포함 | 없음 |
| `develop/application-copilot-040` | `30b1371` | 1 | 0 | 0 | 포함 | 없음 |
| `develop/be-my-agent-v040` | `c6d3681` | 1 | 0 | 0 | 포함 | 없음 |
| `develop/core-intelligence` | `fa735cc` | 1 | 0 | 0 | 포함 | 없음 |
| `develop/document-grounded-reasoning` | `fbd2f84` | 1 | 0 | 0 | 포함 | 없음 |
| `develop/eligibility-recommendation` | `2981e21` | 1 | 0 | 0 | 포함 | 없음 |
| `develop/persistent-eligibility-profile` | `a2a56db` | 1 | 0 | 0 | 포함 | 없음 |
| `develop/post-rc3-intelligence` | `1e36bf7` | 1 | 0 | 0 | 포함 | 없음 |
| `develop/prebuilder-engines` | `153916f` | 1 | 0 | 0 | 포함 | 없음 |
| `develop/prebuilder-engines` | `eed4511` | 2 | 0 | 0 | 포함 | 없음 |
| `develop/qualification-readiness-validation` | `0e896a5` | 1 | 0 | 0 | 포함 | 없음 |
| `develop/v041-final-validation` | `f5f2bb2` | 1 | 0 | 0 | 포함 | 없음 |
| `integrate/contest-history-dec04` | `61298fe` | 1 | 0 | 0 | 포함 | 없음 |
| `integrate/v0.2.2rc2-docs` | `32e4f15` | 1 | 0 | 0 | 포함 | 없음 |
| `integration/rc4-quality-gate` | `bd45ad9` | 1 | 0 | 0 | 포함 | 없음 |
| `integration/universal-agent-install-rc2` | `cfebef6` | 1 | 0 | 0 | 포함 | 없음 |
| `main` | `2249c99` | 2 | 0 | 0 | 포함 | 없음 |
| `main` | `a757a39` | 2 | 0 | 0 | 포함 | 없음 |
| `main` | `d4572c2` | 2 | 0 | 0 | 포함 | 없음 |
| `recovery/v041rc1-verified-20261205` | `cb2eaf9` | 1 | 0 | 0 | 포함 | 없음 |
| `release/040-public-alpha-final` | `77006cb` | 1 | 0 | 0 | 포함 | 없음 |
| `release/040-publication` | `8a70488` | 1 | 0 | 0 | 포함 | 없음 |
| `release/041-final-distribution` | `ed22e42` | 2 | 0 | 0 | 포함 | 없음 |
| `release/041-final-distribution` | `f0e4316` | 1 | 0 | 0 | 포함 | 없음 |
| `release/public-alpha-031` | `3208f4c` | 1 | 0 | 0 | 포함 | 없음 |
| `research/eligibility-generalization-20261205` | `14062c5` | 1 | 2 | 0 | 포함 | 없음 |
| `research/eligibility-generalization-20261205` | `793a3b6` | 1 | 1 | 0 | 포함 | 없음 |
| `research/eligibility-generalization-20261205` | `ab2197c` | 2 | 9 | 0 | 포함 | 없음 |
| `research/eligibility-generalization-20261205` | `c1635ee` | 1 | 8 | 0 | 포함 | 없음 |
| `research/eligibility-generalization-20261205` | `de629d8` | 1 | 4 | 0 | 포함 | 없음 |
| `research/eligibility-generalization-20261205` | `ed086ba` | 1 | 3 | 0 | 포함 | 없음 |
| `research/team21-snapshot` | `5ca95c1` | 1 | 9 | 9 | 별도 계보 | 17개 (평가와 검증 13, 제품 3, 기타 1) |
| `validation/rc6-frozen` | `e6e45ec` | 1 | 0 | 0 | 포함 | 없음 |
| `verification/public-alpha-031` | `2353d1b` | 1 | 0 | 0 | 포함 | 없음 |
| `verify/v0.2.2rc1-native-20261129` | `dd1b22e` | 1 | 0 | 0 | 포함 | 없음 |
| `verify/v0.2.2rc2-collection` | `6a8e0ba` | 1 | 0 | 0 | 포함 | 없음 |

## 등록 워크트리

| 식별자 | HEAD | 브랜치 | 변경 상태 |
| --- | --- | --- | --- |
| 작업공간 01 | `eed4511` | `develop/prebuilder-engines` | 깨끗함 |
| 작업공간 02 | `951d887` | `develop/032-engine-validation` | 깨끗함 |
| 작업공간 03 | `fd0328e` | `develop/033-intelligence` | 추적 수정 44, 미추적 38 |
| 작업공간 04 | `30b1371` | `develop/application-copilot-040` | 추적 수정 0, 미추적 14 |
| 작업공간 05 | `c6d3681` | `develop/be-my-agent-v040` | 깨끗함 |
| 작업공간 06 | `1b3b231` | `bemyagent-v040-candidate` | 깨끗함 |
| 작업공간 07 | `77006cb` | `release/040-public-alpha-final` | 깨끗함 |
| 작업공간 08 | `8a70488` | `release/040-publication` | 깨끗함 |
| 작업공간 09 | `32b8057` | `develop/040-workflow-intelligence` | 깨끗함 |
| 작업공간 10 | `f5f2bb2` | `develop/v041-final-validation` | 깨끗함 |
| 작업공간 11 | `0e896a5` | `develop/qualification-readiness-validation` | 깨끗함 |
| 작업공간 12 | `2353d1b` | `verification/public-alpha-031` | 깨끗함 |
| 작업공간 13 | `153916f` | `develop/prebuilder-engines` | 깨끗함 |
| 작업공간 14 | `cfebef6` | `integration/universal-agent-install-rc2` | 깨끗함 |
| 작업공간 15 | `2981e21` | `develop/eligibility-recommendation` | 깨끗함 |
| 작업공간 16 | `61298fe` | `integrate/contest-history-dec04` | 깨끗함 |
| 작업공간 17 | `1e36bf7` | `develop/post-rc3-intelligence` | 깨끗함 |
| 작업공간 18 | `a2a56db` | `develop/persistent-eligibility-profile` | 깨끗함 |
| 작업공간 19 | `32e4f15` | `integrate/v0.2.2rc2-docs` | 깨끗함 |
| 작업공간 20 | `bd45ad9` | `integration/rc4-quality-gate` | 깨끗함 |
| 작업공간 21 | `9b1715a` | `develop/adaptive-eligibility` | 깨끗함 |
| 작업공간 22 | `fbd2f84` | `develop/document-grounded-reasoning` | 깨끗함 |
| 작업공간 23 | `e6e45ec` | `validation/rc6-frozen` | 깨끗함 |
| 작업공간 24 | `ab2197c` | `분리 HEAD` | 깨끗함 |
| 작업공간 25 | `f0e4316` | `release/041-final-distribution` | 깨끗함 |
| 작업공간 26 | `ed22e42` | `release/041-final-distribution` | 깨끗함 |
| 작업공간 27 | `a757a39` | `main` | 깨끗함 |
| 작업공간 28 | `94fcca7` | `develop/033-recovery-advancement` | 깨끗함 |
| 작업공간 29 | `cb2eaf9` | `recovery/v041rc1-verified-20261205` | 깨끗함 |
| 작업공간 30 | `ed086ba` | `분리 HEAD` | 깨끗함 |
| 작업공간 31 | `793a3b6` | `분리 HEAD` | 깨끗함 |
| 작업공간 32 | `14062c5` | `분리 HEAD` | 깨끗함 |
| 작업공간 33 | `ab2197c` | `research/eligibility-generalization-20261205` | 깨끗함 |
| 작업공간 34 | `c1635ee` | `분리 HEAD` | 깨끗함 |
| 작업공간 35 | `de629d8` | `분리 HEAD` | 깨끗함 |
| 작업공간 36 | `dd1b22e` | `verify/v0.2.2rc1-native-20261129` | 깨끗함 |
| 외부 등록 37 | `34b1b75` | `분리 HEAD` | 깨끗함 |
| 외부 등록 38 | `8d0470f` | `분리 HEAD` | 깨끗함 |
| 외부 등록 39 | `3a542a6` | `분리 HEAD` | 등록만 남음 |
| 외부 등록 40 | `1069369` | `분리 HEAD` | 등록만 남음 |
| 외부 등록 41 | `e34817c` | `분리 HEAD` | 등록만 남음 |

## 기존 보관 번들

로컬에서 보관 중인 아래 번들의 참조 헤더, SHA-256과 `git bundle verify`의 성공을 확인했다. `4a309ec` 번들은 `fd0328e` 브랜치 참조도 포함한다. 사용자가 소유한 미커밋 파일은 브랜치 번들에 포함되지 않는다.

| 기존 번들 | SHA-256 |
| --- | --- |
| `CHIRON-engine-validation-951d887.bundle` | `2ff09aff1a5d10a03d768132c91e88a83d86b2bac8c5d643e39f16c93cc88791` |
| `CHIRON-v0.3.3-4a309ec.bundle` | `7198575d737baad5757d275bdad42d8d44b8e7993685a6e0d323b2d95baed396` |
| `CHIRON-v0.3.3-94fcca7.bundle` | `9ab4d423461ccaa47644cd75ea2cd21f1ae88f5363d349d1d885dcb582d8ab98` |
| `original-491e5d5.bundle` | `c8cc623a6c808eb42690573b63cf8e16456ce4744cf8891f658c4683b09c03f4` |
| `original-f5f2bb2.bundle` | `0afd2d0fc47343e3bcb15c42116fc3c47eb49522ae5ec521001badb6adb8b5ca` |

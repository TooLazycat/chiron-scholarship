## 복구 및 배포 검증 이력 보관

과거 전송과 배포 검증에 사용한 원격 브랜치 두 개를 원래 이름과 커밋으로 유지한다. 두 브랜치의 고유 경로는 일회성 복구 번들 및 검사 워크플로다. 개발은 `main`에서 시작한다. 이력 복원에는 별도 bare 저장소를 쓰므로 워크플로가 실행되지 않는다.

| 용도 | 보관된 원격 브랜치 | 마지막 커밋 | 파일 트리 |
| --- | --- | --- | --- |
| rc1 복구 전송 | `recovery/transport-c53255f` | `4759f447198ca73d580ddaf58bad8a2681d0cce2` | `11b695fdc8d8adbee867a4c852e154f0a9bfdc95` |
| rc2 배포 검증 | `verification/041-final-distribution` | `21ef20acd542501b777ca6b12d531ffffb5cf105` | `68e04430ec80011b51370d6cb118d23b808f1796` |

소유자가 오프라인에 보관한 `CHIRON-recovery-distribution-archive.bundle`은 15,061,172바이트이다. SHA-256은 `103632396ffbd6278452bf8d49e4c05d49074e9b12d2cf6f8a292ccd9168646c`이다. 두 참조에서 도달 가능한 전체 이력은 180개 커밋과 4,423개 Git 객체로 구성된다. 독립된 빈 저장소에서 사전 커밋 없이 번들의 완전성을 확인하고 두 커밋과 파일 트리를 대조했다. `git fsck --full --strict --no-reflogs`는 오류 0건이었다. 번들과 함께 제공하는 `manifest.json`과 `SHA256SUMS`에 검증값을 수록했다. [공개 검증값](archive-manifest.json)

번들이 있는 디렉터리에서 새 로컬 디렉터리 이름으로 실행한다. 복원된 파일 트리를 위 표와 대조한다.

```sh
bundle="$PWD/CHIRON-recovery-distribution-archive.bundle"
git init --bare recovered-legacy.git
git -C recovered-legacy.git bundle verify "$bundle"
git -C recovered-legacy.git fetch --no-tags "$bundle" refs/heads/recovery/transport-c53255f:refs/heads/recovery/transport-c53255f refs/heads/verification/041-final-distribution:refs/heads/verification/041-final-distribution
git -C recovered-legacy.git rev-parse refs/heads/recovery/transport-c53255f 'refs/heads/recovery/transport-c53255f^{tree}'
git -C recovered-legacy.git rev-parse refs/heads/verification/041-final-distribution 'refs/heads/verification/041-final-distribution^{tree}'
git -C recovered-legacy.git fsck --full --strict --no-reflogs
```

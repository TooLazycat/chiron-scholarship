# 운영자가 다시 심사한 후보의 평가 기록

운영자가 같은 버전의 후보를 거절했다가 다시 심사하면 새 평가를 한 번 실행한다. 이전 심사 중에 시작한 실행은 결과를 보관하되 후속 조치를 `REVIEW_REQUIRED`로 남긴다. 카탈로그 개정과 권고 자료, 시험 환경이 모두 같아도 명시적인 재심사 기록이 생기면 기존 결과를 재사용할 수 없다. 다른 후보를 심사하거나 같은 결정을 재전송한 경우에는 해당 후보의 심사 기록 번호가 그대로다.

## 두 제품의 고정 비교

합성 첨부 실패 한 건을 공개 DB에 넣고 동일한 운영자 명령 순서를 재생했다. 후보는 등록된 pypdf다. SQLite의 심사 기록, 실행 예약, 완료 처리와 이력 조회는 실제 경로를 사용했다. PDF 해석기의 응답은 고정했으므로 이 실험이 측정한 대상은 심사와 결과 재사용이다.

| 점검한 순서 | 기준 `508712a` | 수정 제품 `0fb2f31` |
|---|---|---|
| 완료, 다른 후보 재심사, pypdf 재심사, 반복 | 완료, 재사용, **재사용**, 재사용 | 완료, 재사용, **새 실행 완료**, 재사용 |
| pypdf 평가 중 거절 후 재심사, 다음 평가, 반복 | **완료**, 재사용, 재사용 | **기존 실행 무효화**, 새 실행 완료, 재사용 |

Mac의 CPython 3.14.7에서 같은 [시험 코드](../../../tests/test_skill_monitor.py)를 두 제품에 적용했다. 위 두 시나리오에서 기대한 상태와 이력 보존 조건은 기준 제품 0/2, 수정 제품 2/2였다. 수정 제품의 기술 모니터, 권고 검토, 기술 등록부 관련 시험은 30/30 통과했다. 두 시나리오는 같은 개발자가 구성했다.

| 지문 대상 | SHA-256 |
|---|---|
| 공통 시험 파일 | `2c4d0ce1719e6f278a93eaa5125aa3ceece21fe388a424ac59aa0b61f554c892` |
| 기준 제품의 `src/chiron/skill_monitor.py` | `e86ef52ac32575ef8372136bcdb6ecce6a6af2a9e1bce483eaf6e38aab604f55` |
| 수정 제품의 같은 파일 | `35c9633ebfd7bc519d5113aa97c7745fe7512bfed386e2ad850bd8950de36b44` |

재현할 때는 기준 제품과 수정 제품을 별도 디렉터리에 복제하고 두 복제본 안의 `tests/test_skill_monitor.py`를 위 공통 지문의 파일로 맞춘다. 각 디렉터리에서 아래 명령을 실행한다.

```sh
PYTHONPATH=src python -m unittest \
  tests.test_skill_monitor.MonitorTests.test_completed_probe_is_reused_only_in_its_own_review_cycle \
  tests.test_skill_monitor.MonitorTests.test_reopening_review_during_evaluation_supersedes_the_old_claim
```

# PROJECT CHIRON v0.3.0rc6 — Document-grounded Semantic Reasoning & Hybrid Verification

장학금 공고가 “다음 중 하나” 또는 “모두 충족”이라고 명시하면 CHIRON은 그 표제와 각 선택지의 원문 위치를 연결합니다. 정정된 공고를 다시 수집하면 새 판본으로 판정합니다. 첨부나 예외를 추가로 확인해야 할 때는 그 상태를 보여 줍니다.

제품 커밋은 `5f521673f6cac8a7c589b3e29e54101fb37fbc8b`입니다. 일반 설치용 ZIP에는 검색과 도구 연결을 확인할 합성 공고 한 건이 들어 있습니다. 개인 커리어 자료는 사용자의 로컬 저장소에서 관리합니다.

MacBook Air M1에서 회귀 시험 538개가 통과했고, 다른 운영체제 전용인 2개를 건너뛰었습니다. 내부 검증 표본 218건의 ID와 URL, REST 3경로, stdio와 Streamable HTTP에서 각각 공개 도구 7개, rc5 설치의 갱신과 데이터 보존을 검사했습니다. 네이티브 Mac Codex에서는 직접 도구 호출을 확인했습니다.

기존 합성 개발 표본에서 rc6 규칙은 적격 6명 중 6명, 새 합성 표본에서는 12명 중 3명을 찾았습니다. 새 표본에서 잘못된 적격 확정은 0/40이었습니다. 하이브리드 보완으로 바뀐 최종 판정은 0/52였습니다. 독립 장학금 20건, Windows와 Ubuntu 실장비, 네이티브 모델의 자연어 도구 선택은 검증을 기다리고 있습니다. Mac에서 공식 게시판 직접 수집은 robots 정책 조회 단계의 DNS 오류로 중단됐습니다.

설치 ZIP의 SHA-256은 `97852f3d82d4cb478012ead9722793dae440085055a6bffd862988219817fb48`입니다. 플랫폼용 플러그인과 wheel의 해시는 함께 제공하는 `checksums.json`에 있습니다. 동봉한 오프라인 의존성의 대상은 macOS arm64와 CPython 3.14입니다. Windows와 Ubuntu에서는 해당 OS, CPU와 Python ABI에 맞는 의존성이 필요합니다.

[후보 검증 보고서](https://github.com/jhchoi0309/Project-CHIRON/blob/b08e18703de026c4d1f7b39dbf9b6dd0386a0c42/docs/RELEASE-0.3.0rc6.md) / [실험 결과와 한계](https://github.com/jhchoi0309/Project-CHIRON/tree/b08e18703de026c4d1f7b39dbf9b6dd0386a0c42/verification/v030rc6)

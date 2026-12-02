# PROJECT CHIRON v0.3.3 Public Alpha

CHIRON은 공고의 원문에서 지원 자격을 확인하고, 사용자가 승인한 경험을 지원서 문항에 배정하는 로컬 커리어 도구입니다. 설치하려면 GitHub의 `v0.3.3` 릴리스에서 `project-chiron-v0.3.3.zip`을 선택하세요. 공개 알파는 GitHub에서 **Pre-release**로 표시합니다. [공식 다운로드](https://github.com/jhchoi0309/Project-CHIRON/releases/tag/v0.3.3)

## 설치와 업데이트

신뢰한 `v0.3.3` 태그의 체크아웃에서 Python 3.12 이상으로 아래 명령을 실행하세요. Windows PowerShell에서는 `python` 대신 `py -3`을 쓸 수 있습니다. 다운로드 도구가 ZIP 전체의 SHA-256과 내부에 기록된 제품 커밋을 GitHub의 릴리스 정보와 대조합니다.

```sh
python scripts/fetch_release.py --tag v0.3.3 --output-dir ./chiron-download
```

검증한 ZIP을 풀고 사용할 AI 클라이언트 하나에 설치하세요. 기존 설치를 업데이트할 때는 같은 설치 위치와 데이터 폴더를 사용합니다. Apple Silicon Mac의 CPython 3.14용 오프라인 의존성을 제공합니다. 다른 환경에서 오프라인으로 설치하려면 해당 운영체제, CPU 및 Python 버전에 맞는 의존성이 필요합니다. [한국어 설치 안내](https://github.com/jhchoi0309/Project-CHIRON/blob/v0.3.3/docs/INSTALLATION.md), [기존 설치 업데이트](https://github.com/jhchoi0309/Project-CHIRON/blob/v0.3.3/docs/UPDATE-AND-UNINSTALL.md)

새 공개 DB에는 연결을 확인할 합성 장학금 예시 한 건이 들어 있습니다. 실제 공고를 찾으려면 공식 게시판을 갱신하고 조회 결과에 기록된 공식 URL과 확인 시각을 살펴보세요. 학교의 게시판에 직접 접속했을 때의 성공 여부는 네트워크와 게시판 상태에 따라 달라집니다. [공식 공고 받기](https://github.com/jhchoi0309/Project-CHIRON/blob/v0.3.3/docs/LIVE-COLLECTION.md)

## 배포 검증 기록

제품 태그는 `e215066`을 가리킵니다. GitHub 첨부 파일 10개의 크기와 SHA-256이 이 커밋에서 빌드한 원본과 모두 일치했습니다. 설치 ZIP(9,679,349바이트)의 SHA-256은 `db2ded42d7afb04feb966f1137c92017aace879afa901107065371361b8f3b56`입니다. 이 ZIP을 내려받아 macOS에서 오프라인 새 설치와 업데이트를 확인했습니다. [릴리스 검증 기록](https://github.com/jhchoi0309/Project-CHIRON/tree/main/verification/v033)

## 바뀐 기능과 검증 범위

| 기능 | 개발 표본에서 확인한 결과 |
| --- | --- |
| 장학금 자격 판정 | 같은 입력, 저장된 모델 응답과 채점기로 비교했을 때 적격 12건 중 찾아낸 수가 5건에서 10건으로 늘었습니다. 규칙 개선으로 4건을 더 찾았고, 정정된 원문과 기존 모델 제안을 대조해 1건을 추가했습니다. 별도로 만든 개발 표본에서는 적격 10건 중 6건을 찾았습니다. |
| 게시판 수집 규칙 복구 | 합성 시험에서 이전에 확인한 마감 근거가 사라진 4건을 모두 감지해 종전 규칙을 복원했습니다. 군산대 학과 홈페이지를 재구성한 시험에서는 공지 메뉴를 찾았지만 연결된 게시판의 자동 등록은 완료하지 못했습니다. |
| 지원서와 생활비 계획 | 합성 문항 26개에서 채점 기준이 허용한 경험 배정 결과가 17건에서 21건으로 늘었습니다. 지원금 비교는 지급일과 참석 일정을 고려하며, 8개 지급 기한의 조건부 최고액이 외부 최적화 도구의 결과와 일치했습니다. |

자격 판정 수치는 같은 개발 자료를 다시 채점한 결과입니다. 팀원이 봉인한 장학금 20건의 독립 평가, Windows와 Ubuntu 실기, 주최 측 빌더 연결, 실제 모델의 자연어 도구 선택은 별도 검증 대상으로 남아 있습니다. [엔진별 실험과 반례](https://github.com/jhchoi0309/Project-CHIRON/blob/v0.3.3/verification/033/README.md)

개발 체크포인트 `0310085`에서는 Apple Silicon Mac의 전체 회귀 666개 중 664개가 통과했고 Windows 권한 시험과 Linux 확장 속성 시험을 하나씩 생략했습니다. 해당 제품의 ZIP과 wheel을 두 번 빌드해 각각 바이트 일치를 확인했고, 오프라인 설치와 기존 데이터 보존도 시험했습니다. 해당 체크포인트의 해시는 당시 개발 빌드에 속합니다. 공개 ZIP의 해시는 `v0.3.3` 릴리스 자산에서 확인하세요. [당시 회귀 결과](https://github.com/jhchoi0309/Project-CHIRON/blob/v0.3.3/verification/033/recovery/checkpoint-0310085/integration.json), [설치와 데이터 보존 기록](https://github.com/jhchoi0309/Project-CHIRON/blob/v0.3.3/verification/033/recovery/checkpoint-0310085/package.json)

## English release notes

Use the verified `project-chiron-v0.3.3.zip` from the GitHub pre-release. The installer checks the archive digest and matches the commit in its manifest to the tag. A new public database contains one fictional scholarship for an installation check. Refresh an official board to collect real notices. For an upgrade, keep the existing installation prefix and data directory. The bundled offline dependencies target Apple Silicon macOS with CPython 3.14. [Install in English](https://github.com/jhchoi0309/Project-CHIRON/blob/v0.3.3/docs/installation/EN.md)

The eligibility engine recovered 10 of 12 eligible cases on a replayed development set, up from 5 of 12. It recovered 6 of 10 on a separate development set. Updated features also detect the loss of deadline evidence after collector repair, match experiences to application questions, and compare award combinations by payment date. Native Windows and Ubuntu trials, independent scholarship scoring and the organizer’s builder still need separate evidence.

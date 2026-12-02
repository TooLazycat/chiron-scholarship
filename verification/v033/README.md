# v0.3.3 공개 알파 검증

GitHub가 공개한 `v0.3.3` 태그는 제품 `e2150661f7e24d6f969bff772c66c4f1bf302d91`을 가리킨다. GitHub의 게시 시각은 2026년 12월 2일 18시 44분 11초(KST)다. [공개 릴리스](https://github.com/jhchoi0309/Project-CHIRON/releases/tag/v0.3.3), [게시 및 첨부 파일 관측 기록](github-publication.json)

| 검사 | 관측 범위 |
|---|---|
| 전체 회귀와 문서 | 최종 제품의 macOS 회귀 667개 중 665개 통과, Windows DACL과 Linux 확장 속성 2개 생략, 실패 0개였다. Ruff, 문서 162개의 내부 링크 1,801개와 신규 Git 객체 32개의 민감정보 검사도 통과했다. [게이트 결과](prepublication-integration.json) |
| 빌드와 패키지 구성 | macOS arm64, CPython 3.14.7에서 같은 제품의 깨끗한 체크아웃 두 곳으로 빌드했다. 공개 ZIP의 169개 항목, 제삼자 wheel 30개의 해시와 라이선스를 검사했다. [재현 빌드](distribution.json), [ZIP 내부 검사](archive-audit.json) |
| 로컬 설치와 업데이트 | 게시 전에 준비한 파일로 새 설치 및 이전 버전에서의 업데이트를 시험했다. 설치본에 포함된 wheel, 사용자 데이터와 기존 권한의 보존 범위는 [설치 보고서](prepublication-install.json)에 있다. |
| GitHub 첨부 파일 | 첨부 파일 10개의 이름, 크기와 GitHub가 계산한 SHA-256이 모두 로컬 원본과 일치했다. [GitHub 첨부 목록](github-publication.json), [로컬 원본 지문](local-asset-inventory.json) |
| 게시 후 설치 | GitHub에서 받은 설치 ZIP으로 macOS arm64에서 오프라인 새 설치와 업데이트를 실행했다. 합성 공고 조회, 공개 DB 보존과 기존 권한의 격리를 확인했다. [다운로드본 설치 결과](github-download-installed.json) |

직접 내려받아 설치한 파일은 `project-chiron-v0.3.3.zip`(9,679,349바이트)이다. SHA-256은 `db2ded42d7afb04feb966f1137c92017aace879afa901107065371361b8f3b56`이다. 다른 첨부 파일 9개는 GitHub API의 크기와 해시를 대조했다. GitHub가 자동 생성하는 소스 아카이브 두 개는 첨부 파일 10개 집계에서 제외했다.

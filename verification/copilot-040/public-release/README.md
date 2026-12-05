# v0.4.0 Public Alpha 공개 검증

2026년 12월 5일 12시 52분 42초(KST)에 GitHub 사전 릴리스 `469998796`을 게시했다. 태그는 제품 `2d0d301e5824c28f29a71bdca9a28aa5c5d37fca`를 가리킨다. 게시 전 검증 커밋은 `77006cb`, 당시 main은 `9c7f4a7`이다. [공개 파일](https://github.com/jhchoi0309/Project-CHIRON/releases/tag/v0.4.0), [게시 시각과 첨부별 ID](github-publication.json), [게시 전 검증](../final-release/README.md)

## 첨부 파일 대조

빈 디렉터리에 첨부 16개를 다시 받았다. 설치 ZIP, wheel, 소스 ZIP, 클라이언트 패키지 7개, SBOM 3개가 기존에 검증한 제품 파일 13개다. 나머지 3개는 원래 경로의 `SHA256SUMS`, GitHub 파일명에 맞춘 `SHA256SUMS.github`, 설치 도구가 읽는 `checksums.json`이다. 게시 직전 파일과 다시 받은 파일 16개를 각각 바이트 단위로 대조했다. 설치 ZIP의 SHA-256은 `48afe7629ca176fc3a0d6c5fd8c0f2b2ce9f0de3b0a54864bb0b95e9a56b75b4`다. ZIP 내부 195개의 지문과 소스 ZIP의 Git 커밋도 일치했다. [다운로드 결과](github-download.json), [동결 제품의 원래 지문](../final-release/identity.json)

저장소 루트에서 다음 명령으로 검증할 수 있다. 첫 명령의 대상은 새 디렉터리여야 한다.

```sh
gh release download v0.4.0 --repo jhchoi0309/Project-CHIRON --dir ./chiron-download
(cd ./chiron-download && shasum -a 256 -c SHA256SUMS.github)
python3 verification/copilot-040/public-release/verify_download.py ./chiron-download
```

## 설치와 기존 자료

macOS arm64, Python 3.14.7에서 합성 계정과 새 데이터 디렉터리로 실행했다.

| 시험 | 다운로드본에서 확인한 결과 |
| --- | --- |
| 신규 설치 | 기본 MCP와 doctor가 동작했다. 서류 출력 의존성을 설치한 공개 wheel에서 확인한 사실을 사용해 4종의 PDF와 DOCX 총 8개를 생성하고 다시 읽었다. [설치 후 과업](fresh-installed-application.json) |
| v0.3.3 업데이트 | 개인 DB 스키마 3에서 7로 이관했다. 기존 10개 테이블, 백업, 사용자 설정, 자격 파일, 읽기와 쓰기 및 철회된 권한을 확인했다. [설치와 이관 23개 검사 및 접근 권한 8개 검사](upgrade-from-v033.json) |
| RC1 업데이트 | 기존 17개 테이블의 31개 행, 포트폴리오 원본 1개, 확인한 사실 5개, 서류 8개와 자격 파일 6개를 비교했다. [RC1 보존 결과](upgrade-from-rc1.json) |
| 일반 경로 | 게시 상태를 반영한 main의 설치 도구가 태그를 생략해도 v0.4.0을 선택한다. 고정된 기존 키트의 다운로드 도구에는 `--tag v0.4.0`을 지정한다. 기존 설치의 `update`는 이전 원본을 재사용하므로 새 ZIP을 `--source`로 지정한다. [기본 선택과 이전 키트 실측](default-channel.json), [업데이트 명령](../../../docs/UPDATE-AND-UNINSTALL.md) |

## 공개 wheel의 운영체제별 검사

GitHub의 Windows 2025, Ubuntu 22.04, macOS 15 실행기에서 같은 공개 wheel의 SHA-256을 검증한 뒤 설치했다. 세 환경 각각 v0.3.3의 합성 데이터와 권한 8개를 대조하고, 합성 지원 과업 2건에서 서류 16개와 양식 입력값 10개를 검사했다. 최종 제출 이벤트는 모두 0건이었다. [세 환경의 수치와 실행 로그](ci-native.json), [GitHub Actions](https://github.com/jhchoi0309/Project-CHIRON/actions/runs/47476271740), [문서와 검증 기록을 통합한 PR](https://github.com/jhchoi0309/Project-CHIRON/pull/26)

기존 GitHub 릴리스 세 개의 릴리스 ID와 첨부 30개 ID, 크기, 지문을 게시 전후로 대조했다. 공개 범위는 기업별 지원 서류 생성과 로컬 최종 검토까지다. 실제 채용 사이트 입력, 사용자가 절약한 시간, 독립 평가의 적격 재현율은 미측정이다. [지원 범위와 알려진 한계](../../../docs/RELEASE-0.4.0.md)

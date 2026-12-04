# 지원 서류와 브라우저 입력의 선택 의존성

macOS arm64와 CPython 3.14.7에서 두 선택 기능을 함께 설치하는 데 쓰인 Python 배포 파일을 기록했다. 문서 생성은 직접 의존성 3개와 전이 의존성 4개, 브라우저 입력은 직접 의존성 1개와 전이 의존성 1개를 사용한다. 각 wheel을 PyPI에서 내려받아 파일 크기와 SHA-256을 해당 버전의 PyPI JSON 기록과 대조했다. 의존 관계는 wheel의 `Requires-Dist`와 실측 환경의 PEP 508 조건식에서 읽었다. 기본 Core는 Python 외부 패키지를 요구하지 않는다. 기존 오프라인 MCP 설치 키트는 별도의 배포 목록을 사용한다. [선택 기능 CycloneDX 1.6](optional.cdx.json), [기존 오프라인 키트 목록](../../../configs/release-sbom.cdx.json)

| 선택 기능 | 직접 설치 | 이 환경에서 추가되는 패키지 |
| --- | --- | --- |
| application-documents | python-docx 1.2.0, ReportLab 5.1.3, pypdf 7.2.0 | lxml 6.2.1, typing-extensions 4.16.0, Pillow 13.0.0, charset-normalizer 3.5.3 |
| application-browser | Playwright 1.65.3 | greenlet 3.5.6 |

Python 배포판이 제시하는 라이선스와 wheel에 딸린 고지문을 각각 기록했다. ReportLab에 포함된 글꼴 고지문, Playwright의 Node 라이선스와 제삼자 고지도 별도 경로에 있다. 이 기록의 패키지 수는 Python 배포판을 센 값이다. [wheel 내부 고지 파일과 SHA-256](wheel-notices.json)

## 보안 권고와 브라우저 실행 파일

2026년 12월 4일에 버전이 고정된 9개 패키지를 OSV의 PyPI 생태계 조회와 PyPI의 버전별 공개 권고 목록에서 확인했다. 두 조회에서 해당 버전에 연결된 권고 ID는 0개였다. 조회 시각, 요청에 실은 이름과 버전, OSV 응답, PyPI 배포본 URL은 같은 스냅샷에 있다. 이후의 신규 권고, wheel에 포함된 네이티브 라이브러리와 Node 자체의 보안 권고, Chromium 및 다른 운영체제의 바이너리는 이 조회 범위 밖에 있다. [실제 조회 기록](public-index.json), [OSV 조회 계약](https://google.github.io/osv.dev/api/post-v1-querybatch/), [PyPI 버전별 JSON](https://docs.pypi.org/api/json/)

macOS용 Playwright wheel에 포함된 Node 실행 파일의 SHA-256을 설치된 파일과 대조했다. Chromium headless shell은 Playwright가 별도로 내려받는다. 로컬 실행 파일이 출력하는 버전을 wheel의 브라우저 목록과 대조하고 실행 파일 하나의 SHA-256을 기록했다. 설치된 Chromium 디렉터리 전체나 플랫폼별 브라우저 다운로드 압축본의 지문은 이 검증 범위에 포함하지 않았다. 사용자 장비의 한국어 글꼴도 wheel 목록 밖에 있다. [브라우저 실행 기록](browser-runtime.json)

## 재현

macOS arm64 CPython 3.14의 독립 환경에서 저장소 루트를 열고 다음 명령을 실행한다. 첫 번째 명령은 공개 인덱스에서 이 플랫폼의 wheel만 받아 잠금 파일의 해시를 검사한다. 두 번째 명령은 보관한 조회 응답과 wheel로 SBOM을 다시 만들며 네트워크가 필요 없다. Python 의존성 그래프는 `packaging` 또는 pip에 포함된 검증 도구로 읽는다.

```sh
python -m pip download --index-url https://pypi.org/simple --only-binary=:all: --require-hashes \
  -r verification/copilot-040/dependencies/macos-arm64-cp314.lock -d /tmp/chiron-copilot-wheels
python scripts/copilot_sbom.py --wheelhouse /tmp/chiron-copilot-wheels \
  --replay-snapshot verification/copilot-040/dependencies/public-index.json --output /tmp/chiron-copilot-sbom
```

현재 권고를 조회하려면 `--replay-snapshot`을 생략한다. 새 권고가 조회되면 스크립트가 실패 상태를 반환하고 해당 결과를 남긴다. 빈 가상환경에서 같은 잠금 파일로 오프라인 설치한 뒤 패키지 9개의 버전과 네 라이브러리의 임포트, `pip check` 결과를 확인했다. [오프라인 설치 검증](offline-install.json)

실제 브라우저와 Node 실행 경로를 함께 넘기면 설치한 실행 파일도 다시 대조할 수 있다. 스키마 검증은 개발 환경에 `jsonschema`를 설치하고 CycloneDX 공식 1.6 태그의 로컬 저장소를 `--schema-repo`로 지정한다. [검증 스크립트](../../../scripts/copilot_sbom.py), [공식 스키마와 검사 결과](schema-validation.json), [SHA-256을 고정한 잠금 파일](macos-arm64-cp314.lock)

# v0.4.1rc2 설치 파일 재현

제품의 전체 Git 커밋과 공개 v0.4.0의 설치 ZIP을 준비한다. v0.4.0 ZIP의 SHA-256은 `48afe7629ca176fc3a0d6c5fd8c0f2b2ce9f0de3b0a54864bb0b95e9a56b75b4`다. 빌드에는 Git과 Python 3.14, 제품의 `pyproject.toml`에 고정한 setuptools가 필요하다. wheel을 실제로 빌드하는 Python에 해당 버전이 설치돼 있어야 한다. [빌드 코드](build.py), [제품의 Python 선언](../../pyproject.toml)

## 공개 ZIP과 클라이언트 패키지

저장소 루트에서 다음 명령의 `PRODUCT_SHA`, `BASELINE_ZIP`, `OUTPUT_DIR`을 각각 40자리 커밋, 원래 ZIP 경로, 결과를 보관할 상위 폴더로 바꿔 실행한다. macOS, Ubuntu, Windows에서 인자와 파일 구성이 같다. 출력 폴더 아래에 같은 커밋의 키트가 이미 있으면 중단한다.

```sh
python verification/distribution-041rc2/build.py --commit PRODUCT_SHA --baseline BASELINE_ZIP --output OUTPUT_DIR
```

두 임시 저장소에서 같은 제품 커밋을 각각 체크아웃한다. 각 저장소에서 공개 설치 ZIP, 범용 wheel, 클라이언트 패키지 7개, 소스 ZIP과 Core SBOM을 새로 만든다. 오프라인 런타임 SBOM은 원래 v0.4.0 ZIP에 담긴 macOS arm64 CPython 3.14 wheel 30개의 바이트로 다시 생성한다. Ubuntu나 Windows에서 빌드해도 설치 ZIP에 내장하는 오프라인 자료는 같은 Mac 표적이다. 각 운영체제에서 설치한 실행 결과는 별도 검증 기록에서 확인한다.

## 선택 의존성 SBOM까지 포함한 전체 키트

macOS arm64 CPython 3.14에서 위 명령에 `--extras MAC_EXTRAS`를 추가한다. `MAC_EXTRAS`는 [해시 잠금 목록](../copilot-040/dependencies/macos-arm64-cp314.lock)의 wheel 9개를 담은 폴더다. 저장된 [PyPI 및 OSV 관측본](../copilot-040/dependencies/public-index.json)과 일치하는지 재생해 확인한다. 보안 공지의 관측 시점은 그 파일의 `observed_at`에 기록돼 있다.

최종 폴더는 `OUTPUT_DIR/PRODUCT_SHA`다. `identity.json`에는 제품과 원본 지문 및 설치 ZIP과 wheel의 크기가 들어 있다. `SHA256SUMS`에는 이 목록 파일 자체를 제외한 모든 산출물의 지문이 들어 있다. 빌드 완료 시 출력하는 JSON에는 두 번 생성한 전체 파일의 경로와 지문, `SHA256SUMS` 자체의 지문도 포함한다. 선택 의존성을 포함한 키트가 정상적으로 완성되면 비교 대상은 15개다.

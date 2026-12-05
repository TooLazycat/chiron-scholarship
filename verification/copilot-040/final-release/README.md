# 0.4.0 로컬 출시 후보의 파일 검증

`build.py`는 전체 제품 커밋, 기존 v0.3.3 설치 ZIP, 보존한 v0.4.0rc1 설치 ZIP과 macOS arm64 CPython 3.14용 추가 wheel 디렉터리를 받는다. 각 이전 버전의 공개 설치본은 고정 SHA-256으로 확인한다.

```sh
python verification/copilot-040/final-release/build.py \
  --commit "$PRODUCT_SHA" --baseline "$V033_ZIP" --rc1 "$RC1_ZIP" \
  --extra-wheels "$EXTRA_WHEELS" --release-root "$RELEASE_ROOT"
```

제품 키트는 `$RELEASE_ROOT/$PRODUCT_SHA`에 생성한다. 소스 ZIP의 Git 커밋, 독립 빌드 두 번의 wheel과 설치 ZIP, 클라이언트 패키지 일곱 개, Core와 선택 의존성의 SBOM을 대조한다. 신규 설치와 두 이전 버전의 업데이트에는 합성 계정만 쓴다. 파일을 받은 사람은 키트 디렉터리에서 `shasum -a 256 -c SHA256SUMS`로 대조할 수 있다. 수령자에게 제공한 기준 지문은 GitHub에 고정된 제품 검증 커밋에서 확인한다.

서류 생성용 추가 패키지는 설치 ZIP에 포함하지 않는다. 실제 사용자의 자료와 독립 평가 정답은 이 시험에 사용하지 않는다. [후보 사용 안내](../../../docs/RELEASE-0.4.0.md)

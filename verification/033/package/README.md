# 설치된 v0.3.3의 업그레이드와 빌더 검사

검증기는 합성 데이터만 들어 있는 배포 ZIP과 wheel을 고정 Git 커밋에서 다시 빌드하고, 보존한 별도 빌드와 SHA-256 및 크기를 비교한다. 잠금 파일로 오프라인 설치하고 공개 ZIP의 파일 구성과 내장 wheel, 패키지 위치와 버전, 레지스트리, 의존성, 공개 조회 7종을 검사한다. v0.3.1의 공개 공고 업그레이드는 [이전 설치 검증기](../../prebuilder-oss/package/verify.py)를 사용한다.

같은 격리 가상환경에서 체크포인트의 제품 지문과 일치하는 v0.3.2 wheel을 설치하고, 새 디렉터리에 합성 계정·프로필·경험·승인한 초안 및 공고·실패 이력을 작성한다. v0.3.3 설치 직후 SQLite 무결성과 외래 키를 검사하고 이전 테이블의 모든 행을 대조한다. 새 권고 검토 테이블의 초기 상태와 승인된 초안을 확인한다. 설치본의 빌더 및 로컬 MCP stdio 연습을 실행한 뒤 업그레이드한 공개·개인 DB를 다시 대조한다. 주최 측 빌더 사양과 Windows/Linux 실장비 검증은 별도다.

검증기가 `951d887`에서 v0.3.2 패키지 기록을 읽으므로 [원본 이력 복원 절차](../../../checkpoints/v0.3.3/README.md#복원)에 따라 만든 저장소를 사용한다. macOS arm64, CPython 3.14의 오프라인 휠하우스 및 고정 setuptools가 설치된 빌드 환경에서 아래 명령을 실행한다. 첫 명령의 출력 디렉터리는 새 경로여야 한다.

```sh
"$BUILD_PYTHON" scripts/build_distribution.py --public --revision "$PRODUCT_COMMIT" \
  --wheelhouse "macos-arm64-cp314=$MACOS_WHEELHOUSE" --output "$RETAINED"
python3 -I verification/033/package/verify.py --revision "$PRODUCT_COMMIT" \
  --build-python "$BUILD_PYTHON" --runtime-python "$PYTHON314" --wheelhouse "$MACOS_WHEELHOUSE" \
  --baseline-wheel "$PUBLIC_031_WHEEL" --stable-wheel "$VERIFIED_032_WHEEL" \
  --retained "$RETAINED" --output "$RECEIPT"
```

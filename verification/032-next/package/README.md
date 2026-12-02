# 설치본 호환성 검증

이 디렉터리의 검증기는 기존 v0.3.1 공개 ZIP·wheel 검증기를 호출한다. 같은 가상환경에서 기준 v0.3.2rc1 wheel을 설치해 합성 장학 공고, 계정, 프로필, 경험, 승인한 지원서와 수집 실패 기록을 만든 뒤 후보 wheel로 업그레이드한다. [기존 패키지 검증기](../../prebuilder-oss/package/verify.py) · [추가 검증기](verify.py)

- 공개 DB 마이그레이션 직후 기존 모든 테이블의 행을 같은 내용으로 읽을 수 있는지 대조한다. SQLite 무결성, 외래 키, 개인 DB 버전과 모든 행도 검사한다.
- 설치된 `builder-preflight`가 로컬 MCP와 빌더 어댑터의 일곱 연산을 비교한다. 주최 측 빌더 연결은 별도다.
- 설치된 `skill-monitor --mode fixture --max-evaluations 1`가 이전 DB의 공개 실패 진단을 읽고 번들 PDF 비교를 수행한다. 같은 명령을 재호출해 이미 완료한 비교의 실행 횟수를 검사한다. 공개 명령을 수행한 뒤 개인 DB를 다시 대조한다.

macOS arm64의 CPython 3.14에서 저장소 루트 기준으로 실행한다. 빌드용 Python은 `pyproject.toml`에 고정된 setuptools가 필요하다. v0.3.1 wheel의 SHA-256은 공개 릴리스의 다운로드 기록과 비교한다. v0.3.2rc1 wheel은 제품 커밋 `4766e2651990b545e2f86dfc4ce0f5f84f72d6ec`에서 재빌드할 수 있으며 검증기는 보존된 패키지 기록의 지문을 확인한다. 각 실행은 빈 사용자 디렉터리에서 오프라인으로 진행한다.

```sh
python3 -I verification/032-next/package/verify.py \
  --revision "$REVISION" \
  --build-python "$BUILD_PYTHON" --runtime-python "$PYTHON314" \
  --wheelhouse "$MACOS_ARM64_CP314_WHEELHOUSE" \
  --baseline-wheel "$PUBLIC_V031_WHEEL" --rc1-wheel "$RC1_WHEEL" \
  --rebuilt-dir "$INDEPENDENT_BUILD_DIR" --output "$RECEIPT_PATH"
```

별도 빈 출력 디렉터리에서 같은 커밋과 같은 휠하우스로 `scripts/build_distribution.py --public`을 실행해 독립 빌드본을 만든다. `--rebuilt-dir`을 주면 검증기는 보존한 wheel과 ZIP의 크기와 SHA-256을 설치 검증에 사용한 결과와 대조한다.

제품 커밋 `7a23d3e95772a2e22136f342083484d20dd66a17`에서 CPython 3.14.7로 실행했다. v0.3.1 공개 DB는 스키마 7→9, v0.3.2rc1은 8→9로 이행했다. rc1 공개 DB의 기존 19개 테이블과 개인 DB의 10개 테이블에서 행이 모두 일치했고 승인한 초안을 새 설치본에서 조회했다. 설치한 빌더 연산 7개가 일치했다. M16은 이행한 합성 실패 1건으로 pypdf 후보를 한 번 평가했고 두 번째 호출에서 실행한 평가 수는 0이었다. [패키지 지문과 측정 기록](receipt.json)

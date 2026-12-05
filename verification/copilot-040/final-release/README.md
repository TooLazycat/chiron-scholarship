# 0.4.0 로컬 출시 후보의 파일 검증

`build.py`는 전체 제품 커밋, 기존 v0.3.3 설치 ZIP, 보존한 v0.4.0rc1 설치 ZIP과 macOS arm64 CPython 3.14용 추가 wheel 디렉터리를 받는다. 각 이전 버전의 공개 설치본은 고정 SHA-256으로 확인한다.

```sh
python verification/copilot-040/final-release/build.py \
  --commit "$PRODUCT_SHA" --baseline "$V033_ZIP" --rc1 "$RC1_ZIP" \
  --extra-wheels "$EXTRA_WHEELS" --release-root "$RELEASE_ROOT"
```

제품 키트는 `$RELEASE_ROOT/$PRODUCT_SHA`에 생성한다. 소스 ZIP의 Git 커밋, 독립 빌드 두 번의 wheel과 설치 ZIP, 클라이언트 패키지 일곱 개, Core와 선택 의존성의 SBOM을 대조한다. 신규 설치와 두 이전 버전의 업데이트에는 합성 계정만 쓴다. 파일을 받은 사람은 키트 디렉터리에서 `shasum -a 256 -c SHA256SUMS`로 대조할 수 있다. 수령자에게 제공한 기준 지문은 GitHub에 고정된 제품 검증 커밋에서 확인한다.

서류 생성용 추가 패키지는 설치 ZIP에 포함하지 않는다. 실제 사용자의 자료와 독립 평가 정답은 이 시험에 사용하지 않는다. [후보 사용 안내](../../../docs/RELEASE-0.4.0.md)

## 제품 2d0d301의 확인 결과

2026년 12월 5일에 macOS arm64와 CPython 3.14.7에서 이 후보를 빌드했다. 저장한 13개 파일을 다시 열어 기준 지문과 대조했다. 설치 ZIP의 SHA-256은 `48afe7629ca176fc3a0d6c5fd8c0f2b2ce9f0de3b0a54864bb0b95e9a56b75b4`다. 독립 빌드 두 번에서 설치 ZIP과 wheel의 바이트가 일치했다. [전체 파일 지문](SHA256SUMS), [제품과 파일 대응표](identity.json), [저장 후 재검사](mac-readback.json)

| 시험 | 결과 |
| --- | --- |
| v0.3.3에서 업데이트 | 개인 DB의 10개 테이블과 기존 행, 계정 권한과 클라이언트 설정을 확인했다. 백업을 검증하고 개인 스키마를 3에서 7로 올렸다. [검증 기록](upgrade-from-v033.json) |
| v0.4.0rc1에서 업데이트 | 개인 DB의 17개 테이블과 31개 행을 대조했다. 지원 서류 8개와 자격증명 파일 6개의 내용과 권한이 유지됐고, 서류 준비 전용 클라이언트의 윤문 접근은 계속 거부됐다. [검증 기록](upgrade-from-rc1.json) |
| 신규 설치 | 공개 조회용 기본 설치 시 개인 DB가 생성되지 않았다. 별도의 새 가상환경에 wheel과 `mcp,application-documents`를 설치하고 소유자만 열 수 있는 합성 지원 서류 8개를 생성했다. [공개 설치](upgrade-from-v033.json), [서류 생성](fresh-application.json) |
| 공개 보안 권고 | 12월 5일 12시 37분(한국 시각) OSV에 Core와 선택 의존성의 PyPI 이름 및 버전 37쌍을 조회했다. 반환된 권고 ID는 0개였다. 이 조회는 브라우저 바이너리, 번들 Node와 운영체제의 권고를 포함하지 않는다. [요청과 응답 지문](advisories-mac.json), [Core SBOM](runtime-macos-arm64-cp314.cdx.json), [선택 의존성 SBOM](application-extras-sbom.cdx.json) |

기본 공개 업데이트 대상은 v0.3.3이다. 이 0.4.0 후보의 서류 출력에 필요한 설치 옵션과 개인 stdio 연결 절차는 [설치 안내](../../../docs/RELEASE-0.4.0.md)에서 확인할 수 있다.

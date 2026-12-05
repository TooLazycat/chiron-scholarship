# v0.4.1rc1 설치와 복원 검증

2026년 12월 5일 macOS 27.2.1 arm64, CPython 3.14.7에서 제품 커밋 `6955a424158a350fc4ee24ca0534d4a40b653bb3`을 검증했다. 별도 임시 홈과 데이터 폴더를 사용해 후보 ZIP을 새로 설치하고, 공개 v0.4.0을 설치한 환경에서도 업데이트와 롤백을 실행했다. 시험에는 합성 공고 한 건과 합성 개인 계정만 사용했다.

| 검사 | 결과 |
| --- | --- |
| 이중 빌드 | 독립적으로 두 번 빌드한 설치 ZIP과 Python wheel의 SHA-256이 각각 일치했다. ZIP은 9,962,623바이트, SHA-256은 `f4d44b42d827a28f0c2ebc22a526b6705aae06e6f53ae484f21f42c7075c1006`이다. |
| 배포 파일 | ZIP 매니페스트에 기록된 204개 파일의 지문을 확인했다. ZIP에 든 wheel과 클라이언트 패키지 7개가 개별 빌드와 일치했다. 소스 ZIP, 설치 ZIP, wheel, 클라이언트 패키지와 SBOM을 합한 13개 파일을 저장한 뒤 다시 검증했다. |
| 신규 설치 | 오프라인 설치 직후 공개 stdio MCP 조회가 성공했다. 개인 DB 파일은 새로 생기지 않았다. |
| v0.4.0 업데이트 | 런타임 교체 시점의 개인 DB 바이트가 이전과 같았다. 명시적 이전 후 스키마가 7에서 9로 올라갔고, 기존 테이블 17개의 정의와 18개 행이 모두 일치했다. |
| 자료와 권한 | 기존 지원 파일 8개의 지문, 디렉터리와 DB 및 키 파일 5개의 모드, 클라이언트 키 3개의 지문이 일치했다. 기존 읽기 전용 키의 쓰기는 거절됐고 쓰기 키의 프로필 변경은 성공했다. |
| 개인용 stdio MCP | 기존 쓰기 클라이언트에 노출된 자격 도구는 승인 전 0개, 소유자가 자격 쓰기를 승인한 뒤 5개였다. 승인한 키로 자격 이력을 조회했고, 다른 읽기 클라이언트에는 자격 도구가 0개였다. |
| 백업과 롤백 | 스키마 9인 상태에서 이전 런타임으로 직접 되돌리는 요청이 거절됐다. 현재 자료를 별도로 보관하고 이전 백업을 빈 폴더에 복원한 뒤 v0.4.0을 다시 실행했다. 원래 개인 테이블과 행, 공개 공고와 관측 이력, 지원 파일 8개, 클라이언트 등록이 보존됐다. |

[빌드 결과](build-result.json), [설치와 복원 결과](lifecycle-result.json), [후보 설치 안내](../../../docs/RELEASE-0.4.1rc1.md)

## 재현

검증 기록을 포함한 체크아웃에서 실행한다. Python 환경에는 `pyproject.toml`에 고정한 setuptools가 필요하다. `BASELINE_ZIP`에 [공개 v0.4.0 설치 ZIP](https://github.com/jhchoi0309/Project-CHIRON/releases/tag/v0.4.0) 경로, `EXTRA_WHEELS`에 [macOS arm64 CPython 3.14 해시 목록](../../copilot-040/dependencies/macos-arm64-cp314.lock)에 맞춘 선택 의존성 wheel 9개의 디렉터리 경로를 지정한다. `RC_OUTPUT`에는 새 후보를 보관할 디렉터리 경로를 지정한다. 빌드는 같은 커밋으로 만든 기존 키트를 덮어쓰지 않는다.

```sh
product=6955a424158a350fc4ee24ca0534d4a40b653bb3
study=verification/final-041/package
python "$study/build.py" --commit "$product" --baseline "$BASELINE_ZIP" \
  --extras "$EXTRA_WHEELS" --output "$RC_OUTPUT"
python "$study/lifecycle.py" --baseline "$BASELINE_ZIP" \
  --candidate "$RC_OUTPUT/$product/public/project-chiron-v0.4.1rc1.zip" \
  --sha256 f4d44b42d827a28f0c2ebc22a526b6705aae06e6f53ae484f21f42c7075c1006 \
  --extras "$EXTRA_WHEELS"
```

이번 설치 시험은 이 Mac의 실제 stdio 연결까지 확인했다. Windows와 Ubuntu에서 같은 설치본으로 수행한 실기 결과, Claude와 Gemini 등 각 데스크톱 앱의 화면에서 호출한 결과는 미측정이다. 선택 의존성의 메타데이터는 기존에 지문을 고정한 응답을 재생했다. 공개 알파의 최신 버전은 v0.4.0이다.

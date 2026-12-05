# v0.4.1rc1 설치와 복원 검증

공개 v0.4.0 ZIP을 기준으로 같은 Mac에서 격리된 사용자 홈, 데이터 폴더와 런타임을 만들었다. 두 버전의 설치 프로그램에는 각각 해당 버전의 ZIP과 SHA-256을 넘긴다. 시험에는 합성 공고와 합성 개인 기록을 사용한다.

## 최종 후보

고정한 배포 소스는 `8d0470f1cd02d398e7fee7b6984c560d42a32746`이다. macOS 27.2.1 arm64, CPython 3.14.7에서 네트워크를 쓰지 않고 시험했다. 일반 설치 채널은 v0.4.0을 가리킨다. [빌드 결과](identity.json), [설치와 이전 결과](lifecycle.json)

| 항목 | 실측 결과 |
| --- | --- |
| 설치 파일 | 두 번 빌드한 ZIP과 wheel이 각각 바이트 단위로 일치했다. 별도 프로세스에서 키트 13개와 설치 ZIP 내부 파일 204개의 SHA-256을 재검사했다. |
| 새 설치와 업데이트 | 새 폴더에 후보를 설치하고, 별도 v0.4.0 설치를 후보로 갱신했다. 새 설치에서는 개인 DB가 만들어지지 않았다. |
| 공개 MCP | 이전 설치, 업데이트, 후보 새 설치 세 경우에 공개 stdio 도구 7개를 각각 호출했다. `장학` 검색에서 1건을 찾았고 재연결 뒤 같은 공고의 ID와 원문 URL을 읽었다. 협상한 프로토콜 버전은 `2025-11-25`다. |
| 개인 DB | 설치 직후 기존 DB의 원래 파일 해시를 확인하고 명시적으로 스키마를 7에서 9로 이전했다. 기존 17개 테이블의 정의와 행, 권한 모드 5개, 클라이언트 및 소유자 키 3개, 지원서 파일 8개가 보존됐다. |
| 개인 MCP 권한 | 기존 쓰기 키로 받은 자격 도구는 0개였다. 소유자가 자격 기록 쓰기를 승인한 뒤 같은 키에서 5개가 보였고 자격 기록 조회에 성공했다. 추가 승인 없는 읽기 키에 표시된 자격 도구는 0개였다. |
| 롤백 | 새 스키마에서 v0.4.0으로 바로 복귀하는 요청은 거절됐다. 이전 직전 백업을 빈 폴더에 복원하고 별도 보존한 지원 파일과 연결한 뒤, 이전 런타임에서 원본 DB와 지원 파일 8개를 다시 읽었다. |

오프라인 설치 ZIP의 SHA-256은 `78b92695afa7476e1684dc211cfb0e64aba9017d1ba678896f702551ae1c5fc9`이다. 이 검증에서 Windows와 Linux 설치 또는 클라이언트 앱 화면을 시험하지 않았다. 선택 의존성의 패키지 정보는 보존된 색인 응답으로 대조했다.

## 재현 방법

macOS arm64의 CPython 3.14 환경을 사용한다. 빌드에는 `pyproject.toml`에 지정된 setuptools가 필요하다. `V040_ZIP`은 [공개 v0.4.0 설치 파일](https://github.com/jhchoi0309/Project-CHIRON/releases/tag/v0.4.0)이다. `EXTRAS`는 [선택 의존성 잠금 목록](../../copilot-040/dependencies/macos-arm64-cp314.lock)에 대응하는 wheel 9개를 담은 폴더다. `PRODUCT`에는 후보 제품 커밋의 전체 SHA, `OUTPUT`에는 새 키트를 보관할 상위 폴더를 지정한다.

```sh
python verification/final-041/package/build.py --commit "$PRODUCT" --baseline "$V040_ZIP" --extras "$EXTRAS" --output "$OUTPUT"
```

`$OUTPUT/$PRODUCT`에 설치 ZIP, wheel, 클라이언트 패키지, 소스 ZIP, SBOM과 `SHA256SUMS`가 생긴다. `identity.json`의 `public_installer`에서 해당 ZIP의 SHA-256을 확인해 `RC_SHA256`에 지정한다. 같은 커밋의 기존 결과를 보존하려면 새로운 `OUTPUT`을 사용한다.

```sh
python verification/final-041/package/lifecycle.py --baseline "$V040_ZIP" --candidate "$OUTPUT/$PRODUCT/public/project-chiron-v0.4.1rc1.zip" --sha256 "$RC_SHA256" --extras "$EXTRAS"
```

## 이전 시도

`e545442`의 첫 빌드는 버전별 설치 안내 `docs/RELEASE-0.4.1rc1.md`가 제품 커밋에 빠져 설치 ZIP을 만들지 못했다. 이 시도에서 설치 시험에 사용할 설치 파일은 생성되지 않았다.

설치 안내를 담은 `34b1b75`에서는 ZIP 빌드와 Mac 설치 시험이 통과했다. 전체 문서 검사에서 README와 현재 상태표의 버전 누락을 확인해 두 파일을 고쳤다. 최종 배포 원본 `8d0470f`에서 새로 빌드하고 같은 설치와 복원 시험을 다시 실행했다.

# 2026-12-06 개발판의 로컬 설치 및 복원 검증

동결 제품 `cd41fb656b36c6058b94fc99c13a959a6ca04ac9`의 트리는 `9ae7a7d608fe888be632e214b5a37a577692dae8`다. 개발판 버전은 `0.4.2.dev0`이며 공개판은 계속 `v0.4.0`이다. 이 기록은 macOS arm64, Darwin 27.2.0, CPython 3.14.7에서 얻었다. Git 2.54.0, pip 26.2.1, setuptools 84.2.1, MCP SDK 1.30.0을 사용했다.

## 두 설치 시험의 범위

| 대상 | 원본 | 이번 검증 |
| --- | --- | --- |
| 보존한 `0.4.1rc2` | `f0e4316eaa57af48cae036535847cb187d0e6f5b` | 보존 키트의 지문 목록과 산출물 14개를 대조하고 ZIP 내 204개 파일을 확인한 [기존 재설치 및 복원 기록](rc2-recheck.json)을 사용했다. 원본 rc2를 다시 빌드하지 않았다. |
| 개발판 `0.4.2.dev0` | `cd41fb656b36c6058b94fc99c13a959a6ca04ac9` | 두 임시 저장소에서 독립 빌드한 [15개 파일의 SHA-256](reproducibility.json)이 일치했다. 새 ZIP의 209개 파일을 확인한 뒤 [설치 및 복원](lifecycle.json)을 실행했다. |

앞서 검사한 개발판 `d06d859`과 이번 보강판은 버전 문자열이 같다. 두 패키지는 제품 커밋과 아래 지문으로 구분한다. 이 폴더의 개발판 결과는 보강판에서 새로 측정했다.

두 시험 모두 공개판 `2d0d301e5824c28f29a71bdca9a28aa5c5d37fca`에서 각각 시작했다. rc2에서 개발판으로 올리는 경로는 시험하지 않았다. 신규 설치에서 개인 DB가 생성되지 않았고, 업그레이드 중 설치 프로그램이 기존 개인 DB를 건드리지 않았다. 합성 DB의 스키마를 7에서 9로 명시적으로 이전하고 백업을 검사했다. 기존 테이블 17개의 정의와 행, POSIX 권한 5곳과 키 파일 3개가 보존됐다. 쓰기 클라이언트는 승인 후 자격 도구 5개를 사용할 수 있었고 읽기 전용 클라이언트에는 노출되지 않았다. 이전 직후의 직접 롤백은 차단됐다. 이전 전 백업을 복원한 후 v0.4.0으로 돌아가 원래 데이터와 클라이언트 등록을 확인했다.

설치한 제품은 공개 MCP stdio 초기화와 도구 호출, 한글 검색 및 재연결을 확인했다. [개발판 소스 회귀 시험 8건](regression.json)은 별도 실행했다. 여기에는 DB 실패 복원과 재개방, 권한 회전·철회, stdio, 두 SDK 클라이언트의 도구 일치, 두 계정의 비공개 HTTP 인증이 포함된다. Windows·Linux의 개발판 설치, 실제 클라이언트 앱 화면 및 모델의 도구 선택은 이 기록으로 판단할 수 없다. 자격 정확도나 독립 평가를 측정한 시험도 아니다.

## 개발판 파일 지문

| 파일 | SHA-256 |
| --- | --- |
| 설치 ZIP | `656e7b797c8e6dc78737a82b8a41a419aa43d1e5e9ce49085188e953650996c5` |
| 범용 wheel | `9ec2bf1948eee51c92185c307fd10608a2b456eb14626ea04e646acfa0b1422c` |
| SHA256SUMS | `5d78902ff6bb2361c77bc85d2a9b279bf78c04c290e95a8db12a0bdb86a0d0cf` |

위 15개 파일에는 지문 목록 자체, 설치 ZIP과 wheel, 소스 ZIP, 클라이언트 패키지 7개, 제품 식별 정보, Core·런타임·선택 의존성 SBOM 3개가 포함된다. ZIP에 포함된 wheel과 클라이언트 패키지는 각각 별도 파일과 바이트가 같았다. 빌드한 파일은 검증용으로만 보관한다.

## 재현 절차

저장소의 `verification/generalization-1206/qa/` 폴더에서 시작한다. 현재 가상환경에는 위 버전의 빌드 도구와 MCP SDK 의존성을 준비한다. `BASELINE_ZIP`은 공개 v0.4.0 ZIP, `WHEELHOUSE`는 해당 ZIP의 `project-chiron/wheelhouses/macos-arm64-cp314` 폴더, `EXTRAS`는 저장소의 `verification/copilot-040/dependencies/macos-arm64-cp314.lock`과 일치하는 선택 wheel 9개가 든 폴더다. 세 환경 변수에는 절대 경로를 지정한다. 원본 rc2도 확인하려면 `RC2_KIT`에 기존 SHA256SUMS가 있는 키트 루트를 지정한다. 준비된 파일을 사용하며 네트워크로 의존성을 내려받지 않는다.

```sh
set -eu
QA=$(pwd)
ROOT=$(git rev-parse --show-toplevel)
WORK=$(mktemp -d)
git clone --quiet --no-hardlinks --no-checkout "$ROOT" "$WORK/product"
git -C "$WORK/product" checkout --quiet --detach cd41fb656b36c6058b94fc99c13a959a6ca04ac9
cd "$WORK/product"
python -I -B "$QA/regression.py" > "$WORK/regression.json"
set -- --baseline "$BASELINE_ZIP" --wheelhouse "$WHEELHOUSE" --extras "$EXTRAS"
if [ -n "${RC2_KIT:-}" ]; then set -- "$@" --rc2-kit "$RC2_KIT"; fi
python -I -B "$QA/verify.py" "$@" --output "$WORK/results"
diff -u "$QA/reproducibility.json" "$WORK/results/reproducibility.json"
```

[회귀 검사](regression.py)와 [패키지 검사](verify.py)는 제품 커밋과 트리를 확인하고 깨끗한 사본에서 실행한다. 패키지 검사는 보존된 `verification/distribution-041rc2`의 두 검증 함수를 호출한다. 개발판 검사에서는 두 모듈의 비교 대상 판본만 현재 프로세스에서 바꾼다. 원래 스크립트와 기존 결과 파일은 수정하지 않는다. 설치 기록의 운영체제와 Python 판본은 실행 환경에 따라 달라질 수 있다.

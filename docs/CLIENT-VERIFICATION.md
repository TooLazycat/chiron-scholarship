# 실제 Codex, Claude Code, Gemini CLI 검증

MacBook Air M1, Ryzen 데스크톱의 Windows 11, MSI PS63 안의 Ubuntu에서 각각 세 CLI를 시험한다. MSI의 네이티브 Windows에서도 같은 절차로 별도 신규 설치 결과를 남길 수 있다. 두 Windows 기기는 호환성 표에서 Windows 한 칸에 기기별 시도로 표시된다. WSL, Windows Server, CI, Claude 또는 Gemini의 데스크톱 앱은 해당 실기 수에 포함되지 않는다.

## v0.4.0 공식 공고로 지원 서류 준비

승인한 Work 클라이언트가 짧은 공식 URL 요청에서 `prepare_application_packet`을 골랐다. macOS에서 직접 조회는 접근 정책 확인 단계에서 중단됐다. 같은 원문을 재생한 시험에서는 회사와 직무가 생성한 파일 8개에 모두 들어갔다. 실제 사이트의 입력과 첨부는 수행하지 않았다. [공고·환경별 결과](../verification/copilot-040/final-client/README.md)

## v0.3.1 실측

2026년 12월 2일 MacBook Air M1에서 제품 `13a8d81`을 격리해 검증했다. Codex CLI 0.171.0이 공개 도구 7개를 모두 호출했고 내부 QA 공고 218개의 ID와 URL이 일치했다. Claude Code와 Gemini CLI는 이 기기의 실행 경로에서 찾지 못했다. Windows와 Ubuntu에서 받은 이번 버전의 실행 기록은 없다. 세 운영체제와 세 CLI 조합 중 **L3는 1/9, L4는 0/9**다. [Codex 원본](../verification/v031/codex.json) · [기기별 결과](../verification/v031/matrix.json)

별도 임시 프로필에서 Antigravity CLI 1.4.12로 공개 플러그인을 엄격 검사하고 설치했다. CLI를 다시 실행해 등록을 확인했다. 이 과정에서 자연어 요청이나 공고 조회는 실행하지 않았다. [Antigravity 및 데스크톱 앱 기록](../verification/v031/alternative-clients.json)

## 이전 후보의 기록

rc6 제품 `5f52167`에서 Mac Codex의 공개 도구 직접 호출을 확인했다. 이 실행에서 모델에 자연어 요청을 보낸 횟수는 0회다. [Codex 실행 기록](../verification/v030rc6/codex.json), [rc4 당시 실행 명령](https://github.com/jhchoi0309/Project-CHIRON/blob/b08e18703de026c4d1f7b39dbf9b6dd0386a0c42/docs/CLIENT-VERIFICATION.md)

2026년 12월 1일, rc4 제품 커밋 `1069369`의 MacBook Air M1에서 Codex CLI 0.171.0 공개 RPC를 다시 실행했다. 목표 9개 조합 중 L3 통과는 Mac Codex 1/9, L4 통과는 0/9다. Mac에서 Claude Code와 Gemini CLI를 찾지 못했고 Windows와 Ubuntu 여섯 칸은 이번 실행에서 미검증이다. Antigravity의 도구 목록 조회와 Work 터미널 중계의 자연어 도구 선택 1건은 별도로 기록한다. [rc4 기기별 원본 및 평가표](../verification/rc4-quality/native-matrix.json) / [추가 앱에서 관측한 결과](NATIVE-AI-CONNECTION.md) / [기존 rc1 평가표](../verification/v030rc1/client-matrix.json)

공개 표본 218건을 임시 폴더에 복원한다. 클라이언트가 공식 MCP 프로토콜로 CHIRON을 호출한 증거가 있어야 L3를 통과한다. L4 실기에서 사용할 문항은 저장된 장학 공고 하나를 검색하고 상세와 원문 근거를 읽어 ID와 공식 URL을 답하는 것이다. 모델이 실제로 받은 공고와 최종 답변이 일치해야 통과한다. 개인 모드나 7개 자연어 시나리오 전체에 관한 판정은 별도 평가 대상이다. [전체 시나리오](NATURAL-LANGUAGE-EVALUATION.md)

## 1. v0.3.3 공개 알파 장비별 실행 환경

[공통 장비 검사](DEVICE-VERIFICATION.md)를 마치면 아래 명령을 새 터미널에서 실행한다. 검증 전용 폴더에 v0.3.3 공개 태그의 제품을 따로 꺼내고 같은 OS와 CPU, 같은 Python으로 의존성과 해시 목록을 준비한다. 장비나 계정의 기본 MCP 설정을 바꿀 필요가 없다. Windows와 Ubuntu도 GitHub와 PyPI에 접근할 수 있으면 시작할 수 있다. Git, CPython 3.12 이상, venv와 시험할 실제 CLI가 필요하다.

**macOS 또는 Ubuntu**

```sh
chiron_tag=v0.3.3
chiron_lab=$(mktemp -d "$HOME/CHIRON-alpha-client.XXXXXX") || exit 1
case "$(uname -s)" in
  Darwin) chiron_py=python3.14; chiron_device=macbook-m1 ;;
  Linux)  chiron_py=python3.12; chiron_device=msi-ubuntu-vm ;;
  *) exit 1 ;;
esac
git clone --no-checkout https://github.com/jhchoi0309/Project-CHIRON.git "$chiron_lab/checkout" || exit 1
cd "$chiron_lab/checkout" || exit 1
chiron_rev=$(git rev-parse --verify "refs/tags/${chiron_tag}^{commit}") || exit 1
git checkout --detach "$chiron_rev" || exit 1
chiron_wc="$chiron_lab/native-wheelhouse"
"$chiron_py" -m venv "$chiron_lab/client-env" || exit 1
chiron_client_py="$chiron_lab/client-env/bin/python"
"$chiron_client_py" -I -B scripts/prepare_wheelhouse.py --profile mcp --output "$chiron_wc" || exit 1
"$chiron_client_py" -m pip --isolated install --no-index --only-binary=:all: --require-hashes \
  --find-links "$chiron_wc" -r "$chiron_wc/requirements.lock" || exit 1
for c in codex claude gemini; do
  "$chiron_client_py" -I -B -X utf8 scripts/verify_client_session.py --device "$chiron_device" \
    --client "$c" --commit "$chiron_rev" --output "$chiron_lab/client-$chiron_device-$c.json"
done
```

Linux 명령은 MSI PS63에서 연 Ubuntu x64 VM에서 실행한다. macOS에서는 M1 arm64용 CPython을 쓴다. `$chiron_lab`와 `$chiron_client_py` 변수는 같은 셸의 모델 시험 및 결과 비교에서도 사용한다.

**Windows PowerShell**

```powershell
$ChironDevice = 'windows-desktop' # PS63의 Windows에서는 'windows-laptop'
$ChironTag = 'v0.3.3'
$ChironLab = Join-Path $HOME ("CHIRON-alpha-client-" + [guid]::NewGuid().ToString('N'))
$null = New-Item -ItemType Directory -Path $ChironLab -ErrorAction Stop
$ChironCheckout = Join-Path $ChironLab 'checkout'
git clone --no-checkout https://github.com/jhchoi0309/Project-CHIRON.git $ChironCheckout
if ($LASTEXITCODE -ne 0) { throw 'GitHub 복제 실패' }
Set-Location -LiteralPath $ChironCheckout
$ChironRev = git rev-parse --verify "refs/tags/${ChironTag}^{commit}"
if ($LASTEXITCODE -ne 0) { throw '게시된 알파 태그를 찾지 못했습니다' }
git checkout --detach $ChironRev
if ($LASTEXITCODE -ne 0) { throw '제품 커밋 확인 실패' }
$ChironEnv = Join-Path $ChironLab 'client-env'
$ChironHouse = Join-Path $ChironLab 'native-wheelhouse'
py -3.12 -m venv $ChironEnv
if ($LASTEXITCODE -ne 0) { throw '검증 가상환경 생성 실패' }
$ChironClientPy = Join-Path $ChironEnv 'Scripts/python.exe'
& $ChironClientPy -I -B scripts/prepare_wheelhouse.py --profile mcp --output $ChironHouse
if ($LASTEXITCODE -ne 0) { throw 'Windows용 의존성 확보 실패' }
& $ChironClientPy -m pip --isolated install --no-index --only-binary=:all: --require-hashes --find-links $ChironHouse -r (Join-Path $ChironHouse 'requirements.lock')
if ($LASTEXITCODE -ne 0) { throw '고정 SDK 설치 실패' }
foreach ($c in 'codex','claude','gemini') {
    & $ChironClientPy -I -B -X utf8 scripts/verify_client_session.py --device $ChironDevice --client $c --commit $ChironRev --output (Join-Path $ChironLab "client-$ChironDevice-$c.json")
}
```

단일 커밋만 담은 내부 키트는 공개 태그를 포함하지 않을 수 있다. 이 경우 태그 조회 대신 키트와 별도로 받은 제품 SHA-1 40자리를 `chiron_rev` 또는 `$ChironRev`로 지정하고 checkout에서 읽은 `HEAD`와 대조한다. 오프라인 환경에서는 위 `git clone`의 URL을 검증 키트의 `source.git` 경로로 바꾼다. 준비자가 전달한 OS 및 Python ABI용 wheelhouse와 별도 lock 해시를 대조한 뒤 해당 폴더를 `chiron_wc` 또는 `$ChironHouse`에 지정한다. 이때 `prepare_wheelhouse.py` 한 줄과 해당 실패 검사는 생략하고 해시 검증 설치부터 이어간다.

공식 CLI 연결 사양은 2026년 12월 2일 KST에 다시 대조했다. 기본 명령으로 Codex는 계정 없이 임시 설정에서 실제 app-server를 실행한다. 로컬 모델 주소를 비활성 루프백으로 지정하고 모델 턴 호출 없이 한국어 검색, 원문, 변경 이력 등 공개 도구 7개를 호출한다. 218개 ID와 대표 URL, 접근 차단된 출처의 상태도 대조한다. Claude Code와 Gemini CLI에서는 네이티브 실행 파일 버전을 읽는다. `NATIVE_TOOL_TURN_REQUIRED`는 별도 실제 도구 호출이 필요하다는 뜻이다. `CLI_NOT_FOUND`는 현재 터미널의 `PATH`에서 해당 CLI를 실행할 수 없다는 뜻이다. 차단 결과는 JSON에 기록하고 종료 코드 1을 반환한다.

필요한 CLI가 없으면 해당 기기에서 공식 설치 방법과 지원 OS를 확인하고 사용자가 선택한 CLI만 설치한다. 버전 확인은 `codex --version`, `claude --version`, `gemini --version`이다. [Codex](https://developers.openai.com/codex/cli/) / [Claude Code](https://code.claude.com/docs/en/setup) / [Gemini CLI](https://geminicli.com/docs/get-started/installation/)

## 2. 공개 장학 공고로 실제 모델 시험

추가 과금이 없다고 사용자가 확인한 인증 방식이 있는 장비에서 실행한다. `--confirm-zero-cost`는 사용자가 이미 확인한 구독 범위나 과금이 비활성화된 테스트 계정을 뜻한다. 이 플래그가 공급자의 요금이나 예산을 설정하지는 않는다. 인증 확인이 불가능하면 기본 명령의 `BLOCKED` 결과를 보존한다.

1. 장비 안에서 클라이언트마다 빈 검증용 인증 디렉터리를 한 번 만든다. 이미 다른 용도로 쓰는 디렉터리를 지정하면 생성이 중단된다.
2. 그 장비에서 승인된 테스트 사용자로 해당 디렉터리의 공식 CLI에 로그인한다. 로그인은 사용자가 직접 한다. 테스트 프로필, API 키, 계정 설정, 출력 원문은 다른 기기로 전송할 필요가 없다. Codex의 인증 디렉터리 변수는 `CODEX_HOME`, Claude Code는 `CLAUDE_CONFIG_DIR`, Gemini CLI는 `GEMINI_CLI_HOME`이다. 다른 세션에 영향을 주지 않도록 서브셸 또는 PowerShell 블록의 임시 환경변수를 사용한다.
3. 같은 checkout에서 클라이언트 하나당 한 번 아래 명령을 실행한다. 공개 stdio 서버만 등록한다. 공식 CLI가 내보낸 답변을 메모리에서 대조하고 공유 보고서에는 공개 공고 ID, 메서드, 답변 해시와 판정만 남긴다.

**macOS, Ubuntu 예시**. `c`는 실행할 CLI 이름으로 바꾼다.

```sh
c=claude
chiron_auth="$chiron_lab/auth-$c"
"$chiron_client_py" -I scripts/verify_client_session.py prepare-profile --client "$c" --auth-dir "$chiron_auth"
# 사용할 CLI 하나에 해당하는 명령만 실행
# (export CLAUDE_CONFIG_DIR="$chiron_auth"; claude auth login)
# (export CODEX_HOME="$chiron_auth"; codex login)
"$chiron_client_py" -I -X utf8 scripts/verify_client_session.py --device "$chiron_device" \
  --client "$c" --commit "$chiron_rev" --model-session --confirm-zero-cost \
  --auth-dir "$chiron_auth" --output "$chiron_lab/model-$chiron_device-$c.json"
```

**Windows PowerShell 예시**

```powershell
$c = 'claude'
$ChironAuth = Join-Path $ChironLab "auth-$c"
& $ChironClientPy -I scripts/verify_client_session.py prepare-profile --client $c --auth-dir $ChironAuth
# Claude Code 모범 예시. Codex는 CODEX_HOME과 codex login을 사용
& {
  $old = $env:CLAUDE_CONFIG_DIR
  try { $env:CLAUDE_CONFIG_DIR = $ChironAuth; claude auth login }
  finally { $env:CLAUDE_CONFIG_DIR = $old }
}
& $ChironClientPy -I -X utf8 scripts/verify_client_session.py --device $ChironDevice --client $c --commit $ChironRev --model-session --confirm-zero-cost --auth-dir $ChironAuth --output (Join-Path $ChironLab "model-$ChironDevice-$c.json")
```

Gemini의 개인 Google 로그인은 Google의 2026년 6월 18일 변경 공지 적용 대상이다. 과금 비활성 상태의 기존 AI Studio 테스트 프로젝트를 사용하도록 승인받았다면 `--client gemini`로 프로필을 만들고 모델 명령에 `--prompt-free-gemini-key`를 추가한다. 로컬 터미널의 비표시 입력에만 입력한다. 부모 셸의 API 키는 자동 상속하지 않는다. 프로젝트 결제 상태가 불명확하면 이 단계를 보류한다. [Google 계정 정책](https://developers.google.com/gemini-code-assist/docs/deprecations/code-assist-individuals) / [Gemini 인증](https://geminicli.com/docs/get-started/authentication/) / [요금과 할당량](https://geminicli.com/docs/resources/quota-and-pricing/)

Codex는 read-only 실행에서 실제 모델의 최종 텍스트를 읽는다. Claude Code는 `--strict-mcp-config`, `--tools ""`와 `-p --output-format json`을 사용한다. Gemini는 프로젝트에 CHIRON stdio 서버를 지정하고 `--allowed-mcp-server-names` 및 `-p --output-format json`을 사용한다. 호스트 권한 및 도구 승인 절차는 유지한다. 자동 모드에서 도구 승인 창이 필요하면 새 출력 파일명과 `--interactive`를 지정한다. 화면에서 표시되는 동일 질문을 입력하고 요청된 공개 조회만 승인한 뒤 CLI를 종료한다. 이때 실제 호출은 L3로 기록하고, 자동 수집되지 않은 최종 답변은 L4 `PARTIAL`로 둔다. [Codex 앱 서버](https://developers.openai.com/codex/app-server/) / [Claude 명령](https://code.claude.com/docs/en/cli-reference) / [Gemini 명령](https://geminicli.com/docs/cli/headless/)

## 3. 같은 커밋의 9칸 평가표

각 장비에서 `client-*.json`과 실행한 `model-*.json`만 Mac의 새 폴더 `$chiron_lab/client-results/`에 모은다. 다른 장비에서 만든 SDK 진단, 합성 시나리오 또는 기존 버전 보고서는 입력에 포함하지 않는다. 새 평가표 파일은 입력 디렉터리 밖에 둔다.

```sh
"$chiron_client_py" -I -X utf8 scripts/verify_client_session.py matrix \
  --commit "$chiron_rev" --output "$chiron_lab/client-matrix.json" "$chiron_lab"/client-results/*.json
```

`l3_passed/9`, `l4_passed/9`와 운영체제별 세 번의 결과를 확인한다. 뒤에 `--require-all`을 붙이면 한 칸이라도 L3와 L4 기준에 미달할 때 종료 코드 1을 반환한다. 같은 칸에 성공과 실패가 모두 있으면 `PARTIAL`로 기록해 각 시도를 다시 확인할 수 있다. 이 표는 지정 장비에서 팀원이 실행해 전달한 결과를 대조한다. 하드웨어 원격 인증이나 클라이언트 공급자의 서명을 보증하는 방식은 아니다.

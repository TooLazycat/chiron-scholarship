# CHIRON 실장비 검증

## 개발 장비 운영

MacBook Air M1이 v0.3.0 공통 코드의 주 개발 환경입니다. 8GB 메모리를 고려해 개발, 회귀, Git과 패키징을 Mac에서 순서대로 진행합니다. Ryzen Windows 데스크톱은 실제 HTTPS와 REST, MCP, 장시간 운영 및 복구 검증에 씁니다. MSI PS63의 Windows와 Ubuntu VM은 신규 설치와 운영체제별 제약을 검증합니다. 같은 커밋과 평가 자료를 사용해 공개 또는 합성 JSON 결과를 비교합니다. 운영체제별 Core를 따로 관리하지 않습니다. 현재 후보는 [v0.3.0rc2 릴리스](RELEASE-0.3.0rc2.md)의 소스와 wheel 해시로 시험합니다. 아래에 고정한 키트와 명령은 보존한 v0.2.2rc2를 재현합니다.

개발과 실기 검증은 같은 제품 커밋에서 진행합니다. Mac에서 만든 검증 키트와 공개 평가 자료를 각 장비에 전달합니다. GitHub 접속, PC 간 원격 접속, 계정 또는 DB 복사 없이 실행할 수 있습니다.

키트의 `START-HERE.md`로 처음 복제했다면 아래에서 만든 `checkout/docs/DEVICE-VERIFICATION.md`를 여세요. 클라이언트별 절차는 같은 폴더의 `CLIENT-VERIFICATION.md`에 있습니다.

공통 제품 커밋은 `0c9a6a1`입니다. GitHub에 올라간 최신 문서의 커밋과 장비에서 사용하는 제품 커밋은 각각 기록됩니다. 첫 실행에 사용할 ZIP 해시와 M1에서 확인한 항목은 [실장비 결과](../verification/rc2/README.md)에서 찾을 수 있습니다.

| 실행 위치 | 역할 인수 | 필수 측정 |
| --- | --- | --- |
| MacBook Air M1, macOS arm64 | `mac` | 엔진 전체 회귀, 새 설치, 표본 218쌍, stdio, REST, Streamable HTTP |
| Ryzen 5 5600X 데스크톱, Windows 11 x64 | `desktop` | 위 공통 항목, 대학 직접 HTTPS 두 패널, 합성 수집기 복구, 동시 읽기와 쓰기 및 중단 복구 |
| MSI PS63 노트북, Windows 11 x64 | `laptop` | 기존 개발 설치와 분리된 새 설치, 한글과 공백이 있는 자료 경로, 공통 항목 |
| MSI PS63 안의 Ubuntu x64 게스트 | `ubuntu-vm` | Ubuntu 사용자 공간의 독립 설치와 공통 항목. VM 판별 결과 포함 |

Windows 버전이 확인되지 않은 장비에서는 먼저 `winver`를 실행하세요. Windows 11 워크스테이션, Ubuntu VM 여부, CPU 아키텍처를 확인합니다. Windows Server, WSL 및 CI에는 해당 실장비 역할을 부여하지 않습니다. Ubuntu 게스트에서는 물리 호스트 기종을 읽을 수 없어 MSI에서 VM을 열었다는 운영자 확인이 필요합니다.

## 1. 각 장비에 가져올 파일

비공개 검증 키트 `CHIRON-v0.2.2rc2-device-kit.zip`과 별도 전달된 ZIP SHA-256을 준비합니다. ZIP에는 `DEVICE-KIT.json`, 소스 객체를 담은 `source.git/`, 범용 wheel `wheels/project_chiron-0.2.2rc2-py3-none-any.whl`, Mac CPython 3.14 전용 `macos-arm64-cp314/`가 있습니다. Git, Python 3.12 이상, Python venv가 필요합니다. 전체 플러그인 회귀 시험에는 Node.js도 필요합니다. 각 장비에서 `node --version`을 확인하세요. Mac용 포함 키트를 사용하려면 arm64 CPython 3.14를 선택합니다. Windows와 Ubuntu는 같은 Python 부 버전으로 비교하면 해석하기 쉽습니다. Python 버전, SQLite 버전 및 SDK 버전은 각 보고서에 기록됩니다. 개발 PC의 작업 폴더, 홈 디렉터리 또는 개인 DB를 복사할 필요가 없습니다.

아래 명령은 다운로드한 ZIP 경로와 SHA-256을 입력받습니다. 기존 시험 기록을 보존하기 위해 새 작업 폴더에서 시작합니다. 키트를 신뢰할 수 있는 담당자에게서 직접 전달받고 ZIP SHA-256을 먼저 대조하세요. `DEVICE-KIT.json`의 커밋과 wheel SHA-256은 이 검증된 ZIP의 값을 사용합니다.

### MacBook Air M1

터미널에서 실행합니다. `python3.14`가 없으면 기존 Python 공식 설치본 중 CPython 3.14 arm64를 선택하세요. Git을 설치하면 `git --version`로 확인할 수 있습니다.

```sh
git --version
python3.14 -c 'import platform; print(platform.python_version(), platform.machine())'
printf '검증 ZIP의 전체 경로: '; read -r chiron_zip
printf '전달받은 ZIP SHA-256: '; read -r chiron_zip_hash
python3.14 -I -c 'import hashlib,sys; f=open(sys.argv[1],"rb"); sys.exit(0 if hashlib.file_digest(f,"sha256").hexdigest()==sys.argv[2].strip().lower() else "ZIP SHA-256 mismatch")' "$chiron_zip" "$chiron_zip_hash" || exit 1
chiron_lab="$HOME/CHIRON-Lab-rc2"
mkdir "$chiron_lab" || exit 1
python3.14 -m zipfile -e "$chiron_zip" "$chiron_lab/kit" || exit 1
chiron_kit="$chiron_lab/kit"
chiron_rev=$(python3.14 -I -c 'import json,sys;print(json.load(open(sys.argv[1]))["commit"])' "$chiron_kit/DEVICE-KIT.json") || exit 1
chiron_wsha=$(python3.14 -I -c 'import json,sys;print(json.load(open(sys.argv[1]))["wheel_sha256"])' "$chiron_kit/DEVICE-KIT.json") || exit 1
git clone --no-local "$chiron_kit/source.git" "$chiron_lab/checkout" || exit 1
cd "$chiron_lab/checkout" || exit 1
git switch --detach "$chiron_rev" || exit 1
git fsck --full || exit 1
chiron_wc="$chiron_kit/macos-arm64-cp314"
chiron_lock=$(python3.14 -I -c 'import json,sys;print(json.load(open(sys.argv[1]))["macos_lock_sha256"])' "$chiron_kit/DEVICE-KIT.json") || exit 1
python3.14 -I -X utf8 scripts/verify_device.py run --role mac --commit "$chiron_rev" \
  --wheel "$chiron_kit/wheels/project_chiron-0.2.2rc2-py3-none-any.whl" --wheel-sha256 "$chiron_wsha" \
  --wheelhouse "$chiron_wc" --lock-sha256 "$chiron_lock" --output "$chiron_lab/mac.json"
```

### Windows 데스크톱과 MSI PS63

각 장비에서 별도로 PowerShell을 엽니다. Python Launcher `py -3.12`와 Git이 동작해야 합니다. 아래 첫 부분은 두 장비에서 같습니다. 시스템 실행 정책 변경, 관리자 PowerShell, WSL 관련 설정은 필요하지 않습니다.

```powershell
git --version
py -3.12 -c "import platform; print(platform.python_version(), platform.machine())"
if ($LASTEXITCODE -ne 0) { throw 'CPython 3.12 x64를 준비하세요' }
$ChironZip = Read-Host '검증 ZIP의 전체 경로'
$ChironZipHash = (Read-Host '전달받은 ZIP SHA-256').Trim()
if ((Get-FileHash -Algorithm SHA256 -LiteralPath $ChironZip).Hash -ne $ChironZipHash) { throw 'ZIP SHA-256 불일치' }
$ChironLab = Join-Path $env:USERPROFILE 'CHIRON-Lab-rc2'
if (Test-Path -LiteralPath $ChironLab) { throw '기존 시험 폴더를 보존하고 새 폴더명을 지정하세요' }
New-Item -ItemType Directory -Path $ChironLab | Out-Null
$ChironKit = Join-Path $ChironLab 'kit'
Expand-Archive -LiteralPath $ChironZip -DestinationPath $ChironKit
$ChironPin = Get-Content -Raw -Encoding UTF8 (Join-Path $ChironKit 'DEVICE-KIT.json') | ConvertFrom-Json
$ChironSrc = Join-Path $ChironLab 'checkout'
git clone --no-local (Join-Path $ChironKit 'source.git') $ChironSrc
if ($LASTEXITCODE -ne 0) { throw '로컬 Git 복제 실패' }
Set-Location -LiteralPath $ChironSrc
git switch --detach $ChironPin.commit
if ($LASTEXITCODE -ne 0) { throw '커밋 확인 실패' }
git fsck --full
if ($LASTEXITCODE -ne 0) { throw 'Git 객체 검사 실패' }
$ChironWheel = Join-Path $ChironKit 'wheels/project_chiron-0.2.2rc2-py3-none-any.whl'
$ChironHouse = Join-Path $ChironLab 'win-x64-cp312'
py -3.12 scripts/prepare_wheelhouse.py --profile mcp --output $ChironHouse
if ($LASTEXITCODE -ne 0) { throw 'Windows 의존성 확보 실패' }
$ChironLock = (Get-FileHash -Algorithm SHA256 (Join-Path $ChironHouse 'requirements.lock')).Hash
```

`prepare_wheelhouse.py`는 해당 기기의 ABI에 맞는 wheel만 공식 PyPI에서 받아 게시자 해시와 비교하고, 전이 의존성까지 고정한 뒤 오프라인 설치 가능성을 확인합니다. 이미 같은 Windows x64, 같은 Python 부 버전용으로 검증한 키트를 전달받았다면 마지막 두 줄의 다운로드 단계 대신 `$ChironHouse`에 그 폴더를, `$ChironLock`에 별도 전달받은 lock 해시를 지정하세요. Mac용 의존성을 Windows나 Ubuntu에 복사할 수 없습니다.

**데스크톱**에서 다음을 실행합니다. 기본 부하는 30초입니다. 처음부터 24시간 운영 시험을 진행할 때는 명령에 `--soak-hours 24`를 추가하세요. 공통 검사와 실제 대학 요청을 마친 뒤 임시 DB에서 합성 읽기, 쓰기 및 강제 종료 후 복구를 실행합니다. 이 24시간은 대학에 계속 요청한 시간과 별개입니다. 프로세스 실행 중 절전이나 재부팅이 일어나면 마지막으로 저장한 단계와 경과 시간만 인정합니다.

```powershell
py -3.12 -I -X utf8 scripts/verify_device.py run --role desktop --commit $ChironPin.commit --wheel $ChironWheel --wheel-sha256 $ChironPin.wheel_sha256 --wheelhouse $ChironHouse --lock-sha256 $ChironLock --output (Join-Path $ChironLab 'desktop.json')
```

**MSI PS63의 Windows**에서 아래를 실행합니다. 장비에 CHIRON이 남아 있더라도 새 임시 폴더, 전용 가상환경, 공개 표본 DB를 만듭니다. 기존 클라이언트 설정은 이 설치 대상에 포함되지 않습니다.

```powershell
py -3.12 -I -X utf8 scripts/verify_device.py run --role laptop --commit $ChironPin.commit --wheel $ChironWheel --wheel-sha256 $ChironPin.wheel_sha256 --wheelhouse $ChironHouse --lock-sha256 $ChironLock --output (Join-Path $ChironLab 'laptop.json')
```

### Windows 데스크톱에서 실시간 수집 변화를 하루 동안 관찰하기

위의 24시간 합성 부하 시험과 함께 실제 게시판의 시간대별 도달 여부가 필요하면, 아래 명령을 별도 PowerShell 창에서 실행합니다. 먼저 위 Windows 공통 준비 절차의 변수와 [클라이언트 검증 안내](CLIENT-VERIFICATION.md)의 테스트용 `$ChironClientPy`를 준비하세요. 서울대 지구환경과학부 한 게시판에 대해 처음과 6, 12, 18, 24시간 뒤의 관측을 남깁니다. 각 회차는 자체 요청 예산과 robots 및 TLS 정책을 적용합니다. 조회 실패 또는 접근 중단 신호가 들어오면 해당 JSON을 남기고 종료합니다. 이 기록으로는 다섯 관측 시점 사이의 서버 가동 여부를 알 수 없습니다.

```powershell
Set-Location -LiteralPath $ChironSrc
if ((git rev-parse HEAD) -ne $ChironPin.commit) { throw '검증 커밋 불일치' }
$ChironWindow = Join-Path $ChironLab ('live-window-' + (Get-Date -Format 'yyyyMMdd-HHmmss'))
New-Item -ItemType Directory -Path $ChironWindow -ErrorAction Stop | Out-Null
$ChironStart = [DateTime]::UtcNow
foreach ($i in 0..4) {
    $wait = ($ChironStart.AddHours(6 * $i) - [DateTime]::UtcNow).TotalSeconds
    if ($wait -gt 0) { Start-Sleep -Seconds ([int][Math]::Ceiling($wait)) }
    $out = Join-Path $ChironWindow ("observation-{0}.json" -f $i)
    & $ChironClientPy -I scripts/verify_environment.py --source benchmarks/fieldwork/snu/source.json --rule benchmarks/fieldwork/snu_validated_rule.json --sdk-python $ChironClientPy --strict-chain --output $out
    if ($LASTEXITCODE -ne 0) { break }
}
```

### MSI PS63의 Ubuntu 가상머신

이미 설치되어 사용 승인을 받은 로컬 가상화 프로그램에서 새 **Ubuntu 24.04 LTS amd64** 게스트를 만듭니다. 예를 들어 16 GB 호스트에서 vCPU 2개, RAM 4 GB, 새 동적 가상 디스크 40 GB로 시작할 수 있습니다. 기기의 남은 공간을 확인하세요. Ubuntu 설치 ISO와 서명된 체크섬은 공식 배포처에서 받습니다. ISO를 가상 DVD에 연결하고 설치 대상에는 방금 만든 빈 가상 디스크만 연결합니다. PC 물리 디스크와 기존 Windows 파티션은 게스트에 연결하지 않습니다. [Ubuntu 공식 배포](https://releases.ubuntu.com/24.04/) / [ISO 검증](https://ubuntu.com/tutorials/how-to-verify-ubuntu)

기존 기본 NAT 네트워크를 사용하면 게스트에서 대학과 PyPI에 나갈 수 있습니다. 포트 전달, 브리지 공개, SSH, 호스트 폴더 전체 공유는 이 시험 절차에 포함되지 않습니다. 이미 사용 중인 적절한 VM 프로그램이 없거나 호스트 가상화 기능, 부팅 보안 정책 변경이 필요하면 VM 단계는 `BLOCKED`로 두고 Windows 시험을 계속합니다. [Microsoft의 VM 세대별 지원 조건](https://learn.microsoft.com/en-us/windows-server/virtualization/hyper-v/plan/Should-I-create-a-generation-1-or-2-virtual-machine-in-hyper-v)

게스트로 가져갈 자료는 키트 ZIP과 검증값뿐입니다. 승인된 이동식 볼륨 또는 가상 DVD로 전달합니다. Mac에서 데이터 전용 ISO가 필요하면 빈 폴더에 키트만 복사하고 `hdiutil makehybrid -iso -joliet -o CHIRON-input.iso 그폴더`로 만듭니다. 게스트에서 Git과 Ubuntu 24.04 기본 CPython 3.12를 사용합니다. 깨끗한 게스트에 venv 도구가 없을 때 아래 패키지 설치는 **게스트 안에서만** 수행합니다.

```sh
sudo apt update && sudo apt install git python3-venv python3-pip
python3 --version
systemd-detect-virt --vm
```

게스트 터미널에서 실행합니다. 가상 DVD가 읽기 전용이어도 시험 폴더는 게스트 홈에 생성됩니다.

```sh
printf '검증 ZIP의 전체 경로: '; read -r chiron_zip
printf '전달받은 ZIP SHA-256: '; read -r chiron_zip_hash
python3 -I -c 'import hashlib,sys; f=open(sys.argv[1],"rb"); sys.exit(0 if hashlib.file_digest(f,"sha256").hexdigest()==sys.argv[2].strip().lower() else "ZIP SHA-256 mismatch")' "$chiron_zip" "$chiron_zip_hash" || exit 1
chiron_lab="$HOME/CHIRON-Lab-rc2"
mkdir "$chiron_lab" || exit 1
python3 -m zipfile -e "$chiron_zip" "$chiron_lab/kit" || exit 1
chiron_kit="$chiron_lab/kit"
chiron_rev=$(python3 -I -c 'import json,sys;print(json.load(open(sys.argv[1]))["commit"])' "$chiron_kit/DEVICE-KIT.json") || exit 1
chiron_wsha=$(python3 -I -c 'import json,sys;print(json.load(open(sys.argv[1]))["wheel_sha256"])' "$chiron_kit/DEVICE-KIT.json") || exit 1
git clone --no-local "$chiron_kit/source.git" "$chiron_lab/checkout" || exit 1
cd "$chiron_lab/checkout" || exit 1
git switch --detach "$chiron_rev" || exit 1
git fsck --full || exit 1
chiron_wc="$chiron_lab/linux-x64-cp312"
python3 scripts/prepare_wheelhouse.py --profile mcp --output "$chiron_wc" || exit 1
chiron_lock=$(python3 -I -c 'import hashlib,sys; print(hashlib.file_digest(open(sys.argv[1],"rb"),"sha256").hexdigest())' "$chiron_wc/requirements.lock") || exit 1
python3 -I -X utf8 scripts/verify_device.py run --role ubuntu-vm --commit "$chiron_rev" \
  --wheel "$chiron_kit/wheels/project_chiron-0.2.2rc2-py3-none-any.whl" --wheel-sha256 "$chiron_wsha" \
  --wheelhouse "$chiron_wc" --lock-sha256 "$chiron_lock" --output "$chiron_lab/ubuntu-vm.json"
```

Ubuntu에서도 미리 같은 OS, CPU 및 Python ABI에서 검증하여 전달받은 wheelhouse와 별도 lock 해시를 지정하면 다운로드 단계를 생략할 수 있습니다.

### 수집기 수정 후 장비 간 전달

Mac에서 상세 필드나 페이지 이동을 수정할 때는 개발 checkout에서 `python3.14 -m unittest tests.test_notice_details tests.test_pagination_rc2 -v`로 실패 단계를 먼저 재현합니다. 데스크톱에서 규칙 복구를 수정할 때는 같은 checkout에서 `py -3.12 -m unittest tests.test_collector_repair_022 tests.test_jobs_repair -v`로 격리 시험을 시작합니다. 독립 대학 정답 파일은 수집기 입력으로 전달하지 않습니다. 수정이 끝나면 새 검증 커밋과 그 커밋의 wheel을 묶고 네 장비에서 같은 키트로 비교합니다. 이전 커밋의 보고서는 해당 시점의 결과로 보관합니다.

## 2. 실제 AI 클라이언트 9개 조합

위 자동 시험의 `stdio`와 `http`는 SDK가 요청한 결과입니다. MacBook, Windows 데스크톱, Ubuntu VM의 각 운영체제에서 Codex, Claude Code, Gemini CLI를 개별 실행합니다. MSI의 네이티브 Windows는 별도의 깨끗한 설치 재현 장비로 사용합니다. 클라이언트 설치 확인, 실제 도구 호출(L3), 자연어 요청에 따른 모델의 도구 선택(L4)과 합성 프로필 범위는 [실제 클라이언트 시험 절차](CLIENT-VERIFICATION.md)를 따릅니다. 계정이나 모델 사용 권한이 없으면 해당 셀에 차단 원인을 남깁니다.

## 3. 결과 비교와 중단 복구

장비별 JSON의 `schema`는 `chiron.device/1`입니다. `host`는 OS와 실장비 판별, `inputs`는 평가 자료별 SHA-256, `stages`는 단계별 상태와 소요 시간입니다. 직접 HTTPS 단계의 `schools`에는 각 대학의 첫 실패 단계 및 출처 응답이, `metrics`에는 분자와 분모가 남습니다. 데스크톱에서 관리 설치가 실패해도 부트스트랩 Python으로 수행한 수집과 합성 복구 시도는 따로 기록합니다.

결과 JSON만 Mac의 `CHIRON-Lab-rc2` 폴더로 모읍니다. USB나 이미 승인된 로컬 전달 방법을 사용하세요. 하루 부하 시험이 끝나기 전에 공유하려면 결과 파일의 `status`가 `RUNNING`인지 확인합니다. 완료한 보고서 4개가 모이면 checkout에서 비교합니다.

```sh
chiron_lab="$HOME/CHIRON-Lab-rc2"
cd "$chiron_lab/checkout" || exit 1
python3.14 -I scripts/verify_device.py compare "$chiron_lab/mac.json" "$chiron_lab/desktop.json" \
  "$chiron_lab/laptop.json" "$chiron_lab/ubuntu-vm.json" --output "$chiron_lab/comparison.json"
```

일부 장비만 도착하면 해당 파일만 인수로 전달하세요. 누락 장비는 `NOT_TESTED`입니다. 커밋, 신규 대학 정답, 기존 회귀 대학 정답, 독립 공고의 원문 대조 자료, 원래 10개교 명단, 기존 218개 공고 ID 자료의 지문이 다른 보고서는 비교에서 거절합니다. 호스트별 의존성 lock과 범용 CHIRON wheel의 지문을 따로 확인할 수 있습니다. 장비 결과 파일은 서명된 원격 증명이 아니므로 원본 파일을 직접 전달한 팀원과 기기를 기록해 두세요.

- `CHECKOUT_HAS_LOCAL_CHANGES`는 파일을 지우지 말고 키트에서 새 폴더로 다시 복제합니다. `COMMIT_MISMATCH`는 신뢰한 키트의 커밋으로 checkout했는지 확인합니다.
- `INSTALL_REQUIRED`는 앞선 `install` 결과를 확인합니다. Python ABI, wheel 이름과 SHA, `requirements.lock` 해시, 해당 플랫폼에 맞는 native wheel 유무를 대조합니다. 실행 중 정책 변경으로 해결하지 않습니다.
- `BLOCKED`는 해당 단계에서 확인할 수 없는 상태입니다. 대학의 DNS, TLS 또는 robots 오류는 공고 0건으로 해석하지 않습니다. `direct_independent`와 `direct_regression`에는 전체 분모와 원문 확인 범위가 남습니다.
- 기존 결과 파일은 덮어쓰지 않습니다. 재시험은 같은 커밋과 새 출력 파일명을 지정합니다. 출력 파일에는 민감한 토큰, 실제 사용자 경험, 홈 경로, 하드웨어 일련번호 또는 DB 파일이 들어가지 않습니다.
- 공통 검사에서 소켓은 `127.0.0.1`의 임시 포트만 사용합니다. 로컬 평가를 마친 뒤 추가 GitHub Actions가 필요하면 범위와 예상 무료 사용량을 확인하여 별도로 승인합니다.

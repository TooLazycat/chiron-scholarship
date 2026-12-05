# CHIRON 실장비 검증

## v0.4.0 공개 알파

새 장비는 v0.4.0 설치 ZIP의 지문과 태그 커밋을 확인한 뒤 OS, CPU, Python, 설치 경로와 승인한 클라이언트를 기록한다. 실제 서류 검증에서는 회사명과 직무가 PDF와 DOCX에 남는지도 확인한다. [v0.4.0 설치와 지원 범위](RELEASE-0.4.0.md), [제품 커밋별 장비 시험](../verification/copilot-040/final-release/native-2d0d301.json)

## v0.3.3 공개 알파

이전 공개판 장비 시험을 재현할 때에는 [v0.3.3 설치 안내](RELEASE-0.3.3.md)에 따라 공개 ZIP과 태그의 커밋을 확인한다. 클라이언트 시험은 [동일 태그에서 실행하는 장비별 명령](CLIENT-VERIFICATION.md#1-v033-공개-알파-장비별-실행-환경)을 사용한다. 결과에는 OS, CPU, Python 버전과 설치 파일의 SHA-256을 남긴다. 아래의 `run-031` 명령과 내부 QA 키트는 v0.3.1 제품을 재현할 때 사용한다.

## v0.3.1 Public Alpha

검증 담당자는 GitHub의 최신 검증용 main을 새 폴더에 복제하거나, 팀에서 전달받은 v0.3.1 장비 키트를 새 폴더에 푼다. 검증기는 제품 커밋의 깨끗한 사본을 만들어 그 안에서만 실행한다. 고정 제품은 `13a8d814a75d58b34c5c038f580eb86c543a6747`다. [제품과 배포 지문](../verification/v031/frozen-product.json)

공식 공개 설치본은 합성 공고 한 건으로 시작한다. 장비 시험에는 팀에서 전달한 218건의 QA wheel과 배포 담당자가 기록한 SHA-256이 필요하다. 같은 버전과 같은 파일명을 써도 두 wheel은 구분한다.

### 장비별 자연어 요청

| 장비 | 에이전트에 전달할 요청 |
|---|---|
| Ryzen 5600X 데스크톱 Windows 11 x64 | https://github.com/jhchoi0309/Project-CHIRON 의 v0.3.1 장비 안내로 이 데스크톱을 격리 검증해 줘. QA wheel을 확인하고 공식 게시판 한 곳을 직접 수집해. 전체 경로가 통과하면 패널을 확대하고 결과 JSON을 남겨 줘. |
| MSI PS63 네이티브 Windows 11 x64 | https://github.com/jhchoi0309/Project-CHIRON 의 v0.3.1 장비 안내에 따라 이 PS63의 신규 설치, 데이터 218건과 MCP, REST를 별도 임시 환경에서 확인하고 JSON을 남겨 줘. |
| MSI PS63에서 직접 연 Ubuntu x64 VM | https://github.com/jhchoi0309/Project-CHIRON 의 v0.3.1 장비 안내에 따라 내가 PS63에서 연 이 Ubuntu VM에서 격리 설치와 통신, 회귀를 확인하고 JSON을 남겨 줘. |

### GitHub와 내부 QA wheel로 실행

Git, 일반 64비트 CPython 3.12 이상, pip, venv, Node.js를 준비한다. 새로운 상위 폴더의 `qa/` 안에 팀이 전달한 `project_chiron-0.3.1-py3-none-any.whl`을 둔다. 아래 clone 명령은 장비마다 한 번 사용한다. PyPI에 접속할 수 있다면 설치 관리자가 같은 OS, CPU와 Python에 맞는 의존성을 받는다.

**Ryzen Windows PowerShell**

```powershell
git clone https://github.com/jhchoi0309/Project-CHIRON.git chiron-031-desktop
Set-Location chiron-031-desktop
py -3.12 -I -B scripts/verify_device.py run-031 --role desktop --wheel ../qa/project_chiron-0.3.1-py3-none-any.whl --expand --output ../031-desktop.json
```

**MSI PS63 Windows PowerShell**

```powershell
git clone https://github.com/jhchoi0309/Project-CHIRON.git chiron-031-laptop
Set-Location chiron-031-laptop
py -3.12 -I -B scripts/verify_device.py run-031 --role laptop --wheel ../qa/project_chiron-0.3.1-py3-none-any.whl --output ../031-laptop.json
```

**MSI PS63의 Ubuntu 게스트**

```sh
git clone https://github.com/jhchoi0309/Project-CHIRON.git chiron-031-ubuntu
cd chiron-031-ubuntu || exit 1
python3 -I -B scripts/verify_device.py run-031 --role ubuntu-vm --msi-host-attested --wheel ../qa/project_chiron-0.3.1-py3-none-any.whl --output ../031-ubuntu.json
```

`--msi-host-attested`는 소유자가 실제 해당 기기에서 실행한 VM에만 사용한다. 출력은 체크아웃 밖의 새 파일이어야 한다. 장비 식별이 틀리면 검증을 중단한다.

### 팀 장비 키트로 오프라인 검증

배포 담당자가 전한 장비 키트의 SHA-256을 `Get-FileHash -Algorithm SHA256` 또는 `sha256sum`으로 대조한 후 압축을 푼다. 시작 폴더는 `source.git`, `wheels`, `quality`가 있는 디렉터리다. 키트의 wheel은 플랫폼 공통 Python 패키지다. 동봉된 의존성은 M1의 CPython 3.14용이다. 다음 명령으로 같은 OS 및 Python ABI의 연결 가능한 준비 장비에서 전이 의존성을 모으고 잠금 파일과 함께 검증 장비로 복사한다.

```sh
git clone --no-local source.git product-031
python3 -B product-031/scripts/prepare_wheelhouse.py --profile mcp --output native-wheelhouse
```

Windows에서는 위의 두 번째 명령을 `py -3.12 -B product-031/scripts/prepare_wheelhouse.py --profile mcp --output native-wheelhouse`로 실행한다. 같은 장비에서 준비했다면 아래처럼 lock SHA를 계산한다. 옮겨 받은 폴더라면 준비자가 전달한 원래 지문을 먼저 대조한다.

```powershell
$ChironLock = (Get-FileHash native-wheelhouse/requirements.lock -Algorithm SHA256).Hash.ToLowerInvariant()
py -3.12 -IB quality/scripts/verify_device.py run-031 --source source.git --role desktop --expand --wheel wheels/project_chiron-0.3.1-py3-none-any.whl --wheelhouse native-wheelhouse --lock-sha256 $ChironLock --output ../031-desktop-offline.json
```

PS63 Windows에서는 `--role laptop`을 사용하고 `--expand`를 빼며 출력 경로를 `../031-laptop-offline.json`으로 지정한다.

```sh
chiron_lock=$(sha256sum native-wheelhouse/requirements.lock | cut -d ' ' -f 1)
python3 -IB quality/scripts/verify_device.py run-031 --source source.git --role ubuntu-vm --msi-host-attested --wheel wheels/project_chiron-0.3.1-py3-none-any.whl --wheelhouse native-wheelhouse --lock-sha256 "$chiron_lock" --output ../031-ubuntu-offline.json
```

Mac에서는 CPython 3.14, `--role mac`, 키트의 `macos-arm64-cp314` 폴더를 사용한다. 장비별 JSON에는 설치와 기존 데이터 ID, 저장 공고를 조회한 두 MCP 전송, REST 및 회귀가 별도로 남는다. 외부 접속이 필요한 실제 수집은 `registered_pilot`에 기록한다. DNS, TLS, robots 정책, 첫 두 목록 페이지, 상세 최대 3건과 첨부 최대 2건, 마감과 자격 근거, SQLite 저장, 실제 stdio 조회까지 확인한 뒤에만 패널을 확대한다. 외부 MCP 응답이나 보관 자료를 재생해 얻은 결과를 이 경로에 더하지 않는다. 실기 결과는 제공된 장비의 수만큼만 집계한다.

```sh
python3 -IB scripts/verify_device.py compare ../031-desktop.json ../031-laptop.json ../031-ubuntu.json --output ../031-device-matrix.json
```

검증 기록을 보관할 때는 제품 커밋, 배포 wheel, 입력과 검증 도구 지문을 함께 확인한다. rc6 당시의 도구와 결과 재현에는 [rc6 고정 검증본](https://github.com/jhchoi0309/Project-CHIRON/tree/cc2b4fda073a9242999e139936ba585f33ad95ec)을 사용한다.

## rc6 당시의 동결 제품

제품 커밋은 `5f521673f6cac8a7c589b3e29e54101fb37fbc8b`이다. 새 검증 도구는 GitHub main 또는 새로 만든 rc6 내부 장비 키트에서 실행한다. 도구가 제품 커밋을 로컬 Git에서 꺼내 별도 임시 폴더에 설치한다. rc6 검증 당시 공개 설치 채널은 rc2였다. [제품 근거](../verification/v030rc6/README.md), [배포 파일별 지문](../verification/v030rc6/distribution.json)

### 장비에 그대로 보낼 요청

| 장비 | AI 에이전트에 보낼 문장 |
|---|---|
| Ryzen 5600X Windows 데스크톱 | https://github.com/jhchoi0309/Project-CHIRON 에서 docs/DEVICE-VERIFICATION.md를 읽고 rc6 내부 QA wheel로 이 Ryzen Windows 11 데스크톱을 격리 검증해 줘. 등록 게시판 한 곳의 직접 HTTPS 과정을 기록하고 첫 시험이 통과한 경우에만 기존 및 신규 대학 패널을 실행한 뒤 결과 JSON을 남겨 줘. |
| MSI PS63 Windows 노트북 | https://github.com/jhchoi0309/Project-CHIRON 에서 rc6 고정 제품으로 이 PS63 네이티브 Windows 11의 신규 설치, 기존 218개 공고, REST, MCP, 회귀를 임시 사용자 환경에서 시험하고 별도 JSON을 남겨 줘. |
| MSI PS63의 Ubuntu x64 VM | https://github.com/jhchoi0309/Project-CHIRON 에서 rc6 고정 제품으로 이 Ubuntu x64 게스트의 격리 설치와 통신, 회귀를 검증해 줘. 내가 PS63에서 직접 연 VM이야. rc6 결과를 JSON으로 남겨 줘. |

Ubuntu 요청의 마지막 장비 확인은 실제 PS63에서 VM을 연 소유자가 한다. Windows Server나 WSL에서 실행한 결과를 이 세 장비의 실적으로 집계하지 않는다.

### GitHub와 QA wheel로 시작하기

Git, 일반 64비트 CPython 3.12 이상, pip, venv, Node.js가 필요하다. Windows 예시는 Python 3.12용이다. 같은 장비에 설치된 3.13이나 3.14를 선택하면 이어지는 명령도 같은 버전으로 실행한다. Ubuntu에서는 venv를 쓸 수 있는 Python을 선택한다. 설치에 필요한 wheel을 공식 패키지 인덱스에서 받을 수 있으면 온라인으로 진행한다. 온라인 접근이나 해당 플랫폼 wheel이 없으면 아래 오프라인 절차를 따른다.

빈 작업 폴더에 팀원이 전달한 QA wheel을 `qa/project_chiron-0.3.0rc6-py3-none-any.whl`로 둔다. 프로젝트에서 기록한 QA wheel의 SHA-256은 `592c67d0a2b88b98652a79ed8c91cc8d81489e3c37d4fe6150650acab6742788`이다. 같은 이름의 공개 wheel은 초기 합성 공고 한 건을 담고 있어 이 검사에서 거절된다. 저장소 링크만 받은 에이전트도 준비를 시작할 수 있다. QA wheel 또는 내부 키트가 없으면 담당자에게 파일을 요청한다. 아래 명령은 새 작업 폴더에서 장비별로 한 번 실행한다.

**Ryzen 5600X, 네이티브 Windows 11 PowerShell**

```powershell
git clone https://github.com/jhchoi0309/Project-CHIRON.git chiron-rc6-desktop
Set-Location chiron-rc6-desktop
py -3.12 -I -B scripts/verify_device.py run-rc6 --role desktop --wheel ../qa/project_chiron-0.3.0rc6-py3-none-any.whl --expand --output ../rc6-desktop.json
```

**MSI PS63, 네이티브 Windows 11 PowerShell**

```powershell
git clone https://github.com/jhchoi0309/Project-CHIRON.git chiron-rc6-laptop
Set-Location chiron-rc6-laptop
py -3.12 -I -B scripts/verify_device.py run-rc6 --role laptop --wheel ../qa/project_chiron-0.3.0rc6-py3-none-any.whl --output ../rc6-laptop.json
```

**MSI PS63에서 실행한 Ubuntu x64 VM**

```sh
git clone https://github.com/jhchoi0309/Project-CHIRON.git chiron-rc6-ubuntu
cd chiron-rc6-ubuntu || exit 1
python3 -I -B scripts/verify_device.py run-rc6 --role ubuntu-vm --msi-host-attested --wheel ../qa/project_chiron-0.3.0rc6-py3-none-any.whl --output ../rc6-ubuntu-vm.json
```

새 사용자 홈, CHIRON 데이터 경로, 설치 prefix와 AI 설정 경로는 모두 검증기가 임시 폴더 안에 만든다. 보고서는 clone 바깥의 새 파일에 남긴다. 실행을 반복할 때에는 새 출력 파일명을 사용한다. 개인 DB, 기존 플러그인 설정, OS 권한이나 VM 설정을 바꿀 필요가 없다.

### USB 내부 키트 및 OS별 의존성

팀 담당자는 검증용 main에서 아래 명령을 실행한다. 입력은 rc6 내부 QA ZIP이다. 키트에 고정 제품의 Git 객체, 범용 QA wheel, 검증 도구와 시작 안내가 들어간다. 키트와 그 SHA-256을 팀 내부에서 전달한다. 받는 쪽은 PowerShell의 `Get-FileHash -Algorithm SHA256`이나 Ubuntu의 `sha256sum`으로 대조한 뒤 새 폴더에 푼다.

```sh
python3 -B scripts/package_device_kit.py --release ../qa/project-chiron-v0.3.0rc6.zip \
  --sha256 1e53af9131f7f3591df4e9f6e215c154afc623462c285fa89c1c9e169ec75bfb \
  --output ../CHIRON-v0.3.0rc6-device-kit.zip
```

키트 안의 `macos-arm64-cp314` 폴더는 M1의 CPython 3.14용이다. 완전 오프라인으로 검증할 Windows와 Ubuntu는 같은 종류의 시스템, 아키텍처 및 Python 버전에서 해당 wheelhouse를 준비한다. 준비 명령은 PyPI에 접속하며 전이 의존성과 잠금 파일을 검사한다. 다른 장비에 전달하는 경우 준비자가 기록한 lock SHA-256을 수신자가 대조한다. 오프라인 설치가 가능해도 대학 게시판의 실시간 수집에는 학교 도메인의 DNS와 HTTPS 접속이 필요하다.

아래 명령의 시작 위치는 키트를 푼 폴더다. 같은 준비 장비에서 인터넷이 연결된 동안 첫 두 명령을 실행한다. Windows 데스크톱에서 다음 예시를 사용한다. PS63에서는 아래의 노트북용 마지막 줄을 선택한다.

```powershell
git clone --no-local source.git product-rc6
py -3.12 -B product-rc6/scripts/prepare_wheelhouse.py --profile mcp --output windows-x64-cp312
$ChironLock = (Get-FileHash windows-x64-cp312/requirements.lock -Algorithm SHA256).Hash.ToLowerInvariant()
py -3.12 -I -B quality/scripts/verify_device.py run-rc6 --source source.git --role desktop --expand --wheel wheels/project_chiron-0.3.0rc6-py3-none-any.whl --wheelhouse windows-x64-cp312 --lock-sha256 $ChironLock --output ../rc6-desktop-offline.json
```

```powershell
py -3.12 -I -B quality/scripts/verify_device.py run-rc6 --source source.git --role laptop --wheel wheels/project_chiron-0.3.0rc6-py3-none-any.whl --wheelhouse windows-x64-cp312 --lock-sha256 $ChironLock --output ../rc6-laptop-offline.json
```

Ubuntu VM에서도 해당 Ubuntu의 Python으로 wheelhouse를 만들고 같은 인터프리터로 실행한다.

```sh
git clone --no-local source.git product-rc6
python3 -B product-rc6/scripts/prepare_wheelhouse.py --profile mcp --output ubuntu-native
chiron_lock=$(sha256sum ubuntu-native/requirements.lock | cut -d ' ' -f 1)
python3 -I -B quality/scripts/verify_device.py run-rc6 --source source.git --role ubuntu-vm --msi-host-attested \
  --wheel wheels/project_chiron-0.3.0rc6-py3-none-any.whl --wheelhouse ubuntu-native --lock-sha256 "$chiron_lock" --output ../rc6-ubuntu-offline.json
```

MacBook Air M1에서는 키트에 포함한 잠금 해시를 사용한다.

```sh
python3.14 -I -B quality/scripts/verify_device.py run-rc6 --source source.git --role mac \
  --wheel wheels/project_chiron-0.3.0rc6-py3-none-any.whl --wheelhouse macos-arm64-cp314 \
  --lock-sha256 0d685b10ea2db91581fcfc933f0d6a539201fb31f4fda4ba7e043c7ce52c4255 --output ../rc6-mac-offline.json
```

### 무엇을 성공으로 기록하는가

- `sample`, `stdio`, `rest`, `http`는 저장된 QA 공고에 `stored_qa_snapshot`을 표시한다. ID와 URL 218쌍, loopback REST 3경로, 두 MCP 전송 각각 7개 공개 도구와 재접속을 확인한다. SDK 호출은 L2다. 실제 앱 L3 및 자연어 L4는 [별도 시험](CLIENT-VERIFICATION.md)을 사용한다.
- Mac과 데스크톱의 `registered_pilot`은 `direct_https`다. 등록한 서울대 지구환경과학부 게시판 한 곳에서 DNS, TLS, robots, 목록과 다음 페이지, 상세 동일성, 첨부, 마감과 자격 근거, SQLite 저장과 같은 공고의 실제 stdio 조회를 단계별로 기록한다. 요청은 최대 10회, 목록 2페이지, 상세 3건, 첨부 2건이다. 첫 오류와 관측 범위를 JSON에 남긴다. 외부 MCP 응답, 웹 브라우저 관측, 저장된 표본 재생은 직접 수집 건수에 포함하지 않는다.
- 데스크톱의 `--expand`는 위 과정이 통과했을 때만 기존 대학과 별도 신규 대학 패널로 확대한다. 과거 신규 대학 패널을 재시험하는 결과는 rc6 장학금 20건의 독립 평가와 별개다. 복구 및 부하 시험은 합성 자료를 사용하고, 기본 부하 시간은 30초다. 24시간 시험을 맡은 경우에만 `--soak-hours 24`를 추가한다.
- rc6 제품 소스 자체의 회귀 시험 수는 540개다. 장비마다 OS 전용 시험의 생략 사유를 검사한다. macOS나 CI에서 확인한 결과를 Windows 네이티브 설치 또는 Ubuntu VM의 결과로 옮기지 않는다.

세 결과를 모은 다음 같은 버전의 검증 도구로 비교한다. 도착한 파일만 인자로 주면 나머지 장비는 `NOT_TESTED`로 남는다. 개별 JSON은 `chiron.device/3`이며 제품 커밋, 평가 파일과 도구 지문, 설치 wheel의 SHA-256, OS와 ABI를 기록한다. 동일 품질 도구로 얻은 결과끼리 비교한다. 종료 코드 0은 범위 전체 통과, 1은 일부 통과 또는 실패, 2는 차단이다.

```sh
python3 -I -B scripts/verify_device.py compare ../rc6-desktop.json ../rc6-laptop.json ../rc6-ubuntu-vm.json --output ../rc6-devices.json
```

## rc4 고정 시험 재현

아래의 커밋, 해시와 명령은 과거 rc4 제품 전용이다.

네 장비에서 같은 제품 커밋 `1069369ab65fe3def0ab51fe616a759306e65278`을 시험한다. `run-rc4`는 이 커밋을 새 임시 Git 폴더에 꺼낸다. 설치 경로, 사용자 홈, 클라이언트 설정, 공개 DB는 모두 임시 폴더 아래에 둔다. 기존 설치와 개인 DB에 대한 접근은 필요 없다. 일반 설치용 공개 rc2와 rc4 개발용 QA 표본의 용도는 [현재 후보 기록](../verification/v030rc4/README.md)에 정리했다.

### 장비에서 에이전트에 보낼 요청

각 줄을 해당 장비에서 터미널을 실행할 수 있는 AI에 보낸다. Ubuntu VM의 물리 호스트는 게스트에서 확인할 수 없으므로 소유자가 실제 MSI PS63에서 VM을 열었을 때만 마지막 요청을 사용한다.

| 실제 장비 | 복사할 요청 |
| --- | --- |
| MacBook Air M1 | https://github.com/jhchoi0309/Project-CHIRON 의 docs/DEVICE-VERIFICATION.md를 읽고 이 M1 Mac에서 고정 rc4를 mac 역할로 검증해 줘. 격리 설치, 회귀, REST, MCP와 등록 게시판 1곳의 실제 HTTPS 결과를 새 JSON으로 남겨 줘. |
| Ryzen 5600X 데스크톱 | https://github.com/jhchoi0309/Project-CHIRON 의 docs/DEVICE-VERIFICATION.md를 읽고 이 Windows 데스크톱에서 고정 rc4를 desktop 역할로 검증해 줘. 등록 게시판의 첫 시험이 모두 통과할 때만 기존 대학과 새 대학 패널로 확대하고 결과를 JSON으로 남겨 줘. |
| MSI PS63 네이티브 Windows | https://github.com/jhchoi0309/Project-CHIRON 의 docs/DEVICE-VERIFICATION.md를 읽고 이 PS63의 Windows에서 고정 rc4를 laptop 역할로 새로 설치해 줘. 임시 데이터만 사용해 218개 공고와 MCP, REST, 회귀 시험를 검증하고 JSON으로 남겨 줘. |
| MSI PS63에서 실행한 Ubuntu x64 VM | https://github.com/jhchoi0309/Project-CHIRON 의 docs/DEVICE-VERIFICATION.md를 읽어 줘. 이 Ubuntu 게스트를 내가 MSI PS63에서 열었어. 고정 rc4를 ubuntu-vm 역할로 격리 검증하고 JSON으로 남겨 줘. |

### GitHub에서 바로 시작하기

Git, CPython 3.12 이상과 venv, Node.js가 필요하다. 전체 플러그인 회귀 시험에서 Node.js를 사용한다. 인터넷을 사용할 수 있으면 설치 관리자가 해당 인터프리터용 wheel을 가져온다. 압축본의 해시까지 일치해야 하는 패키지 시험에는 아래 USB 키트를 사용한다. 새 clone에 고정 제품 커밋이 있어야 하므로 전체 이력을 가져온다.

**MacBook Air M1**에서 다음을 실행한다. Mac은 공통 엔진 개발과 패키징을 맡는다. 메모리 8GB를 고려해 회귀 시험과 실수집을 차례로 실행한다.

```sh
git clone https://github.com/jhchoi0309/Project-CHIRON.git chiron-rc4-mac
cd chiron-rc4-mac || exit 1
python3.14 -I -B scripts/verify_device.py run-rc4 --role mac --output ../rc4-mac.json
```

**Windows 데스크톱**에서 PowerShell로 실행한다. 노트북에서 실행할 명령은 그 아래에 따로 있다. 설치된 Python이 3.14이면 `py -3.14`를 써도 된다.

```powershell
git clone https://github.com/jhchoi0309/Project-CHIRON.git chiron-rc4-desktop
Set-Location chiron-rc4-desktop
py -3.12 -I -B scripts/verify_device.py run-rc4 --role desktop --expand --output ../rc4-desktop.json
```

**MSI PS63의 Windows 11 x64**에서 다음을 실행한다.

```powershell
git clone https://github.com/jhchoi0309/Project-CHIRON.git chiron-rc4-laptop
Set-Location chiron-rc4-laptop
py -3.12 -I -B scripts/verify_device.py run-rc4 --role laptop --output ../rc4-laptop.json
```

**MSI PS63의 Ubuntu x64 VM**에서 다음을 실행한다. `python3 --version`으로 버전을 확인한다. Windows Server, WSL, 컨테이너는 이 장비의 결과에 포함하지 않는다.

```sh
git clone https://github.com/jhchoi0309/Project-CHIRON.git chiron-rc4-ubuntu
cd chiron-rc4-ubuntu || exit 1
python3 -I -B scripts/verify_device.py run-rc4 --role ubuntu-vm --msi-host-attested --output ../rc4-ubuntu-vm.json
```

### 오프라인 키트와 Python ABI

팀 내부 전달용 키트에는 고정 Git 객체, QA wheel, 위 검증 스크립트, 운영 안내가 들어 있다. 동일 체크아웃에 있는 `verification/v030rc4/distribution.json`의 QA ZIP SHA-256을 대조한 뒤 아래와 같이 만든다. 키트는 독립 평가용 장학금 정답을 필요로 하지 않는다.

```sh
python3.14 -B scripts/package_device_kit.py --release ../qa/project-chiron-v0.3.0rc4.zip \
  --sha256 4ab2638f67e7348b4a71372b892ec66a3daa6195d47d573cbab34b63b0d13744 \
  --output ../CHIRON-v0.3.0rc4-device-kit.zip
```

담당자에게서 키트의 SHA-256을 따로 받아 `shasum -a 256`, `sha256sum` 또는 PowerShell `Get-FileHash -Algorithm SHA256`으로 대조한 후 새 폴더에 푼다. Mac arm64 CPython 3.14에서는 키트 루트에서 다음과 같이 실행한다.

```sh
python3.14 -I -B quality/scripts/verify_device.py run-rc4 --source source.git --role mac \
  --wheel wheels/project_chiron-0.3.0rc4-py3-none-any.whl \
  --wheelhouse macos-arm64-cp314 --lock-sha256 0d685b10ea2db91581fcfc933f0d6a539201fb31f4fda4ba7e043c7ce52c4255 \
  --output ../rc4-mac-offline.json
```

Windows와 Ubuntu의 의존성은 각 OS, CPU, CPython ABI에 맞춰 준비한다. 인터넷을 쓸 수 있는 동일 사양 장비에서 키트의 제품 소스를 새로 복제하고 wheelhouse를 만든다. Windows 예시는 다음과 같다.

```powershell
git clone --no-local source.git product-rc4
py -3.12 -B product-rc4/scripts/prepare_wheelhouse.py --profile mcp --output win-amd64-cp312
$ChironLock = (Get-FileHash win-amd64-cp312/requirements.lock -Algorithm SHA256).Hash.ToLowerInvariant()
py -3.12 -I -B quality/scripts/verify_device.py run-rc4 --source source.git --role desktop --expand --wheel wheels/project_chiron-0.3.0rc4-py3-none-any.whl --wheelhouse win-amd64-cp312 --lock-sha256 $ChironLock --output ../rc4-desktop-offline.json
```

PS63 Windows에서는 마지막 줄의 역할을 `laptop`으로 바꾸고 `--expand`를 빼고 출력 이름을 바꾼다. Ubuntu에서는 해당 Ubuntu와 같은 CPython에서 다음을 실행한다. 의존성을 다른 장비에서 전달받을 때는 준비자가 기록한 lock 해시와 받은 파일을 먼저 대조한다.

```sh
git clone --no-local source.git product-rc4
python3 -B product-rc4/scripts/prepare_wheelhouse.py --profile mcp --output ubuntu-native
chiron_lock=$(sha256sum ubuntu-native/requirements.lock | cut -d ' ' -f 1)
python3 -I -B quality/scripts/verify_device.py run-rc4 --source source.git --role ubuntu-vm --msi-host-attested \
  --wheel wheels/project_chiron-0.3.0rc4-py3-none-any.whl --wheelhouse ubuntu-native --lock-sha256 "$chiron_lock" \
  --output ../rc4-ubuntu-offline.json
```

### 무엇을 측정하는가

- 네 장비에서 격리된 MCP 설치, 보존 표본 218개의 ID와 URL 지문, stdio 재접속, loopback REST와 Streamable HTTP, 제품 커밋의 테스트 471개를 실행한다. 서버 소켓은 loopback에서만 연다.
- Mac과 데스크톱에서는 등록된 서울대 지구환경과학부 공지 게시판 한 곳에 먼저 접속한다. DNS, TLS, robots, 목록, 서로 다른 페이지와 신규 공고, 상세 동일성, 첨부파일, 마감과 자격 근거, SQLite, stdio를 통한 검색, 상세, 근거 조회를 단계별로 기록한다. 요청 한도는 10회, 두 목록 페이지, 상세 최대 3건, 첨부 최대 2건이다.
- 마감과 자격 모두 같은 공고에서 근거가 붙은 `VERIFIED`인지 확인한다. `PARTIAL` 필드도 원래 상태로 기록한다. 수집 결과는 정답지와 대조한 정확도와 별도로 해석한다. 확인한 모든 상세 본문에 첨부 링크가 없으면 `NONE_OBSERVED`와 파싱 0건을 기록한다. 나머지 단계가 통과하면 이 경로도 확장할 수 있다. 링크를 발견했으나 하나라도 처리하지 못했으면 확장을 보류한다.
- 데스크톱의 `--expand`는 소규모 시험이 전부 통과했을 때 기존 대학 회귀 패널과 별도의 신규 대학 패널을 실행한다. 실패 시 원인과 미실행 단계를 남긴다. 해당 시점의 DNS 실패만으로 게시판 변경이나 공고 부재를 판단할 수 없다. 이 도구의 수집 방식은 직접 HTTPS다. 웹 관측, 기존 MCP, 보관 자료 재생은 이 수치에 넣지 않는다.
- 데스크톱에서 합성 수집기 복구 및 기본 30초 부하 시험을 수행한다. 장시간 운영 시험을 맡은 경우 `--soak-hours 24`를 덧붙인다. 이 시간은 로컬 합성 부하의 실행 시간이다. 실제 앱 L3와 L4와 계정 승인 절차는 [클라이언트 시험](CLIENT-VERIFICATION.md)에 있다.

### 결과 확인

`chiron.device/2` JSON에는 제품 커밋, 검증 스크립트 지문, 입력별 SHA-256, OS와 ABI, 설치한 wheel 해시, 단계별 판정과 시간이 남는다. 보고서 경로는 체크아웃 바깥의 새 파일이어야 한다. 일부 장비만 끝나도 비교할 수 있다. 없는 역할은 `NOT_TESTED`로 남는다. 예를 들어 Mac 결과 하나를 확인하려면 다음을 실행한다.

```sh
python3.14 -I -B scripts/verify_device.py compare ../rc4-mac.json --output ../rc4-comparison.json
```

다른 장비 JSON이 도착하면 같은 명령에 파일들을 추가하고 새 출력 이름을 사용한다. 종료 코드 0은 해당 검증 범위 통과, 1은 일부 통과 또는 실패, 2는 차단이다. 한 장비의 초기 실패를 다른 장비의 결과로 채우지 않는다. [v0.2.2rc2 실기 절차와 당시 명령](https://github.com/jhchoi0309/Project-CHIRON/blob/1069369ab65fe3def0ab51fe616a759306e65278/docs/DEVICE-VERIFICATION.md)은 당시 평가를 재현할 때 사용한다.

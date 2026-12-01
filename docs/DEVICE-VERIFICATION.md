# CHIRON 실장비 검증

## rc6 동결 후보

각 장비에서 “Project-CHIRON의 rc6 검증 기록에 있는 제품 커밋을 새 폴더에 체크아웃하고, 이 장비에서 실제로 실행한 항목을 별도 JSON으로 남겨 줘”라고 요청한다. 일반 공개 설치는 rc2를 사용한다. rc6 QA 검증에는 담당자가 전달한 QA wheel과 장비 OS, CPU, Python ABI가 모두 맞는 의존성 폴더가 필요하다. [후보와 검증 파일](../verification/v030rc6/README.md)

고정 제품 체크아웃에서 `python scripts/verify_device.py run --help`로 인자를 확인한다. `--role`은 M1에서 `mac`, Ryzen에서 `desktop`, MSI에서 `laptop`, Ubuntu 게스트에서 `ubuntu-vm`을 지정한다. `--commit`은 제품의 40자리 Git SHA, `--wheel`과 `--wheel-sha256`은 QA 파일과 배포 기록의 해시다. `--wheelhouse`와 `--lock-sha256`은 해당 장비의 의존성과 잠금 파일 해시를 쓴다. `--output`은 체크아웃 밖의 새 JSON 경로로 지정한다. 검증기는 임시 사용자 경로에서 설치와 조회를 실행한다.

## rc4 고정 시험 재현

네 장비에서 같은 제품 커밋 `1069369ab65fe3def0ab51fe616a759306e65278`을 시험한다. `run-rc4`는 이 커밋을 새 임시 Git 폴더에 꺼낸다. 설치 경로, 사용자 홈, 클라이언트 설정, 공개 DB는 모두 임시 폴더 아래에 둔다. 기존 설치와 개인 DB에 대한 접근은 필요 없다. 일반 설치용 공개 rc2와 rc4 개발용 QA 표본의 용도는 [현재 후보 기록](../verification/v030rc4/README.md)에 정리했다.

## 장비에서 에이전트에 보낼 요청

각 줄을 해당 장비에서 터미널을 실행할 수 있는 AI에 보낸다. Ubuntu VM의 물리 호스트는 게스트에서 확인할 수 없으므로 소유자가 실제 MSI PS63에서 VM을 열었을 때만 마지막 요청을 사용한다.

| 실제 장비 | 복사할 요청 |
| --- | --- |
| MacBook Air M1 | https://github.com/jhchoi0309/Project-CHIRON 의 docs/DEVICE-VERIFICATION.md를 읽고 이 M1 Mac에서 고정 rc4를 mac 역할로 검증해 줘. 격리 설치, 회귀, REST, MCP와 등록 게시판 1곳의 실제 HTTPS 결과를 새 JSON으로 남겨 줘. |
| Ryzen 5600X 데스크톱 | https://github.com/jhchoi0309/Project-CHIRON 의 docs/DEVICE-VERIFICATION.md를 읽고 이 Windows 데스크톱에서 고정 rc4를 desktop 역할로 검증해 줘. 등록 게시판의 첫 시험이 모두 통과할 때만 기존 대학과 새 대학 패널로 확대하고 결과를 JSON으로 남겨 줘. |
| MSI PS63 네이티브 Windows | https://github.com/jhchoi0309/Project-CHIRON 의 docs/DEVICE-VERIFICATION.md를 읽고 이 PS63의 Windows에서 고정 rc4를 laptop 역할로 새로 설치해 줘. 임시 데이터만 사용해 218개 공고와 MCP, REST, 회귀 시험를 검증하고 JSON으로 남겨 줘. |
| MSI PS63에서 실행한 Ubuntu x64 VM | https://github.com/jhchoi0309/Project-CHIRON 의 docs/DEVICE-VERIFICATION.md를 읽어 줘. 이 Ubuntu 게스트를 내가 MSI PS63에서 열었어. 고정 rc4를 ubuntu-vm 역할로 격리 검증하고 JSON으로 남겨 줘. |

## GitHub에서 바로 시작하기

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

## 오프라인 키트와 Python ABI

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

## 무엇을 측정하는가

- 네 장비에서 격리된 MCP 설치, 보존 표본 218개의 ID와 URL 지문, stdio 재접속, loopback REST와 Streamable HTTP, 제품 커밋의 테스트 471개를 실행한다. 서버 소켓은 loopback에서만 연다.
- Mac과 데스크톱에서는 등록된 서울대 지구환경과학부 공지 게시판 한 곳에 먼저 접속한다. DNS, TLS, robots, 목록, 서로 다른 페이지와 신규 공고, 상세 동일성, 첨부파일, 마감과 자격 근거, SQLite, stdio를 통한 검색, 상세, 근거 조회를 단계별로 기록한다. 요청 한도는 10회, 두 목록 페이지, 상세 최대 3건, 첨부 최대 2건이다.
- 마감과 자격 모두 같은 공고에서 근거가 붙은 `VERIFIED`인지 확인한다. `PARTIAL` 필드도 원래 상태로 기록한다. 수집 결과는 정답지와 대조한 정확도와 별도로 해석한다. 확인한 모든 상세 본문에 첨부 링크가 없으면 `NONE_OBSERVED`와 파싱 0건을 기록한다. 나머지 단계가 통과하면 이 경로도 확장할 수 있다. 링크를 발견했으나 하나라도 처리하지 못했으면 확장을 보류한다.
- 데스크톱의 `--expand`는 소규모 시험이 전부 통과했을 때 기존 대학 회귀 패널과 별도의 신규 대학 패널을 실행한다. 실패 시 원인과 미실행 단계를 남긴다. 해당 시점의 DNS 실패만으로 게시판 변경이나 공고 부재를 판단할 수 없다. 이 도구의 수집 방식은 직접 HTTPS다. 웹 관측, 기존 MCP, 보관 자료 재생은 이 수치에 넣지 않는다.
- 데스크톱에서 합성 수집기 복구 및 기본 30초 부하 시험을 수행한다. 장시간 운영 시험을 맡은 경우 `--soak-hours 24`를 덧붙인다. 이 시간은 로컬 합성 부하의 실행 시간이다. 실제 앱 L3와 L4와 계정 승인 절차는 [클라이언트 시험](CLIENT-VERIFICATION.md)에 있다.

## 결과 확인

`chiron.device/2` JSON에는 제품 커밋, 검증 스크립트 지문, 입력별 SHA-256, OS와 ABI, 설치한 wheel 해시, 단계별 판정과 시간이 남는다. 보고서 경로는 체크아웃 바깥의 새 파일이어야 한다. 일부 장비만 끝나도 비교할 수 있다. 없는 역할은 `NOT_TESTED`로 남는다. 예를 들어 Mac 결과 하나를 확인하려면 다음을 실행한다.

```sh
python3.14 -I -B scripts/verify_device.py compare ../rc4-mac.json --output ../rc4-comparison.json
```

다른 장비 JSON이 도착하면 같은 명령에 파일들을 추가하고 새 출력 이름을 사용한다. 종료 코드 0은 해당 검증 범위 통과, 1은 일부 통과 또는 실패, 2는 차단이다. 한 장비의 초기 실패를 다른 장비의 결과로 채우지 않는다. [v0.2.2rc2 실기 절차와 당시 명령](https://github.com/jhchoi0309/Project-CHIRON/blob/1069369ab65fe3def0ab51fe616a759306e65278/docs/DEVICE-VERIFICATION.md)은 당시 평가를 재현할 때 사용한다.

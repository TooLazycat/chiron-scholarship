# v0.2.2 개발 기준 재현

기준 커밋은 `1540673b00f0582e6dbb913e3a0755a72d8d836e`입니다. 새 임시 체크아웃에서 core와 SDK의 테스트, 설치된 Codex CLI, 이전 DB 이관을 실행하고, 새로 만든 표본 DB 2개의 공고 218건, 값이 있는 필드 근거 376개, 이력 221개를 비교했습니다. 두 개의 별도 디렉터리에서 다시 만든 wheel과 ZIP은 전달된 파일의 바이트 해시와 일치했습니다. 실제 원문 요청은 서울대 게시판의 robots.txt에 앞선 DNS 해석 단계에서 멈췄고, REST는 loopback bind에서 `EPERM`을 반환했습니다. [기준 측정](baseline_021_022.json), [실행 환경](platform_022.json)

## 전체 재현

Apple Silicon Mac에서 기존 오프라인 v0.2.1rc1 ZIP, 로컬 Git 이력, Codex CLI와 세 Python 인터프리터를 사용합니다. 빌드용 Python에는 당시 사용한 pip 26.2.1과 setuptools 84.2.1이 필요합니다. 아래의 출력 디렉터리는 실행 시 새로 만듭니다.

```sh
python3.12 benchmarks/operational/reproduce_021.py \
  --work /tmp/chiron-021-baseline-new \
  --release /path/to/project-chiron-v0.2.1rc1.zip \
  --build-python /path/to/build-venv/bin/python \
  --python-312 /path/to/python3.12 \
  --python-314 /path/to/python3.14 \
  --python-315 /path/to/python3.15
```

이 명령은 릴리스 ZIP의 매니페스트를 먼저 확인한 후 동봉된 키트에서 의존성을 설치합니다. 새 DB 및 격리된 클라이언트 홈에서 16가지 절차를 실행하고, 테스트, 이관, 설치, 빌드, 원문 전송의 개별 기록과 요약 JSON을 지정한 디렉터리에 남깁니다. 현재 호스트에서 SNU 원문과 REST를 시도하려면 기본 모드를 사용합니다. `--skip-network`는 두 항목을 `NOT_ATTEMPTED`로 기록합니다. 원격 CI, 클라이언트 로그인, 모델 요청은 이 명령의 범위 밖입니다.

기본 설치 시나리오는 Git 커밋 `dddf71eb64abc4a598724e2ab3af68de52521eaa`에서 시작 wheel을 재구성합니다. SHA-256은 `e6a32773d6c62d46348dc59afa1e5dc732915feb3e657c48f5ce8a65b9a86bdb`입니다. 기록된 최초 재측정과 같은 중간 wheel을 보유한 경우 `--historical-wheel /path/to/wheel`로 제공할 수 있습니다. 이 경우 `f72d6c1ae86e54153885c364d7c07f8243cad08098a7186a8daf881612ed7df9`와 일치해야 합니다. 두 경우 모두 업데이트 대상은 배포 ZIP의 SHA-256 `831b69a81f669166d8e072aed1ce3272152d8d7588bbe51782a7df0966eb4a07`과 일치합니다.

`--skip-network`로 전체 재현 명령을 별도의 빈 폴더에서 한 번 더 실행했습니다. 세 ABI의 core, SDK 테스트 결과, 218건의 공개 필드, 이력 해시, 이관 4경로, 독립 빌드 2회가 일치했습니다. 재구성한 시작 wheel로 수행한 실제 Codex 16개 시나리오는 34.902초에 통과했습니다. 이 재실행의 HTTPS 및 REST 상태는 `NOT_ATTEMPTED`입니다.

## 공개 데이터 비교

두 체크아웃에서 `chiron.sample.initialize`로 빈 DB를 각각 구성합니다. 공고별 단건 상세, 근거, 모든 이력, 원래 키에 해당하는 값과 ID, URL을 비교하고 새로 추가된 키는 별도의 경로별 개수로 기록합니다. `freshness`가 218건에 추가되면 전체 상세 해시가 바뀝니다. 이전 필드의 값과 이력 회귀는 별도 판정합니다.

```sh
python3.12 benchmarks/operational/public_contract.py \
  --tree /path/to/pinned-021-checkout \
  --compare-tree /path/to/candidate-checkout \
  --output /tmp/chiron-public-contract.json
python3.12 -m unittest benchmarks.operational.test_public_contract
```

## 버전 업데이트와 속도 비교

네이티브 클라이언트의 실제 버전 업데이트를 측정할 때 `benchmarks/compatibility/release_scenario.py`에 `--expect-versions 0.2.1rc1 0.2.2rc1`을 전달합니다. `--wheelhouse`와 `--lock-sha256`은 이전 wheel의 설치 입력입니다. `--updated-wheelhouse`와 `--updated-lock-sha256`은 검토한 새 키트의 대조 기준입니다. `--bundled-update-kit`으로 실행하면 업데이트 설치기가 ZIP 자체에서 키트를 선택하고, 시험기가 설치 후 실제 30개 배포판 버전과 잠금 파일을 비교합니다. 두 릴리스에서 설치한 certifi 버전도 결과에 기록됩니다. 실제 사용자 계정, 설정은 읽지 않습니다.

`benchmarks/compatibility/latency.py`는 설치된 인터프리터에 `--server-python`, 공개 표본 DB에 `--data-dir`을 지정해 5회 프로세스 시작, 25회 한국어 검색과 자식 프로세스 최대 RSS를 측정합니다. `benchmarks/operational/personal_latency.py --server-python /path/to/installed/python --output /tmp/chiron-recommendation.json`은 임시 DB에 합성 계정 한 개를 만들고 5개 실제 stdio 세션에서 25개 개인 추천을 호출합니다. 다섯 세션 각각의 프로필 확인은 추천 시간에서 제외합니다. 두 스크립트 모두 MCP SDK가 설치된 Python에서 실행합니다.

같은 218건에서 HTTP 직렬화와 서버 처리 시간을 측정할 때는 `python benchmarks/operational/http_latency.py --output http-latency.json`을 실행합니다. `asgi_in_process` 값에는 TCP, TLS 왕복이 포함되지 않습니다. [HTTP 실측](http_latency_022.json)

## 동결 후보 전체 회귀

원래의 테스트 파일을 그대로 두고 후보 런타임, 설치기, 설정과 배포용 데이터를 임시 디렉터리에 결합해 기존 248개 테스트도 세 SDK에서 각각 실행합니다. `--environment`에는 해당 ABI에서 선택 의존성이 없는 core Python과 해당 버전의 키트 30개가 설치된 SDK Python을 순서대로 전달합니다. 실행 전후의 소스 해시를 확인하고 기본 표본의 이전 필드와 이력 손실도 검사합니다.

```sh
python3.12 benchmarks/operational/candidate_022.py \
  --baseline-tree /path/to/pinned-021-checkout --tree /path/to/frozen-022-checkout \
  --environment /path/to/core312/bin/python /path/to/sdk312/bin/python \
  --environment /path/to/core314/bin/python /path/to/sdk314/bin/python \
  --environment /path/to/core315/bin/python /path/to/sdk315/bin/python \
  --output /tmp/chiron-candidate-022.json
```

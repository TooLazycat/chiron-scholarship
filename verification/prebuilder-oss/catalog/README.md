# 외부 기술 9종의 출처와 배포물 검증

2026년 12월 2일 KST에 PyPI의 버전별 배포 정보와 GitHub의 태그 및 공개 보안 공지를 조회했다. 지정한 프로젝트 9개 모두 태그가 가리키는 커밋을 확인하고, Mac에서 대표 배포물 한 개 이상을 내려받아 SHA-256을 대조했다. 별도 의존성인 Docling Core와 Slim, Kiwi 학습 모델을 합치면 파일 12개의 크기와 해시가 일치했다. Tesseract는 업스트림 태그에서 받은 소스 압축본을 Homebrew가 공표한 동일 URL의 해시와 대조했다. [후보별 공식 출처와 전체 파일 목록](candidates.json), [로컬 대조 결과](local-artifacts.json)

| 후보 | 확인한 배포판 | 대표 파일 크기 | 통합 판단에 영향을 주는 조건 |
|---|---|---:|---|
| Scrapling | 0.5.2 | 190,093 B | HTML 선택기와 적응형 요소 탐색을 사용할 수 있다. 네트워크를 담당하는 선택 패키지는 별도다. |
| Scrapy | 2.20.0 | 451,845 B | 응답 선택기, 요청 스케줄러, 미들웨어를 각각 이용할 수 있다. 기존 수집기와 요청 예산을 이중으로 쓰지 않도록 수집 경로를 구분해야 한다. |
| Trafilatura | 2.4.0 | 183,984 B | 불필요한 문구를 거른 본문에서 학사 공지의 표제와 짧은 본문이 남는지 수집 표본으로 확인한다. |
| Docling | 2.155.0 | 5,367 B | 파일 자체는 설치용 메타패키지다. Slim 및 Core와 문서 형식별 의존성, PDF용 모델의 크기를 따로 계산한다. |
| Playwright | 1.65.3 | 48,759,625 B | macOS arm64용 드라이버 포함 wheel 크기다. M1에서 Python 클라이언트와 드라이버가 시작됐지만 브라우저가 페이지 생성 전에 SIGABRT로 종료됐다. |
| kiwipiepy | 0.25.1 | 6,199,869 B | 표준 macOS arm64 CPython용 abi3 wheel 기준이다. 별도 모델 0.25.0의 압축 크기는 87,880,618 B다. |
| FlagEmbedding | 1.4.2 | 250,528 B | BGE-M3를 선택하면 대표 PyTorch 가중치 한 파일이 2,271,145,830 B다. torch, 토크나이저와 실행 메모리는 따로 필요하다. |
| Tesseract | 5.5.5 | 2,092,678 B | C++ 소스 아카이브의 크기다. 네이티브 바이너리와 Leptonica, 인식 언어 데이터의 버전도 맞춰야 한다. |
| pyhwp | 0.1b15 | 218,143 B | PyPI의 릴리스 이력 전체가 알파 또는 베타다. 2020년판 소스 배포, AGPL-3.0-or-later, CPython 3.5~3.8 분류를 확인했다. 3.12~3.14 호환성은 개별 시험 대상이다. |

**보안 공지 범위.** 버전을 지정할 수 있는 PyPI 후보 8개에서 각 배포판에 연결된 공지 배열과 GitHub Advisory Database의 해당 패키지 버전 검색 결과가 모두 비어 있었다. 저장소가 게시한 역대 공지는 Scrapy 17건, Docling 43건, Tesseract 28건이었다. 각 공지에 나온 영향 버전과 수정 버전, 원문 링크는 후보 레코드 안에 있다. 예를 들어 Scrapy의 11월 6일 공지 다섯 건은 2.20.0을 수정판으로, Tesseract의 11월 26일 공지는 5.5.5를 수정판으로 기재했다. 이 조회는 후보 패키지에 한정되며 전체 의존성, 브라우저 엔진, 모델 데이터의 취약점은 배포 조합별로 확인해야 한다. [Scrapy 보안 공지](https://github.com/scrapy/scrapy/security/advisories), [Docling 보안 공지](https://github.com/docling-project/docling/security/advisories), [Tesseract 보안 공지](https://github.com/tesseract-ocr/tesseract/security/advisories)

**모델 및 데이터.** Kiwi는 학습된 모델을 Apache-2.0으로 배포하고 국립국어원의 세종계획 말뭉치와 모두의 말뭉치를 출처로 표시한다. BGE-M3의 모델 카드는 MIT를 표시하며 MLDR 학습 분할 사용을 설명한다. Docling의 TableFormer 모델 저장소는 CDLA-Permissive-2.0과 Apache-2.0을 함께 표시하고 Heron 모델 카드는 Apache-2.0을 표시한다. 배포 가능한 모델과 원래 학습 자료의 이용 조건은 각 원본을 기준으로 확인한다. [Kiwi NOTICE](https://github.com/bab2min/Kiwi/blob/main/NOTICE), [BGE-M3 모델 카드](https://huggingface.co/BAAI/bge-m3/blob/5617a9f61b028005a4858fdac845db406aefb181/README.md), [TableFormer 모델 카드](https://huggingface.co/docling-project/docling-models/blob/2199320848bb9a8a519d22e4b528185a4f9a6f64/README.md), [Heron 모델 카드](https://huggingface.co/docling-project/docling-layout-heron/blob/8f39ad3c0b4c58e9c2d2c84a38465abf757272d8/README.md)

**성능 및 호환성.** 공개 wheel의 Python 및 운영체제 표지, 소스 배포 여부, CPU 아키텍처를 후보별로 기록했다. 위 표의 바이트 수는 내려받은 파일 크기다. 실행한 조합의 처리 시간, 메모리, 입력 표본과 정확도는 해당 시험 영수증에서 읽는다. 미실행 조합의 수치는 미측정으로 둔다. [공고 수집 비교](../collection/README.md), [문서 파싱 비교](../documents/README.md), [검색 비교](../search/README.md), [기술 평가 결과](../registry/README.md)

**브라우저 실행 시험.** M1의 Python 3.12.16 임시 환경에 공식 SHA-256과 대조한 Playwright 1.65.3 및 greenlet 3.5.0 wheel만 설치했다. 기존 Chrome 158.0.8127.89 실행 파일을 임시 홈에서 Chromium 샌드박스와 함께 한 번 시작했다. 5.34초 후 프로세스가 SIGABRT로 종료됐으며 드라이버는 errno를 제공하지 않았다. 같은 실험에서 CHIRON의 HTML 판독기는 직접 작성한 정적 공고 링크 1개를 읽었고 자바스크립트만으로 구성한 목록에서 링크 0개를 읽었다. 브라우저가 페이지를 만들기 전에 종료되어 두 페이지의 렌더링 결과와 속도, 메모리는 미측정이다. [실행 결과](playwright-launch.json), [실험 코드](probe_playwright.py), [greenlet 배포 정보](https://pypi.org/pypi/greenlet/3.5.0/json)

## 재현

저장소 루트에서 다음 명령을 실행한다. 두 번째 명령의 인수는 공식 배포 파일을 담은 폴더다. 검증기는 기록된 파일명만 읽고, 파일을 풀거나 모듈을 불러오지 않는다. 각 후보의 로컬 파일이 하나 이상 확인되고 발견된 파일들의 바이트 수와 SHA-256이 모두 일치해야 두 번째 명령이 성공한다.

```sh
python verification/prebuilder-oss/catalog/verify_catalog.py
python verification/prebuilder-oss/catalog/verify_catalog.py --archives /path/to/archives --require-all-candidates
```

Mac arm64에 설치된 Chrome 실행 파일과 지정한 wheel 두 개가 있으면 격리 실행을 재현할 수 있다.

```sh
python3.12 -I verification/prebuilder-oss/catalog/probe_playwright.py --archives /path/to/archives --chrome '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome'
```

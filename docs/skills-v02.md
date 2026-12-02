# 외부 기술 후보 탐색과 검토

수집기가 반환한 오류 코드로 내부에서 먼저 시도할 조치와 검토할 기술을 조회할 수 있습니다. 예를 들어 스캔한 이미지에서 `ATTACHMENT_OCR_REQUIRED`가 발생하면, 엔진은 언어와 텍스트층을 확인하도록 안내하고 Tesseract의 버전, 출처, 필요한 권한과 검토 기록을 돌려줍니다.

## 운영자 명령

저장소 또는 소스 ZIP의 루트에서 실행합니다. 조회는 로컬 운영자 CLI에서 제공합니다.

```sh
python run_chiron.py skill-discover ATTACHMENT_OCR_REQUIRED
python run_chiron.py skill-inspect Tesseract
python run_chiron.py skill-discover PARSER_BROKEN --github
python -m unittest tests.test_skill_v02
```

| 입력 예 | 우선 확인할 자료 | 선택 가능한 외부 후보 |
| --- | --- | --- |
| `STRUCTURE_CHANGED` | 전후 게시판 원문과 별도 검증 페이지 | Scrapy, defusedxml |
| `PAGINATION_FAILED` | 공식 다음 페이지 링크와 잘림 사유 | Scrapy |
| `FEED_PARSE_FAILED` | 피드 MIME과 항목 링크 | feedparser, defusedxml |
| `ATTACHMENT_UNSUPPORTED` | 실제 파일 형식과 공식 대체 원문 | pypdf, pyhwp |
| `ATTACHMENT_OCR_REQUIRED` | 텍스트층과 언어 | Tesseract |
| `JS_REQUIRED` | 공개 API, RSS, 사이트 정책 | Playwright |
| `ROBOTS_DISALLOWED`, `LOGIN_REQUIRED`, `CAPTCHA` | 해당 출처 중단과 공식 대체 자료 | 원격 검색 생략 |

`skill-discover`의 기본 결과는 로컬 카탈로그에서 가져옵니다. `--github`를 주면 공개 GitHub API의 저장소 검색 첫 페이지에서 최대 다섯 개 후보의 이름, 공식 저장소 주소와 라이선스 메타데이터를 받습니다. 인증정보를 사용하지 않으며, 검색어는 진단 코드에 대응하는 사전 정의된 기술 용어입니다. 공고 내용, 오류 본문, 사용자 정보는 검색 입력에 포함되지 않습니다. 검색 공급자는 호스트 `api.github.com`과 기존 공개 HTTPS 정책에 한정됩니다. 한 실행의 총 예산은 robots 확인을 포함해 15초, 최대 3회 요청입니다. 공급자가 반환한 설명, README와 스크립트는 읽거나 실행하지 않습니다. [공식 검색 API](https://docs.github.com/en/rest/search/search#search-repositories)

원격 검색 중 일부 결과만 확인한 경우 `remote.status=PARTIAL`을 반환합니다. 공급자 실패 시 `remote.status=FAILED`와 오류 코드가 붙으며 로컬 후보는 조회할 수 있습니다. 접근 정책이나 일시적 네트워크 문제는 우선 내부 정책으로 처리합니다. 현재 개발 환경에서 실제 원격 경로를 실행한 결과는 `ROBOTS_UNVERIFIED`였습니다. 정상 응답의 필터링과 중복 처리는 고정 JSON 응답으로 검증했습니다.

## 검토 및 변경 이력

팀에서 후보를 정식 기록으로 편입할 때는 로컬 카탈로그에 고정 버전, 전체 커밋 SHA, 공식 출처, 라이선스, 허용 권한, 교체 방법 및 검증 근거를 기록합니다. 각 후보의 적용 모듈과 검토한 공식 링크를 확인할 수 있습니다. [기술 카탈로그](../configs/skill_registry.json)

| 현재 상태 | 가능한 다음 상태 |
| --- | --- |
| DISCOVERED | REVIEWED, REJECTED |
| REVIEWED | EVALUATED, REJECTED |
| EVALUATED | APPROVED, REVIEWED, DISABLED, REJECTED |
| APPROVED | ACTIVE, TESTED, EVALUATED, DISABLED, REJECTED |
| TESTED | ACTIVE, EVALUATED, DISABLED, REJECTED |
| ACTIVE | DISABLED |
| DISABLED, REJECTED | REVIEWED |

운영자가 `skill-review`에 판단 사유와 공개 근거 경로를 남깁니다. `--expected-revision`에는 `skill-inspect`가 반환한 `revision_key`를 넣습니다. 배포 파일, 소스 커밋, 권한이나 의존성이 바뀌면 기존 개정의 승인을 다시 사용할 수 없습니다.

`EVALUATED`로 전환할 때 `--comparison <파일>`로 JSON 영수증을 제공합니다. 이 파일은 운영자가 확인한 집계치입니다. 공식 원문, 개인 자료, 자격증명은 넣지 않습니다.

| 필드 | 의미 |
|---|---|
| `revision_key`, `artifact_sha256` | 조회한 카탈로그 개정과 시험한 배포물의 SHA-256입니다. 배포물 지문은 카탈로그의 `artifact_sha256s` 중 하나와 일치해야 합니다. |
| `panel_sha256`, `samples`, `baseline`, `candidate` | 같은 표본에 대한 기준과 후보의 점수, 표본 수와 입력 지문입니다. |
| `new_panel_sha256`, `new_samples`, `new_baseline`, `new_candidate` | 별도 지문을 가진 새 표본에서 두 구현을 다시 비교한 결과입니다. |
| `metric`, `direction` | 비교한 지표와 개선 방향입니다. `higher` 또는 `lower`를 사용합니다. |
| `regressions_passed`, `security_review_passed` | 운영자가 첨부한 근거에서 회귀 검사와 보안 검토의 통과 여부를 확인한 값입니다. |

두 표본에서 해당 지표가 개선되고 두 검사 결과가 모두 참이어야 다음 승인 단계로 갈 수 있습니다. 개선이 없거나 검사를 통과하지 못한 결과도 실험 이력에 남습니다. 기능 검토와 데이터 이용 권한은 운영자가 실제 자료를 확인해 판단해야 합니다. 시스템은 영수증의 형식과 대상 개정, 수치 관계만 확인합니다. 동결 모드는 쓰기를 막습니다. 같은 결정을 재전송하면 최초 기록을 반환하고, 이미 다른 결정을 내린 상태라면 `SKILL_CONFLICT`를 반환합니다.

`skill-inspect`는 최근 30건의 판단, 집계 영수증과 해당 개정 키를 보여 줍니다. 기존 `TESTED` 및 `APPROVED` 기록은 유지됩니다. 이 기록으로 새 활성화 결정을 내리려면 현재 개정의 비교 결과를 등록해 승인받아야 합니다. v0.3.1에서 운영 중이던 네 구성 요소의 개정은 기본값을 유지합니다. 후보의 카탈로그 상태값만 수정하면 `skill-inspect`와 `skill-discover`의 실제 운영 상태는 발견 단계로 표시됩니다. 활성화는 운영자의 메타데이터 결정이며, 설치나 제품 코드 실행은 별도의 배포 경로에서 처리합니다.

## 격리 비교 실행

```sh
python run_chiron.py skill-discover ATTACHMENT_FAILED --evaluate
python run_chiron.py skill-discover FEED_PARSE_FAILED --evaluate
python run_chiron.py skill-discover DOCUMENT_STRUCTURE_REQUIRED
python run_chiron.py skill-discover KOREAN_TOKENIZATION
python run_chiron.py skill-discover SEMANTIC_RETRIEVAL
python run_chiron.py skill-discover APPLICATION_CLAIM_REVIEW
```

기본 비교기는 고정된 PDF 두 개와 합성 XML 네 개만 읽습니다. 카탈로그에 있는 pypdf와 defusedxml의 버전, 커밋, 설치 파일 지문을 대조한 뒤 하위 프로세스에서 파서를 실행합니다. 로컬 설치본이 없거나 검토한 파일과 다르면 진단 코드만 반환합니다. 이 과정에서 카탈로그 상태와 개인 DB를 변경하지 않습니다. 새 외부 후보의 표본과 처리 속도는 [연구 카탈로그](../verification/prebuilder-oss/catalog/candidates.json)에서 확인할 수 있습니다. [실행 기록과 한계](../verification/prebuilder-oss/registry/README.md)

## 공식 자료와 시험 결과

2026년 11월 28일에 공식 자료로 확인한 사항입니다. 각 카탈로그 항목에 버전, 측정 범위, 전체 SHA가 확보된 경우 해당 커밋 링크가 들어 있습니다. 아래 후보를 위해 프로젝트에 추가한 Python 런타임 의존성은 없습니다.

| 후보 | 검토 버전 | 적용 검토 내용 |
| --- | --- | --- |
| Scrapy | 2.20.0 | 선언형 규칙과 페이지 순회를 대체할 후보. 실행기 변경 전 사이트별 요청 예산 대조가 필요합니다. [릴리스](https://github.com/scrapy/scrapy/releases/tag/2.20.0) |
| pypdf | 7.2.0 | 텍스트층이 있는 PDF의 페이지별 추출 후보. 스캔한 이미지에는 별도 OCR 평가가 필요합니다. [공식 안내](https://pypdf.readthedocs.io/en/stable/user/extract-text.html) |
| defusedxml | 0.7.1 | 기존 개발 환경에서 바이트 입력 경로를 시험했습니다. [소스 커밋](https://github.com/tiran/defusedxml/commit/ebff1b493751e2f0775314bdd4188d64f07ea184) |
| feedparser | 6.0.14 | RSS와 Atom 변형에 대한 후보. 네트워크 읽기는 CHIRON에서 제어하고 수집한 바이트의 파싱을 비교합니다. [변경 기록](https://feedparser.readthedocs.io/en/latest/changelog/) |
| Playwright | 1.65.2 | 사이트가 허용한 JS 렌더링 후보. 브라우저의 추가 요청과 실행 권한 검토가 남았습니다. [릴리스](https://github.com/microsoft/playwright-python/releases/tag/v1.65.2) |
| Tesseract | 5.5.5 | 한국어 OCR 후보. 언어 모델, 이미지별 정확도 및 실행 시간 실측이 남았습니다. [공식 안내](https://tesseract-ocr.github.io/tessdoc/) |
| pyhwp | 0.1b15 | 구형 HWP 후보. 버전과 AGPL-3.0-or-later 배포 표시는 확인했으나 릴리스 SHA와 현재 Python 호환성은 미확인입니다. [릴리스 정보](https://pypi.org/project/pyhwp/0.1b15/) |

기존 Opportunity Radar Python 3.14.7 가상환경에서 이미 설치된 defusedxml 0.7.1과 표준 ElementTree를 공개 네트워크가 필요 없는 합성 Atom 문서로 비교했습니다. 두 구현 모두 100개 항목 중 100개를 읽었습니다. 100회씩 5회 반복한 그룹의 중앙값은 문서 하나당 표준 구현 0.057 ms, defusedxml 0.145 ms였습니다. 이 단일 구조 표본은 온전한 XML의 파싱 시간만 측정합니다. 대규모나 손상된 문서에 대한 안전성, 실제 사이트의 피드 호환성 및 일반적인 성능 향상은 미측정입니다.

다음 코드는 defusedxml 0.7.1이 이미 설치된 개발 환경에서 같은 입력과 산식을 재현합니다.

```python
from statistics import median
from timeit import repeat
from xml.etree import ElementTree
from defusedxml import ElementTree as safe_tree

body = (
    b'<feed xmlns="http://www.w3.org/2005/Atom">'
    + b"".join(f"<entry><id>{i}</id></entry>".encode() for i in range(100))
    + b"</feed>"
)
for parser in (ElementTree.fromstring, safe_tree.fromstring):
    timings = repeat(lambda: parser(body), number=100, repeat=5)
    print(len(parser(body)), round(median(timings) * 1000 / 100, 3))
```

## 모듈 확장

[레지스트리](../src/chiron/skill_registry.py)는 v0.1 JSON 검사, 검토 대상 버전 해시, 상태 전환, 영속 이력을 담당합니다. [기술 탐색](../src/chiron/skill_discovery.py)은 실패 코드와 필요한 기능의 대응, 로컬 후보 선택, 승인된 공개 저장소 검색을 담당합니다. 신규 공급자는 `CandidateProvider.search(need)`에 맞춰 메타데이터와 불완전 응답 여부를 반환합니다. 앱에서 신뢰한 구현을 명시적으로 주입하며 설정 파일에서 클래스를 동적으로 읽거나 실행하는 경로는 없습니다. 공급자를 추가할 때는 허용 호스트, 요청 비용, 데이터 범위, 독립 시험 결과를 함께 기록합니다. [회귀 테스트](../tests/test_skill_v02.py)

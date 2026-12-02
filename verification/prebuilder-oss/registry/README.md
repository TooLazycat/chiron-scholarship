# M16의 PDF와 XML 후보 비교

공개 v0.3.1의 제품 커밋 `13a8d81`과 개발 중인 M16 비교기를 같은 입력으로 실행했습니다. MacBook Air M1과 8GB RAM에서 새 Python 3.14 가상환경에 검증한 로컬 두 파서만 두고, 입력은 저장소의 합성 PDF 두 개와 XML 네 개로 제한했습니다. [시각, 입력별 점수, 실행 시간과 최대 RSS](comparison.json)

| 표본 | 공개 v0.3.1 기본 경로 | 비교한 구현 | 결정 |
|---|---:|---|---|
| 한국어 PDF, 이미지 전용 PDF | 2/2. pypdf 설치 상태 | PDFKit 1/2, pypdf 2/2. 두 경로 모두 한국어 두 줄을 읽었고 pypdf는 이미지 전용 파일에 OCR 필요 상태를 반환했습니다. | 공개 알파의 pypdf 경로를 유지합니다. |
| Atom, CDATA를 쓴 RSS, 손상된 XML, 문서형 선언 | 4/4 | 내장 XML 파서와 defusedxml 0.7.1 각각 4/4 | 이 표본에서 교체 이득을 확인하지 못했습니다. |

이 숫자는 합성 파일에서 기대한 반환값과 일치한 건수입니다. 새 실제 공고의 성능은 이 실험에서 확인하지 않았습니다. 시간은 비교 프로세스의 벽시계 시간입니다. 최대 RSS는 부모와 가장 큰 자식 프로세스를 구분했습니다. 이 수치로 두 파서의 일반 처리 속도를 비교할 수 없습니다.

pypdf는 프로젝트가 검증한 wheel SHA-256과 일치하는 파일에서 가져왔습니다. defusedxml의 파이썬 파일 11개는 공식 Git 커밋의 blob ID와 대조했습니다. 두 패키지의 트리 지문은 파일의 상대경로, NUL 한 바이트와 내용의 SHA-256 바이트를 경로순으로 결합해 계산했습니다. 소스 지문은 배포 wheel 지문과 따로 기록했습니다. pypdf의 `GHSA-q8xc-gmv4-62h9`는 시험한 7.2.0을 수정 버전에 포함합니다. 이 개별 공지로 전체 의존성의 안전성을 판정할 수 없습니다. [pypdf 버전](https://pypi.org/project/pypdf/7.2.0/), [수정 범위](https://github.com/py-pdf/pypdf/security/advisories/GHSA-q8xc-gmv4-62h9), [defusedxml 공식 파일 목록](https://github.com/tiran/defusedxml/tree/ebff1b493751e2f0775314bdd4188d64f07ea184/defusedxml)

아래 명령은 Mac에서 이미 검토한 wheel 경로와 defusedxml 0.7.1을 설치한 환경의 site-packages 경로를 인수로 받습니다. 재실행 때 새 결과 경로를 지정하면 기존 기록을 보존할 수 있습니다.

```sh
python3.14 -I -B verification/prebuilder-oss/registry/verify.py --pypdf-wheel /path/to/pypdf-7.2.0-py3-none-any.whl --defusedxml-site /path/to/site-packages --output /tmp/chiron-m16-comparison.json
```

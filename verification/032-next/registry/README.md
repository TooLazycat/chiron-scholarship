# M16 공개 수집 오류에서 후보 평가까지

2026년 12월 2일 MacBook Air M1, CPython 3.14.7에서 `9664890`과 `7a23d3e`를 비교했다. 세 번의 첨부 오류, 두 번의 피드 오류, 한 번의 robots 확인 실패를 합성 스캔 6건으로 구성했다. 과거 서울대 게시판의 직접 HTTPS 실패 1건은 별도의 `live_snapshot`으로 재생했다. [입력 지문·명령별 결과·시간](comparison.json)

| 실행 | 실제로 시작한 고정 파서 비교 | 소요 시간 |
|---|---:|---:|
| rc1에서 스캔 6건의 오류 코드를 각각 `skill-discover --evaluate`에 입력 | 5회 | 6.636초 |
| 새 공개 DB에서 `skill-monitor --mode fixture` 1회 | 2회 | 2.498초 |
| 같은 DB에서 재호출 | 0회 | 0.187초 |
| 서울대 게시판의 과거 robots 확인 실패 재생 | 0회 | 별도 측정 없음 |

시간에는 Python과 CLI 시작 비용이 포함된다. rc1에서 운영자가 오류를 미리 모아 후보별로 한 번만 실행하면 중복 비교를 줄일 수 있다. 새 명령은 이 처리를 자동으로 수행하고, 어떤 수집 스캔과 후보 개정이 평가를 유발했는지 보존한다.

pypdf는 한국어 텍스트 추출과 이미지 전용 PDF의 OCR 분기 두 항목을 모두 통과했다. macOS PDFKit 경로는 1/2였다. pypdf 설치 환경에서 CHIRON의 기본 PDF 어댑터는 이미 pypdf이므로 후속 조치는 기존 어댑터 유지다. 피드 표본 네 건에서는 기본 XML 파서와 defusedxml이 각각 4/4였다. 두 기술 모두 `REVIEWED` 상태였고 운영 심사 기록은 0건이었다. [rc1에서 사용한 고정 시험 자료와 소스 지문](../../prebuilder-oss/registry/README.md)

## 수집기가 생성한 진단으로 실행한 재현

두 개의 잘린 피드와 공개 HWP 원본을 각각 수집하고, 임시 공개 DB에 저장한 뒤 운영자 CLI를 실행했다. RSS와 Atom은 피드 목록 처리 경로를 통과했다. HWP 파일은 개발용 JSON 목록, 공고 상세 본문의 첨부 링크, 문서 수신과 판독 경로를 거쳤다. 수정 전 `25405d8`과 수정 후 `7a23d3e`에 같은 입력과 환경을 사용했다. [스캔 ID·원인·후보별 실행 기록](routing.json)

| 입력 | 수정 전 | 수정 후 |
|---|---|---|
| 잘린 RSS | 일반 마크업 후보, 실제 비교 0회 | 피드 후보 2개, 고정 defusedxml 비교 1회 |
| 잘린 Atom | 일반 마크업 후보, 실제 비교 0회 | 피드 후보 2개, 직전 XML 비교 결과 재사용 |
| 업스트림 `sample-5017.hwp` | 일반 첨부 분류로 pypdf 비교 1회 | HWP 수동 심사 후보 pyhwp, pypdf 비교 0회 |

피드 두 건의 최상위 수집 상태는 `INVALID_RESPONSE`이고 HWP는 `ATTACHMENT_UNSUPPORTED`다. 수집 단계가 기록한 구체적인 원인이 다음 평가를 결정한다. HWP 라우팅은 파일명 접미사와 OLE 헤더를 사용한다. 파일 내용의 자격 조건을 판독하는 작업은 별도의 문서 실험에서 다뤘다. [HWP 소스 및 입력 지문](../documents/hwp5.json)

## 재현

검토한 두 파서만 준비한 별도의 Python 환경에서 소스 체크아웃의 아래 명령을 실행한다. 비교기는 설치된 pypdf와 defusedxml의 패키지 트리 SHA-256을 확인하고, Git에서 기준 커밋의 파일을 임시 디렉터리로 읽는다. 실행마다 빈 임시 데이터 디렉터리와 새 결과 파일을 사용한다.

```sh
python -I -B verification/032-next/registry/compare.py --output /tmp/chiron-m16-monitor-result.json
python -I -B verification/032-next/registry/routing.py --hwp-file /path/to/sample-5017.hwp --output /tmp/chiron-m16-routing.json
```

프로브는 고정 합성 입력을 사용한다. 이번 비교는 공고 검색이나 추천 정확도를 측정하지 않았다. 실제 수집 장애 재생에서는 카탈로그가 robots 정책 확인을 내부 조치로 분류하는지 확인했다. [원래 HTTPS 보고서](../../prebuilder-oss/collection/onboarding.json), [비교 실행 코드](compare.py), [동시 작업·동결·복구 회귀](../../../tests/test_skill_monitor.py)

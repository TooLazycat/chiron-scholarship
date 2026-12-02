# 공개 제목 검색과 실제 추천 경로

2026년 12월 2일 Apple M1 MacBook Air 8 GB, macOS 27.2.1에서 v0.3.1의 코드와 개발 브랜치를 같은 질의로 비교했다. 제목 실험은 Python 3.12.16과 SQLite 3.53.1을 사용했다. 개인 DB는 생성한 예제 계정으로 매번 새로 만들었다. 공개 제목의 관련성과 필수 자격에는 서로 다른 정답을 사용했다. [실행 결과와 질의별 상위 ID](results.json), [실험 코드](evaluate.py)

## 검색 품질과 비용

개발 목록은 과거 공개 공고 134개, 관련 제목이 있는 질의 10개, 관련 제목이 없는 질의 1개다. 이 목록의 정답은 기존 체크포인트의 개발용 정답이다. 서울대 게시판의 다른 제목 4개로 별도 목록을 구성하고, 순위 함수를 조정하지 않은 상태에서 4개의 관련 질의와 무관 질의 1개를 실행했다. 양성 질의별 Recall@5와 이진 관련성 NDCG@5를 구해 산술평균했다. 서울대 목록에는 제목이 4개뿐이므로 상위 5개 재현율의 변별력이 낮다. 개발자가 정한 정답이며 팀원 독립 정답 20건은 사용하지 않았다. [기존 정답](../../prebuilder-checkpoint/ranking-interim.json), [서울대 목록 보관본](../../collection-032/snu-sees/bundle.json)

| 방식 | 개발 Recall@5 / NDCG@5 | 서울대 Recall@5 / NDCG@5 | 개발 준비 ms | 개발 질의 p50 / p95 ms | 개발 최대 RSS MiB |
| --- | ---: | ---: | ---: | ---: | ---: |
| v0.3.1 제목과 관심 단어 교집합 | .5774 / .6597 | .50 / .50 | 41.7 | .475 / 6.832 | 29.9 |
| SQLite FTS5 단어 OR, BM25 | .6024 / .6765 | .50 / .50 | 4.2 | .0065 / .0157 | 28.3 |
| Kiwi 형태소 + FTS5 BM25 | .7024 / .7498 | .75 / .75 | 1654.0 | .0369 / .1007 | 540.3 |
| 한글 두 음절 + FTS5 BM25 | .7357 / .8000 | 1.00 / 1.00 | 4.2 | .0115 / .0289 | 28.2 |
| 한글 두 음절 + Python BM25 | .7357 / .8000 | 1.00 / 1.00 | 1.7 | 1.054 / 1.141 | 27.0 |
| 체크포인트 문서 문맥 벡터 | .8024 / .8336 | .75 / .75 | 1.7 | 5.965 / 6.245 | 26.7 |
| NumPy TF-IDF + LSA | .7357 / .7759 | 1.00 / 1.00 | 115.2 | .040 / .044 | 45.4 |
| 체크포인트 단어와 두 음절, 문맥 결합 | .8857 / .9237 | 1.00 / 1.00 | 1.8 | 7.527 / 7.844 | 27.1 |
| v0.3.1 실제 개인 추천, 명시적 키워드 | .4024 / .4765 | .00 / .00 | 178.9 | 13.107 / 14.572 | 40.7 |
| 개발 브랜치 실제 개인 추천, 의미 모드 | .8857 / .9237 | 1.00 / 1.00 | 116.5 | 36.539 / 38.083 | 38.1 |

각 목록에서 모든 방식은 무관 질의를 빈 목록으로 반환했다. 양성 질의는 제목 수준의 관련성을 측정한다. 실제 개인 추천 두 행은 같은 키워드와 합성 선호 분야를 해당 버전의 서비스에 전달했다. 이 경로에는 DB 읽기, 공고 병합, 자격 평가, 결과 직렬화를 위한 자료 구성이 포함된다. v0.3.1은 명시적 키워드의 연속 문자열을 포함한 제목을 먼저 선택한다. 한 번의 초기 실행 후 질의별로 세 차례 반복했다. 준비 시간에는 해당 방식이 새 프로세스에서 모듈을 불러오고 색인이나 DB를 만드는 시간이 포함된다. RSS는 인터프리터를 포함한 전체 프로세스의 최대값이다. [질의별 ID와 환경 지문](results.json)

FTS5의 단어 색인에서 Kiwi를 사용하면 개발 재현율이 0.1000 높아졌지만, 한글 두 음절 FTS5가 더 높은 재현율과 낮은 메모리 사용량을 보였다. NumPy 2.3.5를 이용한 잠재 의미 분석은 공개 제목의 두 음절 TF-IDF 행렬을 최대 32차원으로 줄이고 코사인 유사도로 검색했다. 이 실험에서 결합 순위를 대체할 품질 이득을 확인하지 못했다. Kiwi와 NumPy는 제품 의존성에 추가하지 않았다. 두 방식은 같은 공개 제목 공급자를 바꾸어 다시 시험할 수 있다. [LSA와 Kiwi 비교 코드](evaluate.py)

## FTS5가 같은 점수에서 줄인 시간

SQLite 기본 BM25와 체크포인트의 양의 IDF 공식은 다르다. 별도 어댑터는 FTS5의 단어별 문서 위치와 빈도로 체크포인트의 두 BM25 항을 계산하고 같은 문맥 점수를 결합한다. 각 문서를 직접 비교한 개발 1,474쌍, 서울대 20쌍에서 점수 최대 절대차가 0이었다. 같은 프로세스에서 재구성과 색인 재사용을 각각 세 차례 반복했다. [동등성 실험](fts_equivalence.py), [전체 결과](results.json)

| 목록 | 기존 결합 p50 ms | 매 요청 새 FTS5 색인 p50 ms | 기존 FTS5 색인 재사용 p50 ms |
| --- | ---: | ---: | ---: |
| 개발 134개 | 8.0139 | 9.1131 | 6.4114 |
| 서울대 4개 | .9060 | 1.3470 | .9184 |

개발 목록에서 같은 색인을 재사용할 때 질의 중앙값이 1.60 ms 줄었다. 매 요청마다 색인을 만드는 현재 서비스 형태에서는 더 오래 걸렸고, 서울대 4개 목록에서 색인을 재사용한 두 실행의 중앙값 차이는 각각 +0.012 ms와 −0.007 ms였다. 선택형 의미 추천은 체크포인트 구현을 유지한다. 공유 색인 도입에는 범위 필터, 원문 갱신과 삭제, 동일 읽기 트랜잭션에서의 점수 일치에 대한 서비스 수준 검증이 필요하다. [FTS5 색인 및 보조 표](https://sqlite.org/fts5.html)

점수기 소스의 줄바꿈을 정리한 뒤 같은 명령으로 전 방식을 다시 실행했다. 두 실행의 상위 ID, 순위 지표, 무관 질의 결과와 점수 동등성은 같았다. 개발 목록에서 다시 측정한 기본, 새 색인, 재사용 색인의 중앙값은 각각 7.3273, 8.1056, 5.9137 ms였다. 각 실행 시각, 점수기 및 실험 코드의 SHA-256은 해당 JSON에 남겼다. [재실행 전체 결과](results-repeat.json)

## 실제 진입점과 필수 자격

3개 공고와 4개 프로필로 만든 별도 합성 정답에서, v0.3.1의 `ranked`, `eligibility`와 개발 브랜치의 세 모드가 각각 적격 3/3을 회수했다. 나머지 9쌍 중 적격으로 확정한 수는 모두 0이었다. 관련도와 자격은 서로 다른 필드다. `semantic`에 무관 검색어 ‘희귀망원경’을 명시하면 12쌍 모두 반환 목록에서 빠졌다. Python 3.14.7 환경에서 실제 CLI와 stdio MCP를 호출해 모든 목록의 ID와 순서를 대조했다. 접수 기간 미상의 개발용 공고이므로 실모집의 적격 재현율은 추가 검증이 필요하다. [실행 코드](check_entrypoints.py), [v0.3.1](entrypoints-v031.json), [개발 브랜치](entrypoints-branch.json)

## 비교한 외부 기술

| 기술 | 버전, 라이선스와 운용 조건 | 판정 |
| --- | --- | --- |
| SQLite FTS5 | 해당 Python에 들어 있는 SQLite 3.53.1. 퍼블릭 도메인. 별도 배포 파일과 모델이 없고, 사용 가능 여부는 각 플랫폼에서 링크한 SQLite의 빌드 설정에 달려 있다. 정확한 SQLite 소스 지문을 결과에 기록했다. | M1에서 실제 실행. Win/Linux와 다른 Python/SQLite 조합의 속도는 미측정. [공식 문서](https://sqlite.org/fts5.html), [3.53.1](https://sqlite.org/releaselog/3_53_1.html), [알려진 취약점](https://sqlite.org/cves.html) |
| kiwipiepy 0.25.1, Kiwi 모델 0.25.0 | 2026-11-20 릴리스, 커밋 `5ef9adb058a0dd54fae1b806abe03c02cf1824a2`. 한국어 형태와 품사 분석. M1용 cp39-abi3 휠 6,199,869 B, 모델 압축 파일 87,880,618 B. NumPy와 tqdm 4.67.1을 사용했다. 분석기와 배포 모델은 Apache-2.0이다. 세종 말뭉치와 모두의 말뭉치 출처와 배포 고지를 별도로 확인해야 한다. | 공개 제목과 질의를 같은 `cong` 분석기로 처리해 명사, 용언, 어근, 외국어와 숫자를 색인했다. Mac ARM/x86, Windows 및 Linux 배포 파일이 있으나 여기서 실제 조합은 M1/Python 3.12였다. [릴리스](https://github.com/bab2min/kiwipiepy/releases/tag/v0.25.1), [공식 휠](https://pypi.org/project/kiwipiepy/0.25.1/), [모델](https://pypi.org/project/kiwipiepy-model/0.25.0/), [훈련 자료 출처](https://github.com/bab2min/Kiwi/blob/main/NOTICE) |
| FlagEmbedding 1.4.2, BAAI/bge-m3 | 릴리스 커밋 `fd1a2bdf69488ffebe0327999d4400d8c8058a0b`. 다국어 밀집 벡터, 어휘와 다중 벡터 검색. MIT 코드와 MIT 모델 카드가 있으며 학습 데이터의 조건은 별도다. 래퍼 휠 250,528 B, SHA-256 `35e33a08e8ed5e299eabbe3bc23518eb66a424dd29ee08fb3802bf9aef9e9bf2`. 모델 리비전 `5617a9f61b028005a4858fdac845db406aefb181`의 PyTorch 가중치 한 파일만 2,271,145,830 B, LFS SHA-256 `b5e0ce3470abf5ef3831aa1bd5553b486803e83251590ab7ff35a117cf6aad38`. | 휠 메타데이터와 모델 카드를 검토했다. torch, transformers, datasets, accelerate, sentence-transformers, PEFT 등 네이티브 실행 조합을 별도로 검증해야 한다. 가중치 추론, 플랫폼별 Python 3.12~3.14 설치, RSS와 품질은 미측정. [릴리스](https://github.com/FlagOpen/FlagEmbedding/releases/tag/v1.4.2), [패키지](https://pypi.org/project/FlagEmbedding/1.4.2/), [고정 모델 카드](https://huggingface.co/BAAI/bge-m3/blob/5617a9f61b028005a4858fdac845db406aefb181/README.md), [모델 파일](https://huggingface.co/BAAI/bge-m3/tree/5617a9f61b028005a4858fdac845db406aefb181) |

PyPA advisory-db의 2026-12-01 스냅샷에서 kiwipiepy, kiwipiepy-model, FlagEmbedding 이름으로 등록한 항목을 찾지 못했다. 이 조회의 범위는 해당 Python 패키지명이다. Kiwi와 NumPy의 네이티브 코드, 미설치 Torch 전이 의존성, 다른 플랫폼과 향후 공지는 별도 검토 대상이다. 핀과 해시는 실행한 바이트를 식별한다. [사용한 공개 목록](https://github.com/pypa/advisory-database/tree/4ce8decc63bec36f165a8e1ff3293f2db708c4e9)

## 재현

v0.3.1의 `src`와 일치하는 별도 체크아웃 경로를 지정한다. 비교기는 커밋과의 차이 및 추적하지 않는 소스 파일을 확인한다. 공개 공고와 합성 프로필만 임시 디렉터리로 전달하고 방식별로 격리한 Python 프로세스를 시작한다. Kiwi는 미리 확인한 macOS arm64 휠, 모델 자료와 tqdm 휠의 SHA-256을 검사하고 직접 풀어 사용한다. 모델 패키지의 빌드 스크립트는 이 절차에서 실행하지 않는다. `--numpy-python` 및 `--kiwi-archives`를 생략해도 표준 라이브러리 비교를 실행할 수 있다. 같은 런타임에서 비교하려면 첫 번째 명령의 Python과 `--numpy-python`을 동일하게 지정한다. [파일별 고정 해시와 실행 코드](evaluate.py)

```sh
python verification/prebuilder-oss/search/evaluate.py --baseline ../chiron-alpha-031 \
    --numpy-python /path/to/reviewed/python --kiwi-archives /path/to/verified/archives
python verification/prebuilder-oss/search/check_entrypoints.py --engine ../chiron-alpha-031 --baseline
python verification/prebuilder-oss/search/check_entrypoints.py --engine .
```

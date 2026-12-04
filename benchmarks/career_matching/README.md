# 직무별 경험 배정 비교

[개발 표본](development.json)은 가상의 직무 5개와 문항 14개를 담는다. 경험 7개 가운데 사용자가 확인한 6개만 검색한다. 정답은 관련 경험 9개와 배정 보류 5개다. 문항 순서와 포트폴리오를 고정해 같은 비교를 네 번 실행했다. 배정 결과와 오답, 환경, 최초 1회 및 뒤이은 3회의 중앙 응답 시간은 [측정 기록](macos-arm64.json)에 있다. 시간은 문항 전체를 처리한 배치 기준이다.

M10의 단어 BM25, 한글 2글자 BM25, 문맥 벡터와 결합 검색을 기존 기준으로 삼았다. Kiwi 비교에서는 명사, 외국어, 동사와 형용사를 골라 같은 BM25로 점수화한다. MiniLM 비교에서는 attention mask로 토큰을 평균한 뒤 문장 벡터 간 코사인 유사도를 계산한다. 두 비교군은 점수가 양수인 후보에서 최상위를 고른다. 이 규칙은 미관련 질문에 대한 신경망의 거절 임계값을 학습하지 않는다. M13 배정기는 같은 적합도 안에서 여러 문항에 다른 경험을 배정한다.

Mac ARM64 개발 표본에서 기본 근거 배정은 14/14, 네 가지 기존 검색 방식은 각각 12/14, 형태소 BM25는 12/14, 양자화 MiniLM은 7/14였다. 양자화 모델은 근거 없는 문항 5개에 모두 경험을 배정했다. 개발 중 한국어 어간 하나를 영문 한 글자 기술명으로 처리해 생긴 누락을 고친 뒤의 결과다. 독립 표본의 정확도와 지원 준비 시간 절감은 별도 평가가 필요하다.


[후속 표본](transfer.json)은 새 직무 5개와 문항 15개를 담는다. 첫 측정에서 기본 방식은 12/15였으며 노무와 심장 수술을 다루지 않은 경험을 각각 일반 상담과 기록이라는 공통점만으로 연결했다. 보완 뒤에는 문항에서 지정한 주제가 개인 기록에 모두 있는지 확인한다. 같은 표본을 다시 시험한 결과 14/15였고 근거 없는 요청 6건을 모두 보류했다. 녹취록 대조 경험을 ‘전사본 검증’ 문항에 연결하지 못했다. 이 표본을 수리에 쓴 만큼 보완 뒤 점수는 재시험 결과다. [첫 관찰](development-before-fix.json) [개발 표본 수정 전](development-before-grounding.json) [후속 표본 수정 전](transfer-before-grounding.json) [후속 표본 재시험](transfer-macos-arm64.json)

## 재현

아래 명령을 저장소 루트에서 실행한다. Python 표준 라이브러리만 있으면 제품과 네 가지 기존 검색 방식을 비교할 수 있다. 선택 비교에 필요한 패키지와 모델은 사용자 자료, 제품 가상환경과 분리한다.

```sh
PYTHONPATH=src python3 benchmarks/career_matching/compare.py
```

이번 Mac 실험은 Python 3.12, kiwipiepy 0.25.1, kiwipiepy-model 0.25.0, onnxruntime 1.32.0과 tokenizers 0.23.3을 사용했다. 같은 MiniLM 측정을 재현하려면 모델 저장소의 아래 리비전에서 `tokenizer.json`과 `onnx/model_qint8_arm64.onnx`를 받아 한 디렉터리에 둔다. 평가기는 [두 파일의 SHA-256](minilm.py)을 대조한 뒤 로컬 CPU에서 계산한다. 모형과 토크나이저의 크기는 각각 118,412,398바이트와 9,081,518바이트다. 제품에 모형 파일을 포함하지 않는다.

```sh
PYTHONPATH=src python3 benchmarks/career_matching/compare.py --encoder-dir /path/to/local-model
```

## M16 도입 판단

Kiwi의 설치 메타데이터에는 Apache-2.0과 구성요소별 라이선스 파일이 있고 MiniLM 모델 카드는 Apache-2.0을 명시한다. 이번 실험에서 두 방식 모두 기본 근거 배정의 정확도를 높이지 못해 런타임 의존성 추가를 보류했다. 두 후보의 코드는 합성 자료로 독립 실행할 수 있고 모델은 공개 패키지에 재배포하지 않는다. [Kiwi 소스와 배포 정보](https://github.com/bab2min/kiwipiepy) [MiniLM 모델과 고정 리비전](https://huggingface.co/sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2/tree/e8f8c211226b894fcb81acc59f3b34ba3efd5f42)

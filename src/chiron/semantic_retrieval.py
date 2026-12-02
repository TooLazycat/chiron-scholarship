"""Local BM25 and document-context term embeddings over the scoped opportunity titles."""

import math
import re
import unicodedata
from collections import Counter, defaultdict
from itertools import chain, pairwise

# Short, hand-authored reference contexts supplement the current titles when two
# names for a concept do not co-occur there (especially across Korean and English).
REFERENCE_CONTEXTS = (
    "장학금 장학생 학자금 등록금 scholarship tuition",
    "생활비 생계비 주거비 기숙사 주거 housing",
    "국제교류 교환학생 어학연수 유학 exchange abroad",
    "인턴 인턴십 현장실습 직무체험 internship intern",
    "창업 창업자 스타트업 기업가 entrepreneurship startup",
    "공모전 경진대회 콘테스트 competition contest",
    "봉사 자원봉사 사회공헌 volunteer volunteering",
    "채용 인사 리크루팅 인재채용 recruiting recruitment hr",
    "전력 전력망 계통 송전 배전 변전 발전 전기 power grid",
    "로봇 로보틱스 제어 자동화 robot robotics control automation",
    "프로그래밍 코딩 소프트웨어 개발자 개발 software programming developer",
    "인공지능 머신러닝 딥러닝 기계학습 ai machine learning",
    "데이터 통계 분석 애널리틱스 data analytics statistics",
    "보건 의료 간호 간호사 병원 환자 nursing healthcare",
    "법률 법무 변호사 법학 lawyer attorney legal",
    "물류 배송 유통 운송 logistics delivery distribution",
    "음악 연주 공연 콘서트 버스킹 music performance concert",
    "마케팅 광고 홍보 브랜딩 marketing advertising brand",
)
POSTING_TERMS = frozenset({"공고", "공고문", "모집", "모집공고", "안내", "신청", "접수"})
BOILERPLATE = POSTING_TERMS | {"채용공고", "사업", "대상", "년도", "하반기", "상반기"}
WORDS = re.compile("[가-힣]+|[a-z0-9]+")


def words(text):
    return WORDS.findall(unicodedata.normalize("NFKC", text).casefold())


def korean_terms(text):
    """Hangul bigrams cross spacing, never punctuation or a change of script."""
    compact = re.sub(
        r"(?<=[가-힣])\s+(?=[가-힣])", "", unicodedata.normalize("NFKC", text).casefold()
    )
    for run in WORDS.findall(compact):
        if "가" <= run[0] <= "힣" and len(run) > 1:
            yield from (a + b for a, b in pairwise(run))
        else:
            yield run


def _bm25(documents, query):
    q = set(query)
    frequencies = [Counter(tokens) for tokens in documents]
    df = Counter(term for doc in frequencies for term in q.intersection(doc))
    lengths = [doc.total() for doc in frequencies]
    average = sum(lengths) / len(lengths) if lengths else 0
    if not average:
        return [0.0] * len(documents)
    idf = {term: math.log1p((len(documents) - n + 0.5) / (n + 0.5)) for term, n in df.items()}
    ranks = []
    for doc, length in zip(frequencies, lengths, strict=True):
        k = 1.2 * (0.25 + 0.75 * length / average)
        ranks.append(sum(idf[t] * 2.2 * doc[t] / (doc[t] + k) for t in sorted(q.intersection(doc))))
    return ranks


# A compound such as "체험형인턴" may also contribute the known word "인턴".
_REFERENCE_WORDS = sorted(
    {
        word
        for line in REFERENCE_CONTEXTS
        for word in words(line)
        if len(word) >= 2 and "가" <= word[0] <= "힣"
    }
)


def _content_words(text):
    tokens = set(words(text)) - BOILERPLATE
    return sorted(
        {w for w in tokens if not w.isdecimal()}
        | {w for w in _REFERENCE_WORDS if any(w in token for token in tokens)}
    )


_REFERENCE_TERMS = tuple(_content_words(line) for line in REFERENCE_CONTEXTS)


def _context_scores(titles, query):
    """Each term vector has one axis per context in which that term occurred.

    The normalized query is the IDF-weighted sum of its unit term vectors. Each
    title score is the IDF-weighted mean cosine of its terms with that query.
    Sparse postings avoid constructing a document-by-document matrix.
    """
    docs = [_content_words(title) for title in titles]
    context_count = len(docs) + len(_REFERENCE_TERMS)
    postings = defaultdict(list)
    for axis, tokens in enumerate(chain(docs, _REFERENCE_TERMS)):
        for token in tokens:
            postings[token].append(axis)
    idf = {t: math.log1p(context_count / len(axes)) for t, axes in postings.items()}
    query_vector = Counter()
    for token in _content_words(query):
        axes = postings.get(token, ())
        if axes:
            component = idf[token] / math.sqrt(len(axes))
            for axis in axes:
                query_vector[axis] += component
    norm = math.sqrt(sum(value * value for value in query_vector.values()))
    if not norm:
        return [0.0] * len(titles)
    alignment = {
        token: sum(query_vector[a] for a in axes) / (norm * math.sqrt(len(axes)))
        for token, axes in postings.items()
    }
    return [
        sum(idf[t] * alignment[t] for t in tokens) / sum(idf[t] for t in tokens) if tokens else 0.0
        for tokens in docs
    ]


def score_titles(documents, query):
    """Scores for one request. No profile, title, index or query is persisted."""
    documents = list(documents)
    titles = [title for _, title in documents]
    # A posting that shares only recruitment boilerplate offers no evidence of a topic.
    # Keep the query's original punctuation between meaningful words for Hangul bigrams.
    topic = WORDS.sub(
        lambda token: "." if token[0] in POSTING_TERMS else token[0],
        unicodedata.normalize("NFKC", query).casefold(),
    )
    bm25 = _bm25([words(t) for t in titles], words(topic))
    korean = _bm25([list(korean_terms(t)) for t in titles], korean_terms(topic))
    context = _context_scores(titles, topic)
    return {
        key: {
            "word_bm25": word,
            "korean_bm25": ko,
            "context_embedding": embedding,
            "fusion": (word / (word + 3) + ko / (ko + 3) + embedding) / 3,
        }
        for (key, _), word, ko, embedding in zip(documents, bm25, korean, context, strict=True)
    }


def profile_query(profile, experiences):
    values = [profile.get("major", "")]
    for field in ("career_goals", "interests", "skills", "certifications", "competencies"):
        values.extend(profile.get(field, []))
    for exp in experiences:
        if exp["status"] == "user_confirmed":
            values.extend([exp["title"], *exp["tags"], *exp.get("competencies", [])])
    return " ".join(values)

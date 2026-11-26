"""Hybrid retrieval primitives: BM25 (lexical), LSA dense embeddings (semantic) and Reciprocal Rank Fusion.

BM25 is implemented from the Robertson/Sparck-Jones formula (k1=1.5, b=0.75) so every number is inspectable.
The dense encoder is a TF-IDF -> truncated SVD (LSA) model trained offline on the resume corpus. It is the
default because it runs on a laptop with no GPU and no download; an optional sentence-transformers adapter
(e.g. bge-m3) is used automatically when ATS_DENSE_MODEL is set and the package is installed.
"""
import math
import os
import re
from collections import Counter

import numpy as np

TOKEN_RE = re.compile(r"[a-z0-9][a-z0-9+#.]*[a-z0-9+#]|[a-z0-9]")
STOP = set("""a an the and or of to in on for with at by from as is are was were be been being this that these those
it its into over under within across our we you your they their i me my he she his her them us about after before
during per via etc than then there here who whom which what when where why how all any each few more most other
some such no nor not only own same so too very can will just should now also using use used experience years year
plus strong work working role team""".split())


def stem(t: str) -> str:
    if len(t) > 5 and t.endswith("ies"):
        return t[:-3] + "y"
    for suf in ("ing", "ed", "es", "s"):
        if len(t) > len(suf) + 3 and t.endswith(suf) and not t.endswith("ss"):
            return t[: -len(suf)]
    return t


def tokenize(text: str):
    return [stem(t) for t in TOKEN_RE.findall(text.lower()) if t not in STOP]


class BM25:
    model_id = "bm25-okapi"

    def __init__(self, k1=1.5, b=0.75):
        self.k1, self.b = k1, b

    def fit(self, docs_tokens):
        self.N = len(docs_tokens)
        self.tf = [Counter(d) for d in docs_tokens]
        self.dl = np.array([len(d) for d in docs_tokens], dtype=float)
        self.avgdl = float(self.dl.mean()) if self.N else 0.0
        df = Counter()
        for d in self.tf:
            df.update(d.keys())
        self.idf = {t: math.log(1 + (self.N - n + 0.5) / (n + 0.5)) for t, n in df.items()}
        # inverted index for speed
        self.postings = {}
        for i, d in enumerate(self.tf):
            for t, c in d.items():
                self.postings.setdefault(t, []).append((i, c))
        return self

    def scores(self, q_tokens):
        s = np.zeros(self.N)
        for t in set(q_tokens):
            idf = self.idf.get(t)
            if idf is None:
                continue
            qtf = q_tokens.count(t)
            for i, c in self.postings[t]:
                denom = c + self.k1 * (1 - self.b + self.b * self.dl[i] / self.avgdl)
                s[i] += idf * c * (self.k1 + 1) / denom * (1 + math.log(qtf))
        return s

    def explain(self, q_tokens, i):
        """Per-term contribution for one document (used in traces / explanations)."""
        out = {}
        for t in set(q_tokens):
            c = self.tf[i].get(t, 0)
            if c and t in self.idf:
                denom = c + self.k1 * (1 - self.b + self.b * self.dl[i] / self.avgdl)
                out[t] = round(self.idf[t] * c * (self.k1 + 1) / denom, 3)
        return dict(sorted(out.items(), key=lambda kv: -kv[1]))


class LSAEncoder:
    model_id = "lsa-tfidf-svd-local"
    version = "1.0"

    def __init__(self, dims=192, seed=13):
        self.dims, self.seed = dims, seed

    def fit(self, texts):
        from sklearn.decomposition import TruncatedSVD
        from sklearn.feature_extraction.text import TfidfVectorizer
        self.vec = TfidfVectorizer(tokenizer=tokenize, lowercase=False, token_pattern=None, ngram_range=(1, 2),
                                   min_df=2, sublinear_tf=True)
        X = self.vec.fit_transform(texts)
        k = max(2, min(self.dims, X.shape[1] - 1, X.shape[0] - 1))
        self.svd = TruncatedSVD(n_components=k, random_state=self.seed)
        self.svd.fit(X)
        self.dims = k
        return self

    def encode(self, texts):
        Z = self.svd.transform(self.vec.transform(texts))
        n = np.linalg.norm(Z, axis=1, keepdims=True)
        n[n == 0] = 1
        return Z / n


class STEncoder:
    """Optional transformer encoder (only when installed + configured)."""
    version = "external"

    def __init__(self, name):
        from sentence_transformers import SentenceTransformer
        self.model_id = name
        self.m = SentenceTransformer(name)
        self.dims = self.m.get_sentence_embedding_dimension()

    def fit(self, texts):
        return self

    def encode(self, texts):
        return np.asarray(self.m.encode(list(texts), normalize_embeddings=True))


def make_encoder():
    name = os.environ.get("ATS_DENSE_MODEL")
    if name:
        try:
            return STEncoder(name)
        except Exception:
            pass
    return LSAEncoder()


def rrf(rankings, k=60, weights=None):
    """Reciprocal Rank Fusion. rankings: list of ranked id lists. Returns {id: fused score} and per-list ranks."""
    weights = weights or [1.0] * len(rankings)
    fused, ranks = {}, {}
    for li, (lst, w) in enumerate(zip(rankings, weights)):
        for r, doc in enumerate(lst, start=1):
            fused[doc] = fused.get(doc, 0.0) + w / (k + r)
            ranks.setdefault(doc, [None] * len(rankings))[li] = r
    return fused, ranks

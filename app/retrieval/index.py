"""Versioned hybrid index over the blinded candidate texts.

Every rebuild produces a new immutable version (store/index/v{n}.pkl) recorded in index_versions with the
document hash and parameters, so a ranking run can always say which index it used. Filters (minimum
years, required canonical skills, file format) are applied on structured metadata before fusion.
"""
import hashlib
import pickle
import threading
import time

import numpy as np

from .. import db
from ..config import INDEX_DIR, RETRIEVE_K, RRF_K
from .core import BM25, make_encoder, rrf, tokenize

_lock = threading.RLock()
_cache = {"version": None, "obj": None}


class HybridIndex:
    def __init__(self, ids, texts, meta, params=None):
        t0 = time.perf_counter()
        self.ids = list(ids)
        self.meta = meta
        self.pos = {d: i for i, d in enumerate(self.ids)}
        self.tokens = [tokenize(t) for t in texts]
        self.bm25 = BM25().fit(self.tokens)
        self.encoder = make_encoder().fit(texts)
        self.emb = self.encoder.encode(texts) if texts else np.zeros((0, 1))
        self.params = params or {"bm25": {"k1": 1.5, "b": 0.75}, "dense": {"model": self.encoder.model_id,
                                 "dims": self.encoder.dims}, "rrf_k": RRF_K}
        self.build_ms = round((time.perf_counter() - t0) * 1000, 1)

    def _allowed(self, filters):
        if not filters:
            return np.ones(len(self.ids), dtype=bool)
        mask = np.ones(len(self.ids), dtype=bool)
        for i, d in enumerate(self.ids):
            m = self.meta[d]
            if filters.get("min_years") is not None and m.get("years", 0) < filters["min_years"]:
                mask[i] = False
            if filters.get("skills") and not set(filters["skills"]).issubset(m.get("skills", [])):
                mask[i] = False
            if filters.get("formats") and m.get("format") not in filters["formats"]:
                mask[i] = False
            if filters.get("exclude_ids") and d in filters["exclude_ids"]:
                mask[i] = False
        return mask

    def search_bm25(self, query, k=RETRIEVE_K, filters=None):
        s = self.bm25.scores(tokenize(query))
        s[~self._allowed(filters)] = -np.inf
        order = [i for i in np.argsort(-s, kind="stable") if np.isfinite(s[i]) and s[i] > 0][:k]
        return [(self.ids[i], float(s[i])) for i in order]

    def search_dense(self, query, k=RETRIEVE_K, filters=None):
        if not len(self.ids):
            return []
        qv = self.encoder.encode([query])[0]
        s = self.emb @ qv
        s[~self._allowed(filters)] = -np.inf
        order = [i for i in np.argsort(-s, kind="stable") if np.isfinite(s[i])][:k]
        return [(self.ids[i], float(s[i])) for i in order]

    def search_hybrid(self, query, k=RETRIEVE_K, filters=None, dense_query=None):
        b = self.search_bm25(query, k, filters)
        d = self.search_dense(dense_query or query, k, filters)
        fused, ranks = rrf([[x for x, _ in b], [x for x, _ in d]], k=RRF_K)
        bs, ds = dict(b), dict(d)
        out = sorted(fused.items(), key=lambda kv: -kv[1])[:k]
        return [{"id": doc, "rrf": round(sc, 6), "bm25_rank": ranks[doc][0], "dense_rank": ranks[doc][1],
                 "bm25": round(bs.get(doc, 0.0), 4), "dense": round(ds.get(doc, 0.0), 4)} for doc, sc in out]

    def dense_sim(self, query, doc_id):
        qv = self.encoder.encode([query])[0]
        return float(self.emb[self.pos[doc_id]] @ qv)


def _doc_hash(ids):
    return hashlib.sha256(",".join(sorted(ids)).encode()).hexdigest()[:16]


def build_from_db(actor="system"):
    from ..audit import log
    rows = db.q("SELECT id, redacted_text, parsed_json, format FROM candidates WHERE deleted_at IS NULL ORDER BY id")
    ids = [r["id"] for r in rows]
    texts = [r["redacted_text"] or "" for r in rows]
    meta = {}
    for r in rows:
        p = db.loads(r["parsed_json"], {})
        f = p.get("fields", {})
        meta[r["id"]] = {"years": f.get("years_experience", {}).get("value", 0),
                         "skills": [s["skill"] for s in f.get("skills", [])], "format": r["format"]}
    with _lock:
        idx = HybridIndex(ids, texts, meta)
        last = db.q("SELECT MAX(version) v FROM index_versions", one=True)
        version = (last["v"] or 0) + 1
        idx.version = version
        with open(INDEX_DIR / f"v{version}.pkl", "wb") as fh:
            pickle.dump(idx, fh)
        db.x("UPDATE index_versions SET active=0")
        db.x("INSERT INTO index_versions(version,created_at,n_docs,doc_hash,params_json,active) VALUES(?,?,?,?,?,1)",
             (version, db.now(), len(ids), _doc_hash(ids), db.dumps(idx.params)))
        # keep only the last 3 versions on disk (older ones are reproducible from the doc hash + params)
        for old in sorted(INDEX_DIR.glob("v*.pkl"), key=lambda p: int(p.stem[1:]))[:-3]:
            old.unlink(missing_ok=True)
        _cache.update(version=version, obj=idx)
    log(actor, "index.rebuild", f"index:v{version}", {"n_docs": len(ids), "build_ms": idx.build_ms})
    return idx


def get_index():
    with _lock:
        row = db.q("SELECT version FROM index_versions WHERE active=1", one=True)
        if row is None:
            return build_from_db()
        if _cache["version"] != row["version"]:
            path = INDEX_DIR / f"v{row['version']}.pkl"
            if not path.exists():
                return build_from_db()
            with open(path, "rb") as fh:
                _cache.update(version=row["version"], obj=pickle.load(fh))
        return _cache["obj"]


def info():
    return db.q("SELECT version, created_at, n_docs, doc_hash, params_json, active FROM index_versions ORDER BY version DESC LIMIT 10")

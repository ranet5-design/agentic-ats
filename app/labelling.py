"""Human relevance labelling for the real-job-description query set.

Two team members (annotator A and B) label the same pooled (job, resume) pairs independently, inside the app,
blind to the system's scores and ranks and in a different random order each. The pool is the top-10 of each of the
four retrieval variants (BM25, dense, hybrid, hybrid+rerank) for each real job posting. run_eval.py exports the
labels to eval/labels/human_A.tsv / human_B.tsv and computes agreement (Cohen's kappa) and IR metrics from them.
"""
import json
import random
from pathlib import Path

from . import db
from .config import ROOT

ANNOTATORS = {"rania@ats.local": "A", "sadia@ats.local": "B"}
POOL_DEPTH = 10
GRADES = {3: "Strong match - would interview", 2: "Good match - meets most requirements",
          1: "Partial match - some relevant experience", 0: "Not relevant"}

db.conn().executescript("""
CREATE TABLE IF NOT EXISTS label_tasks(qid TEXT, job_id TEXT, candidate_id TEXT, order_a INTEGER, order_b INTEGER,
  PRIMARY KEY(qid, candidate_id));
CREATE TABLE IF NOT EXISTS relevance_labels(annotator TEXT, qid TEXT, candidate_id TEXT, grade INTEGER, ts REAL,
  PRIMARY KEY(annotator, qid, candidate_id));
""")


def real_jobs():
    return db.q("SELECT id, title, text, spec_json FROM jobs WHERE id LIKE 'R__' ORDER BY id")


def variant_rankings(idx, job_text, job_spec, k=100, rerank_k=50):
    """The four evaluation variants for one query (shared by labelling pool and run_eval)."""
    from .ranking.scorer import score_candidate
    from .security import injection_line_spans
    b = [d for d, _ in idx.search_bm25(job_text, k)]
    d = [x for x, _ in idx.search_dense(job_text, k)]
    h = [x["id"] for x in idx.search_hybrid(job_text, k)]
    scored = []
    for cid in h[:rerank_k]:
        row = db.q("SELECT parsed_json FROM candidates WHERE id=?", (cid,), one=True)
        p = db.loads(row["parsed_json"])
        s = score_candidate(job_spec, p, idx.dense_sim(job_text, cid), injection_line_spans(p["text"]))
        scored.append((cid, s["score"], s))
    scored.sort(key=lambda x: -x[1])
    r = [c for c, _, _ in scored] + h[rerank_k:]
    return {"bm25": b, "dense": d, "hybrid": h, "hybrid+rerank": r}, {c: s for c, _, s in scored}


def build_tasks(seed=11):
    """(Re)create the labelling pool. Existing labels are kept."""
    from .retrieval.index import get_index
    idx = get_index()
    rng = random.Random(seed)
    pairs = []
    for j in real_jobs():
        spec = db.loads(j["spec_json"])
        runs, _ = variant_rankings(idx, j["text"], spec)
        pool = list(dict.fromkeys(c for v in runs.values() for c in v[:POOL_DEPTH]))
        pairs += [(f"{j['id']}-real", j["id"], c) for c in pool]
    oa, ob = list(range(len(pairs))), list(range(len(pairs)))
    rng.shuffle(oa); rng.shuffle(ob)
    db.x("DELETE FROM label_tasks")
    for (qid, jid, cid), a, b in zip(pairs, oa, ob):
        db.x("INSERT INTO label_tasks VALUES(?,?,?,?,?)", (qid, jid, cid, a, b))
    return len(pairs)


def progress():
    total = db.q("SELECT COUNT(*) n FROM label_tasks", one=True)["n"]
    out = {"total": total}
    for email, who in ANNOTATORS.items():
        out[who] = db.q("SELECT COUNT(*) n FROM relevance_labels l JOIN label_tasks t ON t.qid=l.qid AND "
                        "t.candidate_id=l.candidate_id WHERE annotator=?", (who,), one=True)["n"]
    out["complete"] = bool(total) and all(out[w] >= total for w in ANNOTATORS.values())
    return out


def next_task(who):
    order = "order_a" if who == "A" else "order_b"
    t = db.q(f"SELECT t.* FROM label_tasks t LEFT JOIN relevance_labels l ON l.qid=t.qid AND l.candidate_id=t.candidate_id "
             f"AND l.annotator=? WHERE l.grade IS NULL ORDER BY t.{order} LIMIT 1", (who,), one=True)
    if not t:
        return None
    job = db.q("SELECT id, title, text, spec_json FROM jobs WHERE id=?", (t["job_id"],), one=True)
    cand = db.q("SELECT redacted_text FROM candidates WHERE id=? AND deleted_at IS NULL", (t["candidate_id"],), one=True)
    if not cand:  # erased candidate: skip permanently
        db.x("DELETE FROM label_tasks WHERE qid=? AND candidate_id=?", (t["qid"], t["candidate_id"]))
        return next_task(who)
    spec = db.loads(job["spec_json"])
    return {"qid": t["qid"], "candidate_id": t["candidate_id"], "job": {"id": job["id"], "title": job["title"],
            "text": job["text"], "must": spec["must_names"], "nice": spec["nice_names"], "min_years": spec["min_years"]},
            "resume": cand["redacted_text"], "grades": GRADES}


def save(who, qid, cid, grade):
    if grade not in GRADES:
        raise ValueError("grade must be 0-3")
    if not db.q("SELECT 1 FROM label_tasks WHERE qid=? AND candidate_id=?", (qid, cid), one=True):
        raise KeyError("not a labelling task")
    db.x("INSERT OR REPLACE INTO relevance_labels VALUES(?,?,?,?,?)", (who, qid, cid, grade, db.now()))


def undo_last(who):
    r = db.q("SELECT qid, candidate_id FROM relevance_labels WHERE annotator=? ORDER BY ts DESC LIMIT 1", (who,), one=True)
    if r:
        db.x("DELETE FROM relevance_labels WHERE annotator=? AND qid=? AND candidate_id=?", (who, r["qid"], r["candidate_id"]))
    return r


def export_tsv(out_dir=None):
    out_dir = Path(out_dir or ROOT / "eval" / "labels")
    out_dir.mkdir(parents=True, exist_ok=True)
    for who in ANNOTATORS.values():
        rows = db.q("SELECT qid, candidate_id, grade FROM relevance_labels WHERE annotator=? ORDER BY qid, candidate_id", (who,))
        with open(out_dir / f"human_real_{who}.tsv", "w", encoding="utf-8") as fh:
            fh.write("qid\tcandidate_id\tgrade\n")
            for r in rows:
                fh.write(f"{r['qid']}\t{r['candidate_id']}\t{r['grade']}\n")
    return progress()

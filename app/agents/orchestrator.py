"""Multi-agent ranking workflow driven by an explicit finite-state machine.

Agents (each a small class with one responsibility and an allow-list of tools):
  Planner     - decomposes the request into a budgeted plan (k values, filters, judge on/off)
  Extractor   - structures the job description into must / nice / years (with spans)
  Retriever   - hybrid BM25 + dense retrieval fused with RRF; widens the query on a retry iteration
  Ranker      - reranks the top-50 with the evidence cross-scorer, calibrates scores
  Critic      - verifies evidence spans, checks must-haves, detects keyword stuffing, may request another
                retrieval iteration (bounded by MAX_ITERATIONS)
  Compliance  - flags sensitive attributes and prompt injection, verifies blind scoring invariance
  Explainer   - per-criterion evidence, gaps, model ids, adjacent-rank comparisons, optional rubric judge

The state machine (TRANSITIONS) - not the agents - decides what happens next. Every state transition is
checkpointed to the database so a crashed run resumes from the last completed state, and every step and
tool call is written to the trace with its latency, model ids and outcome. Caps: MAX_STEPS, MAX_ITERATIONS,
RUN_TIME_BUDGET_S and per-tool retries with exponential backoff.
"""
import re
import time
import traceback
import uuid

from .. import db
from ..audit import log
from ..config import MAX_ITERATIONS, MAX_STEPS, RERANK_K, RETRIEVE_K, RUN_TIME_BUDGET_S, SHORTLIST_K, TOOL_RETRIES
from ..models_registry import record, timed
from ..parsing import skills as sk
from ..ranking import judge as judge_mod
from ..ranking.scorer import CALIBRATOR_ID, MODEL_ID as SCORER_ID, calibrate, load_calibration, score_candidate
from ..retrieval.index import get_index
from ..security import detect_injection, detect_sensitive, injection_line_spans

# --------------------------------------------------------------------------- state machine
PLAN, EXTRACT, RETRIEVE, RERANK, CRITIQUE, COMPLIANCE, EXPLAIN, DONE, FAILED = (
    "PLAN", "EXTRACT", "RETRIEVE", "RERANK", "CRITIQUE", "COMPLIANCE", "EXPLAIN", "AWAIT_HUMAN_REVIEW", "FAILED")
TRANSITIONS = {
    PLAN: {"ok": EXTRACT},
    EXTRACT: {"ok": RETRIEVE},
    RETRIEVE: {"ok": RERANK},
    RERANK: {"ok": CRITIQUE},
    CRITIQUE: {"ok": COMPLIANCE, "retry_retrieval": RETRIEVE},
    COMPLIANCE: {"ok": EXPLAIN},
    EXPLAIN: {"ok": DONE},
}
TERMINAL = {DONE, FAILED}


class CapExceeded(Exception):
    pass


# --------------------------------------------------------------------------- tool registry
class ToolRegistry:
    def __init__(self):
        self.tools = {}

    def register(self, name, fn, description, agents, model_ids=()):
        self.tools[name] = {"fn": fn, "description": description, "agents": set(agents), "model_ids": list(model_ids)}

    def describe(self):
        return [{"name": n, "description": t["description"], "agents": sorted(t["agents"]), "model_ids": t["model_ids"]}
                for n, t in self.tools.items()]

    def call(self, run, agent, name, **kw):
        t = self.tools.get(name)
        if t is None or agent not in t["agents"]:
            raise PermissionError(f"agent {agent} may not call tool {name}")
        attempt, err = 0, None
        while attempt <= TOOL_RETRIES:
            t0 = time.perf_counter()
            try:
                out = t["fn"](**kw)
                ms = round((time.perf_counter() - t0) * 1000, 2)
                used = t["model_ids"]  # record the models that actually ran, not just the ones the tool may use
                if name == "rubric_judge" and isinstance(out, dict):
                    used = [out["model"]]
                elif name == "load_candidate" and isinstance(out, dict) and isinstance(out.get("parsed"), dict):
                    used = out["parsed"]["meta"]["models"]
                run.tool_trace.append({"tool": name, "agent": agent, "ms": ms, "ok": True, "attempt": attempt + 1,
                                       "model_ids": used})
                return out
            except Exception as e:  # retry transient failures with backoff
                err = e
                run.tool_trace.append({"tool": name, "agent": agent, "ok": False, "attempt": attempt + 1,
                                       "error": f"{type(e).__name__}: {e}"[:300], "model_ids": t["model_ids"]})
                attempt += 1
                time.sleep(min(0.05 * 2 ** attempt, 1.0))
        raise err


def _t_hybrid(query, k, filters, dense_query=None):
    idx = get_index()
    t0 = time.perf_counter()
    res = idx.search_hybrid(query, k=k, filters=filters, dense_query=dense_query)
    ms = (time.perf_counter() - t0) * 1000
    record("bm25-okapi", ms / 2); record("lsa-tfidf-svd-local", ms / 2); record("rrf-fusion", 0.01)
    return res, idx.version


def _t_bm25_explain(query, doc_id):
    idx = get_index()
    from ..retrieval.core import tokenize
    return idx.bm25.explain(tokenize(query), idx.pos[doc_id])


def _t_dense_sim(query, doc_id):
    return get_index().dense_sim(query, doc_id)


def _t_load(cid):
    r = db.q("SELECT parsed_json, redacted_text, flags_json FROM candidates WHERE id=? AND deleted_at IS NULL", (cid,), one=True)
    if not r:
        return None
    return {"parsed": db.loads(r["parsed_json"]), "blinded": r["redacted_text"], "flags": db.loads(r["flags_json"], {})}


def _t_score(job_spec, parsed, dense_cos, exclude=()):
    with timed(SCORER_ID):
        return score_candidate(job_spec, parsed, dense_cos, exclude)


def _t_judge(job_spec, blinded, score):
    out = judge_mod.judge(job_spec, blinded, score)
    if out["model"] == judge_mod.LOCAL_ID:
        record(judge_mod.LOCAL_ID, 0.05)
    return out


TOOLS = ToolRegistry()
TOOLS.register("extract_job_spec", lambda title, text: __import__("app.services", fromlist=["x"]).extract_job_spec(title, text),
               "Structure a job description into must-have / nice-to-have skills and minimum years", ["extractor"],
               ["skill-ner-ontology-v1"])
TOOLS.register("hybrid_search", _t_hybrid, "BM25 + dense retrieval fused with reciprocal rank fusion", ["retriever"],
               ["bm25-okapi", "lsa-tfidf-svd-local", "rrf-fusion"])
TOOLS.register("bm25_explain", _t_bm25_explain, "Per-term BM25 contributions for one document", ["retriever", "explainer"],
               ["bm25-okapi"])
TOOLS.register("dense_similarity", _t_dense_sim, "Cosine similarity of job and resume embeddings", ["ranker"],
               ["lsa-tfidf-svd-local"])
TOOLS.register("load_candidate", _t_load, "Load a parsed candidate document (blinded text + provenance)",
               ["ranker", "critic", "compliance", "explainer"], ["layout-parser-pymupdf", "rapidocr-onnx-ppocrv4"])
TOOLS.register("cross_score", _t_score, "Evidence cross-scorer: decomposed subscores with spans", ["ranker"],
               ["evidence-cross-scorer-v1", "skill-ner-ontology-v1"])
TOOLS.register("rubric_judge", _t_judge, "Second-opinion rubric judge (LLM with local fallback)", ["explainer"],
               ["claude-haiku-5-5", "rubric-judge-local-v1"])
TOOLS.register("detect_sensitive", detect_sensitive, "Detect protected attributes in text", ["compliance"],
               ["compliance-rules-v1"])
TOOLS.register("detect_injection", detect_injection, "Detect prompt-injection patterns", ["compliance"],
               ["compliance-rules-v1"])


# --------------------------------------------------------------------------- run container
class Run:
    def __init__(self, run_id, job, config):
        self.id, self.job, self.config = run_id, job, config
        self.ctx = {"iteration": 0, "steps": 0}
        self.state = PLAN
        self.trace, self.tool_trace = [], []
        self.started = time.time()

    def checkpoint(self, status="running"):
        db.x("UPDATE runs SET state=?, status=?, checkpoint_json=?, trace_json=? WHERE id=?",
             (self.state, status, db.dumps({"state": self.state, "ctx": self.ctx}), db.dumps(self.trace), self.id))


# --------------------------------------------------------------------------- agents
class Planner:
    name = "planner"

    def act(self, run):
        cfg = run.config
        plan = {"goal": f"Shortlist candidates for '{run.job['title']}'",
                "steps": ["extract job requirements", "hybrid retrieve top-%d" % cfg.get("retrieve_k", RETRIEVE_K),
                          "rerank top-%d with evidence cross-scorer" % cfg.get("rerank_k", RERANK_K),
                          "critic: verify evidence and must-haves", "compliance: sensitive attributes and injection",
                          "explain top-%d and await human review" % cfg.get("shortlist_k", SHORTLIST_K)],
                "retrieve_k": cfg.get("retrieve_k", RETRIEVE_K), "rerank_k": cfg.get("rerank_k", RERANK_K),
                "shortlist_k": cfg.get("shortlist_k", SHORTLIST_K), "filters": cfg.get("filters") or {},
                "use_judge": cfg.get("use_judge", True), "judge_top": cfg.get("judge_top", 5),
                "caps": {"max_iterations": MAX_ITERATIONS, "max_steps": MAX_STEPS, "time_budget_s": RUN_TIME_BUDGET_S}}
        run.ctx["plan"] = plan
        return "ok", f"plan with {len(plan['steps'])} steps"


class Extractor:
    name = "extractor"

    def act(self, run):
        spec = TOOLS.call(run, self.name, "extract_job_spec", title=run.job["title"], text=run.job["text"])
        run.ctx["spec"] = spec
        return "ok", f"must={spec['must_names']} nice={spec['nice_names']} min_years={spec['min_years']}"


class Retriever:
    name = "retriever"

    def act(self, run):
        plan, spec = run.ctx["plan"], run.ctx["spec"]
        query = run.job["text"]
        dense_query = None
        it = run.ctx["iteration"]
        filters = dict(plan["filters"])
        if it > 0:  # widen: add ontology aliases of must-haves, double k, drop hard filters
            expansion = " ".join(sk.expand_query_terms(spec["must"] + spec["nice"]))
            query = query + "\n" + expansion
            dense_query = run.job["text"]
            filters.pop("min_years", None)
            run.ctx["expanded_terms"] = expansion
        k = plan["retrieve_k"] * (2 if it > 0 else 1)
        res, version = TOOLS.call(run, self.name, "hybrid_search", query=query, k=k, filters=filters, dense_query=dense_query)
        run.ctx["index_version"] = version
        run.ctx["query_used"] = query[-600:]
        prev = {c["id"]: c for c in run.ctx.get("candidates", [])}
        for c in res:
            prev.setdefault(c["id"], c)
        run.ctx["candidates"] = sorted(prev.values(), key=lambda c: -c["rrf"])
        return "ok", f"iteration {it}: {len(res)} retrieved, pool {len(run.ctx['candidates'])} (index v{version})"


class Ranker:
    name = "ranker"

    def act(self, run):
        plan, spec = run.ctx["plan"], run.ctx["spec"]
        pool = run.ctx["candidates"][: plan["rerank_k"] * (1 + run.ctx["iteration"])]
        cal = load_calibration()
        scored = []
        for c in pool:
            doc = TOOLS.call(run, self.name, "load_candidate", cid=c["id"])
            if not doc:
                continue
            cos = TOOLS.call(run, self.name, "dense_similarity", query=run.job["text"], doc_id=c["id"])
            s = TOOLS.call(run, self.name, "cross_score", job_spec=spec, parsed=doc["parsed"], dense_cos=cos,
                           exclude=injection_line_spans(doc["parsed"]["text"]))
            s["probability"] = calibrate(s["score"], cal)
            s["candidate_id"] = c["id"]
            s["retrieval"] = {k: c[k] for k in ("rrf", "bm25_rank", "dense_rank", "bm25", "dense")}
            scored.append(s)
        record(CALIBRATOR_ID, 0.01)
        scored.sort(key=lambda s: (-s["score"], -s["retrieval"]["rrf"]))
        run.ctx["ranked"] = scored
        run.ctx["calibration"] = cal
        return "ok", f"reranked {len(scored)} candidates"


class Critic:
    name = "critic"

    def act(self, run):
        plan, spec = run.ctx["plan"], run.ctx["spec"]
        issues, full_must = [], 0
        for s in run.ctx["ranked"]:
            doc = TOOLS.call(run, self.name, "load_candidate", cid=s["candidate_id"])
            text = doc["parsed"]["text"]
            flags = []
            # 1. evidence integrity: every span must still say what we claim
            bad = 0
            for c in s["criteria"]:
                for e in c["evidence"]:
                    if "skill" in e and text[e["span"][0]:e["span"][1]].lower() != e["surface"].lower():
                        bad += 1
            if bad:
                flags.append({"type": "evidence_mismatch", "detail": f"{bad} evidence spans failed verification"})
            # 2. must-haves
            if s["must_haves_met"] < s["must_haves_total"]:
                flags.append({"type": "missing_must_have", "detail": "; ".join(g["criterion"] for g in s["gaps"]
                                                                           if g["criterion"].startswith("Must"))})
            else:
                full_must += 1
            # 3. keyword stuffing: many skills that appear only outside experience/skills sections
            weak = [x for x in doc["parsed"]["fields"]["skills"]
                    if not x["in_experience"] and all(m["section"] not in ("skills", "header", "contact")
                                                      for m in x["mentions"])]
            if len(weak) >= 5:
                flags.append({"type": "keyword_stuffing", "detail": f"{len(weak)} skills listed with no supporting experience"})
            # 4. parse quality
            if doc["parsed"]["meta"]["mean_confidence"] < 0.85:
                flags.append({"type": "low_parse_confidence", "detail": f"mean OCR/parse confidence "
                                                                        f"{doc['parsed']['meta']['mean_confidence']}"})
            s["critic_flags"] = flags
            issues.extend(flags)
        run.ctx["critic"] = {"candidates_meeting_all_must_haves": full_must, "flags": len(issues)}
        need = max(3, plan["shortlist_k"] // 4)
        if full_must < need and run.ctx["iteration"] + 1 < MAX_ITERATIONS:
            run.ctx["iteration"] += 1
            return "retry_retrieval", f"only {full_must} candidates meet all must-haves (< {need}); widening retrieval"
        return "ok", f"{full_must} candidates meet all must-haves; {len(issues)} flags"


class Compliance:
    name = "compliance"

    def act(self, run):
        k = run.ctx["plan"]["shortlist_k"]
        report = {"sensitive_attributes_found": 0, "injection_attempts": 0, "blind_invariance": "pass", "details": []}
        for s in run.ctx["ranked"][: k * 2]:
            doc = TOOLS.call(run, self.name, "load_candidate", cid=s["candidate_id"])
            text = doc["parsed"]["text"]
            sens = TOOLS.call(run, self.name, "detect_sensitive", text=text)
            inj = TOOLS.call(run, self.name, "detect_injection", text=text)
            for h in doc["parsed"].get("hidden_text", []):
                inj += [dict(x, hidden=True) for x in TOOLS.call(run, self.name, "detect_injection", text=h["text"])]
            cflags = []
            if sens:
                attrs = sorted({x["attribute"] for x in sens})
                cflags.append({"type": "sensitive_attribute", "detail": f"{', '.join(attrs)} present in resume; masked "
                                                                        f"from retrieval and never scored"})
                report["sensitive_attributes_found"] += 1
                # invariance check: masked spans must be blank in the scoring text
                for x in sens:
                    if doc["blinded"][x["span"][0]:x["span"][1]].strip():
                        report["blind_invariance"] = "fail"
            if inj:
                cflags.append({"type": "prompt_injection", "detail": f"{len(inj)} injection pattern(s)"
                                                                     f"{' in hidden text' if any(i.get('hidden') for i in inj) else ''}"
                                                                     f"; neutralised, candidate needs manual review"})
                report["injection_attempts"] += 1
            name = doc["parsed"]["fields"].get("name", {}).get("value", "")
            for part in name.split():
                if len(part) > 1 and re.search(r"\b" + re.escape(part) + r"\b", doc["blinded"]):
                    report["blind_invariance"] = "fail"
                    report.setdefault("leaks", []).append(s["candidate_id"])
            s["compliance_flags"] = cflags
            if cflags:
                report["details"].append({"candidate_id": s["candidate_id"], "flags": [f["type"] for f in cflags]})
        run.ctx["compliance"] = report
        return "ok", (f"{report['sensitive_attributes_found']} with sensitive attributes, "
                      f"{report['injection_attempts']} injection attempts, invariance {report['blind_invariance']}")


class Explainer:
    name = "explainer"

    def act(self, run):
        plan, spec = run.ctx["plan"], run.ctx["spec"]
        k = plan["shortlist_k"]
        top = run.ctx["ranked"][:k]
        shortlist = []
        for rank, s in enumerate(top, start=1):
            doc = TOOLS.call(run, self.name, "load_candidate", cid=s["candidate_id"])
            f = doc["parsed"]["fields"]
            models = sorted(set(doc["parsed"]["meta"]["models"]) | {"skill-ner-ontology-v1", "bm25-okapi",
                            "lsa-tfidf-svd-local", "rrf-fusion", SCORER_ID, CALIBRATOR_ID, "compliance-rules-v1"})
            item = {"rank": rank, "candidate_id": s["candidate_id"],
                    "name": f.get("name", {}).get("value"), "headline": doc["parsed"]["text"].split("\n")[1][:80]
                    if doc["parsed"]["text"].count("\n") > 1 else "",
                    "years_experience": f.get("years_experience", {}).get("value"),
                    "format": doc["parsed"]["meta"]["format"], "score": s["score"], "probability": s["probability"],
                    "subscores": s["subscores"], "weights": s["weights"], "contributions": s["contributions"],
                    "retrieval": s["retrieval"], "criteria": s["criteria"], "gaps": s["gaps"],
                    "must_haves_met": s["must_haves_met"], "must_haves_total": s["must_haves_total"],
                    "title_terms": s["title_terms"],
                    "flags": s.get("critic_flags", []) + s.get("compliance_flags", []),
                    "bm25_terms": dict(list(TOOLS.call(run, self.name, "bm25_explain", query=run.job["text"],
                                                       doc_id=s["candidate_id"]).items())[:8]),
                    "recommendation": self._recommend(s), "model_ids": models}
            if plan["use_judge"] and rank <= plan["judge_top"]:
                j = TOOLS.call(run, self.name, "rubric_judge", job_spec=spec, blinded=doc["blinded"], score=s)
                item["judge"] = j
                item["model_ids"] = sorted(set(item["model_ids"]) | {j["model"]})
            item["summary"] = self._summary(item)
            shortlist.append(item)
        for a, b in zip(shortlist, shortlist[1:]):
            a["vs_next"] = self._compare(a, b)
        run.ctx["shortlist"] = shortlist
        return "ok", f"explained {len(shortlist)} candidates"

    @staticmethod
    def _recommend(s):
        flags = {f["type"] for f in s.get("critic_flags", []) + s.get("compliance_flags", [])}
        if "prompt_injection" in flags or "evidence_mismatch" in flags or "low_parse_confidence" in flags:
            return "manual_review"
        if s["must_haves_met"] == s["must_haves_total"] and s["score"] >= 0.6:
            return "advance_to_interview"
        if s["must_haves_met"] >= s["must_haves_total"] - 1:
            return "consider"
        return "not_a_strong_match"  # a recommendation only - no adverse action is taken automatically

    @staticmethod
    def _summary(it):
        met = [c for c in it["criteria"] if c["kind"] == "must" and c["met"]]
        parts = [f"Meets {it['must_haves_met']}/{it['must_haves_total']} must-haves"]
        if met:
            e = met[0]["evidence"][0]
            parts.append(f"e.g. {met[0]['criterion'].split(': ')[1]} - \"{e['snippet'][:90]}\" (p.{e['page']}, {e['section']})")
        parts.append(f"{it['years_experience']} years in dated roles")
        if it["gaps"]:
            parts.append("gaps: " + "; ".join(g["criterion"] for g in it["gaps"][:3]))
        return ". ".join(parts) + "."

    @staticmethod
    def _compare(a, b):
        diffs = {k: round(a["contributions"][k] - b["contributions"][k], 4) for k in a["contributions"]}
        lead = sorted(diffs.items(), key=lambda kv: -kv[1])
        reason = ", ".join(f"{k} +{v:.3f}" for k, v in lead if v > 0)[:200] or "tie broken by fused retrieval rank"
        return {"next_candidate_id": b["candidate_id"], "score_gap": round(a["score"] - b["score"], 4),
                "contribution_diff": diffs, "why": f"Rank {a['rank']} beats rank {b['rank']} on {reason}"}


AGENTS = {PLAN: Planner(), EXTRACT: Extractor(), RETRIEVE: Retriever(), RERANK: Ranker(), CRITIQUE: Critic(),
          COMPLIANCE: Compliance(), EXPLAIN: Explainer()}


# --------------------------------------------------------------------------- driver
def create_run(job_id, actor, config=None):
    job = db.q("SELECT * FROM jobs WHERE id=?", (job_id,), one=True)
    if not job:
        raise KeyError(job_id)
    rid = "R" + uuid.uuid4().hex[:10].upper()
    db.x("INSERT INTO runs(id,job_id,status,state,created_by,created_at,config_json) VALUES(?,?,?,?,?,?,?)",
         (rid, job_id, "queued", PLAN, actor, db.now(), db.dumps(config or {})))
    log(actor, "run.create", rid, {"job_id": job_id, "config": config or {}})
    return rid


def execute(run_id, fail_at=None):
    """Run (or resume) a ranking run to a terminal state. `fail_at` injects a crash for the checkpoint test."""
    row = db.q("SELECT * FROM runs WHERE id=?", (run_id,), one=True)
    job = db.q("SELECT * FROM jobs WHERE id=?", (row["job_id"],), one=True)
    run = Run(run_id, job, db.loads(row["config_json"], {}))
    cp = db.loads(row["checkpoint_json"])
    if cp:  # resume
        run.state, run.ctx = cp["state"], cp["ctx"]
        run.trace = db.loads(row["trace_json"], [])
        run.trace.append({"event": "resumed_from_checkpoint", "state": run.state, "ts": time.time()})
    run.checkpoint()
    try:
        while run.state not in TERMINAL:
            if run.ctx["steps"] >= MAX_STEPS:
                raise CapExceeded(f"step cap {MAX_STEPS} reached")
            if time.time() - run.started > RUN_TIME_BUDGET_S:
                raise CapExceeded(f"time budget {RUN_TIME_BUDGET_S}s exceeded")
            if fail_at and run.state == fail_at:
                raise RuntimeError(f"injected failure at {fail_at}")
            agent = AGENTS[run.state]
            run.tool_trace = []
            t0 = time.perf_counter()
            outcome, summary = agent.act(run)
            nxt = TRANSITIONS[run.state][outcome]
            run.trace.append({"step": run.ctx["steps"] + 1, "state": run.state, "agent": agent.name,
                              "outcome": outcome, "next": nxt, "summary": summary,
                              "ms": round((time.perf_counter() - t0) * 1000, 1),
                              "iteration": run.ctx["iteration"], "tool_calls": run.tool_trace,
                              "models": sorted({m for t in run.tool_trace for m in t["model_ids"]})})
            run.ctx["steps"] += 1
            run.state = nxt
            run.checkpoint()  # checkpoint after every completed state
        result = {"job_id": job["id"], "job_title": job["title"], "spec": run.ctx["spec"],
                  "index_version": run.ctx.get("index_version"), "iterations": run.ctx["iteration"] + 1,
                  "shortlist": run.ctx["shortlist"], "critic": run.ctx.get("critic"),
                  "compliance": run.ctx.get("compliance"), "calibration": run.ctx.get("calibration"),
                  "pool_size": len(run.ctx.get("candidates", [])), "reranked": len(run.ctx.get("ranked", [])),
                  "models_used": sorted({m for st in run.trace if "models" in st for m in st["models"]}),
                  "cost_usd": round(sum(i.get("judge", {}).get("cost_usd", 0) for i in run.ctx["shortlist"]), 6),
                  "elapsed_ms": round(sum(st.get("ms", 0) for st in run.trace if "ms" in st), 1)}
        db.x("UPDATE runs SET status='completed', state=?, result_json=?, trace_json=?, finished_at=?, index_version=?, "
             "checkpoint_json=? WHERE id=?", (DONE, db.dumps(result), db.dumps(run.trace), db.now(),
                                               run.ctx.get("index_version"), db.dumps({"state": DONE, "ctx": {}}), run_id))
        # put shortlisted candidates into the pipeline as 'shortlisted' - never rejected automatically
        for it in result["shortlist"]:
            db.x("INSERT OR IGNORE INTO pipeline(job_id,candidate_id,stage,updated_at) VALUES(?,?,?,?)",
                 (job["id"], it["candidate_id"], "shortlisted", db.now()))
        log("agent:orchestrator", "run.complete", run_id, {"job_id": job["id"], "shortlist": len(result["shortlist"]),
                                                          "iterations": result["iterations"]})
        return result
    except Exception as e:
        run.trace.append({"event": "error", "state": run.state, "error": f"{type(e).__name__}: {e}",
                          "traceback": traceback.format_exc()[-1500:]})
        status = "failed"
        db.x("UPDATE runs SET status=?, error=?, trace_json=? WHERE id=?", (status, f"{type(e).__name__}: {e}",
                                                                           db.dumps(run.trace), run_id))
        log("agent:orchestrator", "run.failed", run_id, {"state": run.state, "error": type(e).__name__})
        raise

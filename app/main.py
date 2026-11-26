"""Agentic ATS HTTP API (FastAPI -> OpenAPI 3.1 at /openapi.json, docs at /docs).

Async contract: long work (ranking runs, bulk uploads) returns 202 Accepted with a status URL; clients poll
GET /api/v1/runs/{id} (or follow the Location header). Every response carries X-Request-ID; errors share one
shape: {"error": {"code", "message", "request_id"}}.
"""
import json
import tempfile
import threading
import time
import uuid
from pathlib import Path
from typing import Literal, Optional

from fastapi import Depends, FastAPI, File, Header, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import __version__, audit, auth, db, services
from .agents import orchestrator
from .config import RATE_LIMIT_PER_MIN, ROOT
from .models_registry import get_card, list_models
from .retrieval import index as index_mod
from .security import RateLimiter

app = FastAPI(
    title="Agentic ATS API", version=__version__,
    description="Advanced Agentic Applicant Tracking System: hybrid retrieval, evidence-based reranking, "
                "multi-agent orchestration and human approval for consequential decisions.",
    openapi_tags=[{"name": n} for n in ["auth", "models", "jobs", "candidates", "runs", "decisions", "audit",
                                        "admin", "evaluation", "system"]],
)
limiter = RateLimiter(RATE_LIMIT_PER_MIN)
CONSEQUENTIAL = {"reject", "offer", "advance", "withdraw_offer"}
NON_CONSEQUENTIAL = {"shortlist", "hold", "note"}
_idem = {}


# --------------------------------------------------------------------------- middleware / errors
@app.middleware("http")
async def frame(request: Request, call_next):
    rid = request.headers.get("X-Request-ID") or uuid.uuid4().hex[:12]
    request.state.rid = rid
    if request.url.path.startswith("/api/"):
        key = request.headers.get("Authorization", "")[-24:] or (request.client.host if request.client else "anon")
        ok, retry = limiter.allow(key)
        if not ok:
            return JSONResponse({"error": {"code": "rate_limited", "message": "too many requests", "request_id": rid}},
                                status_code=429, headers={"Retry-After": str(int(retry) + 1), "X-Request-ID": rid})
    t0 = time.perf_counter()
    resp = await call_next(request)
    resp.headers["X-Request-ID"] = rid
    resp.headers["X-Response-Time-ms"] = f"{(time.perf_counter() - t0) * 1000:.1f}"
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["X-Frame-Options"] = "DENY"
    resp.headers["Referrer-Policy"] = "no-referrer"
    resp.headers["Content-Security-Policy"] = ("default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; "
                                               "script-src 'self'; frame-ancestors 'none'")
    return resp


@app.exception_handler(HTTPException)
async def http_err(request: Request, exc: HTTPException):
    code = {400: "bad_request", 401: "unauthenticated", 403: "forbidden", 404: "not_found", 409: "conflict",
            413: "too_large", 422: "invalid", 429: "rate_limited"}.get(exc.status_code, "error")
    return JSONResponse({"error": {"code": code, "message": exc.detail, "request_id": getattr(request.state, "rid", "")}},
                        status_code=exc.status_code)


# --------------------------------------------------------------------------- auth deps
def current_user(authorization: Optional[str] = Header(None)):
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(401, "missing bearer token")
    u = auth.verify_token(authorization.split(" ", 1)[1].strip())
    if not u:
        raise HTTPException(401, "invalid or expired token")
    return u


def require(*roles):
    def dep(u=Depends(current_user)):
        if u["role"] not in roles:
            raise HTTPException(403, f"requires role: {' or '.join(roles)}")
        return u
    return dep


ANY = require("recruiter", "hiring_manager", "admin")
APPROVER = require("hiring_manager", "admin")
ADMIN = require("admin")


# --------------------------------------------------------------------------- schemas
class LoginIn(BaseModel):
    email: str
    password: str


class JobIn(BaseModel):
    title: str = Field(..., min_length=3, max_length=200)
    description: str = Field(..., min_length=30, max_length=20000)


class RankIn(BaseModel):
    shortlist_k: int = Field(20, ge=1, le=100)
    rerank_k: int = Field(50, ge=5, le=200)
    retrieve_k: int = Field(100, ge=10, le=500)
    use_judge: bool = True
    filters: dict = Field(default_factory=dict, description="min_years, skills (canonical ids), formats")


class DecisionIn(BaseModel):
    job_id: str
    candidate_id: str
    action: Literal["reject", "offer", "advance", "withdraw_offer", "shortlist", "hold", "note"]
    reason: str = Field(..., min_length=3, max_length=2000)
    run_id: Optional[str] = None


class ReviewIn(BaseModel):
    approve: bool
    comment: str = Field("", max_length=2000)


# --------------------------------------------------------------------------- system
@app.get("/", include_in_schema=False)
def root():
    return RedirectResponse("/app/")


@app.get("/api/v1/health", tags=["system"])
def health():
    c = db.q("SELECT COUNT(*) n FROM candidates WHERE deleted_at IS NULL", one=True)["n"]
    v = db.q("SELECT version FROM index_versions WHERE active=1", one=True)
    return {"status": "ok", "version": __version__, "candidates": c, "index_version": v["version"] if v else None}


@app.post("/api/v1/auth/login", tags=["auth"])
def login(body: LoginIn, request: Request):
    ok, _ = limiter.allow("login:" + body.email.lower(), cost=6)  # brute-force throttle: ~20 attempts/min
    if not ok:
        raise HTTPException(429, "too many login attempts")
    u = auth.authenticate(body.email, body.password)
    if not u:
        audit.log(body.email.lower(), "auth.login_failed", "", {})
        raise HTTPException(401, "invalid credentials")
    audit.log(u["email"], "auth.login", f"user:{u['id']}", {})
    return {"access_token": auth.issue_token(u), "token_type": "bearer", "user": u}


@app.get("/api/v1/me", tags=["auth"])
def me(u=Depends(current_user)):
    return u


# --------------------------------------------------------------------------- models
@app.get("/api/v1/models", tags=["models"])
def models():
    """Model registry: every model that can touch a run, with version, task, cost and measured latency."""
    return {"models": list_models()}


@app.get("/api/v1/models/{model_id}", tags=["models"])
def model_card(model_id: str):
    c = get_card(model_id)
    if not c:
        raise HTTPException(404, "unknown model")
    return c


@app.get("/api/v1/tools", tags=["models"])
def tools():
    """Agent tool registry: which agent may call which tool, and which models each tool uses."""
    return {"tools": orchestrator.TOOLS.describe(), "states": list(orchestrator.TRANSITIONS),
            "transitions": orchestrator.TRANSITIONS}


# --------------------------------------------------------------------------- jobs
@app.get("/api/v1/jobs", tags=["jobs"])
def jobs(u=Depends(ANY)):
    rows = db.q("SELECT id,title,created_by,created_at,spec_json FROM jobs ORDER BY created_at")
    for r in rows:
        r["spec"] = db.loads(r.pop("spec_json"))
        last = db.q("SELECT id,status,created_at FROM runs WHERE job_id=? ORDER BY created_at DESC LIMIT 1", (r["id"],), one=True)
        r["last_run"] = last
    return {"jobs": rows}


@app.post("/api/v1/jobs", status_code=201, tags=["jobs"])
def create_job(body: JobIn, u=Depends(ANY)):
    return services.create_job(body.title, body.description, u["email"])


@app.get("/api/v1/jobs/{job_id}", tags=["jobs"])
def job(job_id: str, u=Depends(ANY)):
    r = db.q("SELECT * FROM jobs WHERE id=?", (job_id,), one=True)
    if not r:
        raise HTTPException(404, "job not found")
    r["spec"] = db.loads(r.pop("spec_json"))
    r["pipeline"] = db.q("SELECT candidate_id, stage, updated_at FROM pipeline WHERE job_id=?", (job_id,))
    return r


# --------------------------------------------------------------------------- candidates
def _cand_summary(r):
    p = db.loads(r.get("parsed_json"), {}) or {}
    f = p.get("fields", {})
    fl = db.loads(r.get("flags_json"), {}) or {}
    return {"id": r["id"], "name": f.get("name", {}).get("value"), "format": r["format"],
            "years_experience": f.get("years_experience", {}).get("value"),
            "skills": [s["name"] for s in f.get("skills", [])],
            "parse_confidence": p.get("meta", {}).get("mean_confidence"),
            "flags": {"sensitive": len(fl.get("sensitive", [])), "injection": len(fl.get("injection", [])),
                      "low_confidence": fl.get("low_confidence", False)},
            "created_at": r["created_at"], "source": r["source"]}


@app.get("/api/v1/candidates", tags=["candidates"])
def candidates(u=Depends(ANY), q: str = "", limit: int = Query(50, le=500), offset: int = 0):
    rows = db.q("SELECT * FROM candidates WHERE deleted_at IS NULL ORDER BY id LIMIT ? OFFSET ?", (limit + 0 if not q else 10000, offset if not q else 0))
    out = [_cand_summary(r) for r in rows]
    if q:
        ql = q.lower()
        out = [c for c in out if ql in (c["name"] or "").lower() or ql in c["id"].lower()
               or any(ql in s.lower() for s in c["skills"])][offset:offset + limit]
    total = db.q("SELECT COUNT(*) n FROM candidates WHERE deleted_at IS NULL", one=True)["n"]
    return {"candidates": out, "total": total}


@app.post("/api/v1/candidates", status_code=202, tags=["candidates"])
async def upload(files: list[UploadFile] = File(...), u=Depends(ANY), rebuild_index: bool = True):
    """Upload one or more resumes (PDF, DOCX, scanned PDF). Parsing runs synchronously per file; the index
    rebuild is asynchronous - poll /api/v1/index for the new active version."""
    results = []
    for f in files[:50]:
        data = await f.read()
        suffix = Path(f.filename or "").suffix.lower()
        try:
            with tempfile.TemporaryDirectory() as td:
                tmp = Path(td) / (Path(f.filename or "resume").stem[:60] + suffix)
                tmp.write_bytes(data)
                r = services.ingest(tmp, u["email"])
            results.append({"file": f.filename, **r})
        except Exception as e:
            results.append({"file": f.filename, "error": str(e)[:300]})
    if rebuild_index and any("id" in r and not r.get("duplicate") for r in results):
        threading.Thread(target=index_mod.build_from_db, args=(u["email"],), daemon=True).start()
    return {"results": results, "index": "rebuilding" if rebuild_index else "unchanged"}


@app.get("/api/v1/candidates/{cid}", tags=["candidates"])
def candidate(cid: str, u=Depends(ANY)):
    r = db.q("SELECT * FROM candidates WHERE id=?", (cid,), one=True)
    if not r or r["deleted_at"]:
        raise HTTPException(404, "candidate not found or erased")
    audit.log(u["email"], "candidate.view", cid, {})
    p = db.loads(r["parsed_json"])
    return {**_cand_summary(r), "text": p["text"], "blocks": p["blocks"], "sections": p["sections"],
            "fields": p["fields"], "meta": p["meta"], "hidden_text": p["hidden_text"],
            "flags_detail": db.loads(r["flags_json"], {}), "blinded_text": r["redacted_text"],
            "pipeline": db.q("SELECT job_id, stage, updated_at FROM pipeline WHERE candidate_id=?", (cid,))}


@app.get("/api/v1/candidates/{cid}/file", tags=["candidates"])
def candidate_file(cid: str, u=Depends(ANY)):
    r = db.q("SELECT file_path, file_name FROM candidates WHERE id=? AND deleted_at IS NULL", (cid,), one=True)
    if not r or not r["file_path"] or not Path(r["file_path"]).exists():
        raise HTTPException(404, "file not available")
    audit.log(u["email"], "candidate.file_download", cid, {})
    return FileResponse(r["file_path"], filename=r["file_name"])


@app.delete("/api/v1/candidates/{cid}", tags=["candidates"])
def erase(cid: str, reason: str = "data subject request", u=Depends(APPROVER)):
    """Right to erasure: removes the file, parsed data, index entries and run copies; keeps a PII-free tombstone."""
    if not services.erase_candidate(cid, u["email"], reason):
        raise HTTPException(404, "candidate not found or already erased")
    return {"erased": cid, "index_version": db.q("SELECT version FROM index_versions WHERE active=1", one=True)["version"]}


# --------------------------------------------------------------------------- runs (async contract)
def _bg(run_id):
    try:
        orchestrator.execute(run_id)
    except Exception:
        pass  # status + trace already recorded


@app.post("/api/v1/jobs/{job_id}/rankings", status_code=202, tags=["runs"])
def start_ranking(job_id: str, body: RankIn = RankIn(), u=Depends(ANY),
                  idempotency_key: Optional[str] = Header(None)):
    if idempotency_key and idempotency_key in _idem:
        rid = _idem[idempotency_key]
    else:
        if not db.q("SELECT id FROM jobs WHERE id=?", (job_id,), one=True):
            raise HTTPException(404, "job not found")
        rid = orchestrator.create_run(job_id, u["email"], body.model_dump())
        if idempotency_key:
            _idem[idempotency_key] = rid
        threading.Thread(target=_bg, args=(rid,), daemon=True).start()
    return JSONResponse({"run_id": rid, "status": "queued", "status_url": f"/api/v1/runs/{rid}"}, status_code=202,
                        headers={"Location": f"/api/v1/runs/{rid}"})


@app.get("/api/v1/runs/{run_id}", tags=["runs"])
def get_run(run_id: str, u=Depends(ANY)):
    r = db.q("SELECT id,job_id,status,state,created_by,created_at,finished_at,error,index_version,result_json "
             "FROM runs WHERE id=?", (run_id,), one=True)
    if not r:
        raise HTTPException(404, "run not found")
    r["result"] = db.loads(r.pop("result_json"))
    return r


@app.get("/api/v1/runs/{run_id}/trace", tags=["runs"])
def get_trace(run_id: str, u=Depends(ANY)):
    r = db.q("SELECT trace_json, state, status FROM runs WHERE id=?", (run_id,), one=True)
    if not r:
        raise HTTPException(404, "run not found")
    return {"run_id": run_id, "state": r["state"], "status": r["status"], "trace": db.loads(r["trace_json"], [])}


@app.post("/api/v1/runs/{run_id}/resume", status_code=202, tags=["runs"])
def resume_run(run_id: str, u=Depends(ANY)):
    r = db.q("SELECT status FROM runs WHERE id=?", (run_id,), one=True)
    if not r:
        raise HTTPException(404, "run not found")
    if r["status"] == "completed":
        raise HTTPException(409, "run already completed")
    threading.Thread(target=_bg, args=(run_id,), daemon=True).start()
    return {"run_id": run_id, "status": "resuming", "status_url": f"/api/v1/runs/{run_id}"}


@app.get("/api/v1/runs", tags=["runs"])
def list_runs(job_id: Optional[str] = None, u=Depends(ANY)):
    if job_id:
        rows = db.q("SELECT id,job_id,status,state,created_by,created_at,finished_at FROM runs WHERE job_id=? "
                    "ORDER BY created_at DESC LIMIT 50", (job_id,))
    else:
        rows = db.q("SELECT id,job_id,status,state,created_by,created_at,finished_at FROM runs ORDER BY created_at DESC LIMIT 50")
    return {"runs": rows}


# --------------------------------------------------------------------------- decisions + human approval
@app.post("/api/v1/decisions", status_code=201, tags=["decisions"])
def request_decision(body: DecisionIn, u=Depends(ANY)):
    """Consequential actions (reject, offer, advance, withdraw_offer) are created as PENDING and only take
    effect after a different authenticated hiring manager approves and signs them."""
    if not db.q("SELECT id FROM candidates WHERE id=? AND deleted_at IS NULL", (body.candidate_id,), one=True):
        raise HTTPException(404, "candidate not found")
    did = "D" + uuid.uuid4().hex[:10].upper()
    rec = None
    if body.run_id:
        res = db.loads((db.q("SELECT result_json FROM runs WHERE id=?", (body.run_id,), one=True) or {}).get("result_json"), {})
        rec = next(({k: s[k] for k in ("rank", "score", "probability", "recommendation", "gaps", "model_ids")}
                    for s in (res or {}).get("shortlist", []) if s["candidate_id"] == body.candidate_id), None)
    consequential = body.action in CONSEQUENTIAL
    status = "pending_approval" if consequential else "executed"
    db.x("INSERT INTO decisions(id,run_id,job_id,candidate_id,action,status,reason,recommendation_json,requested_by,"
         "requested_at) VALUES(?,?,?,?,?,?,?,?,?,?)", (did, body.run_id, body.job_id, body.candidate_id, body.action,
                                                      status, body.reason, db.dumps(rec), u["email"], db.now()))
    if not consequential and body.action != "note":
        db.x("INSERT OR REPLACE INTO pipeline(job_id,candidate_id,stage,updated_at) VALUES(?,?,?,?)",
             (body.job_id, body.candidate_id, body.action, db.now()))
    audit.log(u["email"], "decision.request", did, {"action": body.action, "candidate": body.candidate_id,
                                                    "job": body.job_id, "status": status})
    return {"id": did, "status": status, "requires_approval": consequential}


@app.get("/api/v1/decisions", tags=["decisions"])
def list_decisions(status: Optional[str] = None, u=Depends(ANY)):
    if status:
        rows = db.q("SELECT * FROM decisions WHERE status=? ORDER BY requested_at DESC", (status,))
    else:
        rows = db.q("SELECT * FROM decisions ORDER BY requested_at DESC LIMIT 200")
    for r in rows:
        r["recommendation"] = db.loads(r.pop("recommendation_json"))
    return {"decisions": rows}


@app.post("/api/v1/decisions/{did}/review", tags=["decisions"])
def review_decision(did: str, body: ReviewIn, u=Depends(APPROVER)):
    d = db.q("SELECT * FROM decisions WHERE id=?", (did,), one=True)
    if not d:
        raise HTTPException(404, "decision not found")
    if d["status"] != "pending_approval":
        raise HTTPException(409, f"decision is {d['status']}")
    if d["requested_by"] == u["email"]:
        raise HTTPException(403, "four-eyes rule: the requester cannot approve their own decision")
    payload = {"decision_id": did, "action": d["action"], "candidate_id": d["candidate_id"], "job_id": d["job_id"],
               "approve": body.approve, "ts": round(db.now(), 3)}
    sig = auth.sign_decision(u, payload)
    status = "approved_executed" if body.approve else "denied"
    db.x("UPDATE decisions SET status=?, decided_by=?, decided_at=?, signature=? WHERE id=?",
         (status, u["email"], payload["ts"], sig, did))
    if body.approve:
        stage = {"reject": "rejected", "offer": "offered", "advance": "interview", "withdraw_offer": "offer_withdrawn"}[d["action"]]
        db.x("INSERT OR REPLACE INTO pipeline(job_id,candidate_id,stage,updated_at) VALUES(?,?,?,?)",
             (d["job_id"], d["candidate_id"], stage, db.now()))
    audit.log(u["email"], "decision.review", did, {"approve": body.approve, "action": d["action"],
                                                   "signature": sig[:16], "comment": body.comment[:200]})
    return {"id": did, "status": status, "signature": sig, "signed_by": u["email"]}


# --------------------------------------------------------------------------- human relevance labelling
class LabelIn(BaseModel):
    qid: str
    candidate_id: str
    grade: int = Field(..., ge=0, le=3)


def _annotator(u):
    from .labelling import ANNOTATORS
    who = ANNOTATORS.get(u["email"])
    if not who:
        raise HTTPException(403, "only the two registered annotators can label relevance")
    return who


@app.get("/api/v1/labels/progress", tags=["evaluation"])
def label_progress(u=Depends(ANY)):
    from . import labelling
    return labelling.progress()


@app.get("/api/v1/labels/next", tags=["evaluation"])
def label_next(u=Depends(ANY)):
    """Next unlabelled (job, resume) pair for this annotator, in their own random order, without system scores."""
    from . import labelling
    who = _annotator(u)
    return {"annotator": who, "task": labelling.next_task(who), "progress": labelling.progress()}


@app.post("/api/v1/labels", tags=["evaluation"])
def label_save(body: LabelIn, u=Depends(ANY)):
    from . import labelling
    who = _annotator(u)
    try:
        labelling.save(who, body.qid, body.candidate_id, body.grade)
    except (KeyError, ValueError) as e:
        raise HTTPException(400, str(e))
    audit.log(u["email"], "label.save", f"{body.qid}/{body.candidate_id}", {"grade": body.grade})
    return labelling.progress()


@app.post("/api/v1/labels/undo", tags=["evaluation"])
def label_undo(u=Depends(ANY)):
    from . import labelling
    return {"undone": labelling.undo_last(_annotator(u)), "progress": labelling.progress()}


# --------------------------------------------------------------------------- audit / admin
@app.get("/api/v1/audit", tags=["audit"])
def audit_log(limit: int = Query(200, le=1000), action: Optional[str] = None, u=Depends(APPROVER)):
    return {"entries": audit.recent(limit, action)}


@app.get("/api/v1/audit/verify", tags=["audit"])
def audit_verify(u=Depends(APPROVER)):
    return audit.verify()


@app.get("/api/v1/index", tags=["admin"])
def index_info(u=Depends(ANY)):
    rows = index_mod.info()
    for r in rows:
        r["params"] = json.loads(r.pop("params_json"))
    return {"versions": rows}


@app.post("/api/v1/index/rebuild", status_code=202, tags=["admin"])
def index_rebuild(u=Depends(ADMIN)):
    threading.Thread(target=index_mod.build_from_db, args=(u["email"],), daemon=True).start()
    return {"status": "rebuilding"}


@app.post("/api/v1/admin/retention/purge", tags=["admin"])
def purge(days: Optional[int] = None, u=Depends(ADMIN)):
    erased = services.retention_purge(u["email"], days) if days is not None else services.retention_purge(u["email"])
    return {"erased": erased}


@app.get("/api/v1/admin/users", tags=["admin"])
def users(u=Depends(ADMIN)):
    return {"users": db.q("SELECT id,email,name,role,created_at FROM users")}


# --------------------------------------------------------------------------- evaluation
@app.get("/api/v1/eval/latest", tags=["evaluation"])
def eval_latest():
    p = ROOT / "eval" / "results" / "summary.json"
    if not p.exists():
        raise HTTPException(404, "no evaluation run yet - run: python eval/run_eval.py")
    return json.loads(p.read_text())


app.mount("/app", StaticFiles(directory=str(ROOT / "web"), html=True), name="web")
app.mount("/eval-assets", StaticFiles(directory=str(ROOT / "eval" / "results"), check_dir=False), name="eval")


@app.on_event("startup")
def _startup():
    db.conn()
    if not db.q("SELECT id FROM users LIMIT 1"):
        services.seed()

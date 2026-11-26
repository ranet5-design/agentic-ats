"""Append-only, hash-chained audit log.

Each entry stores sha256(prev_hash + canonical entry). Editing or deleting any past row breaks the chain,
which /api/v1/audit/verify detects. PII is never written here: actors are user emails of staff, targets
are opaque ids, and details pass through the redactor.
"""
import hashlib
import json

from . import db
from .security import redact_pii

GENESIS = "0" * 64


def _digest(prev, ts, actor, action, target, details):
    payload = json.dumps([prev, round(ts, 6), actor, action, target, details], sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode()).hexdigest()


def log(actor, action, target="", details=None):
    details = json.loads(redact_pii(json.dumps(details or {}, default=str)))
    with db._lock:
        last = db.q("SELECT hash FROM audit ORDER BY seq DESC LIMIT 1", one=True)
        prev = last["hash"] if last else GENESIS
        ts = db.now()
        h = _digest(prev, ts, actor, action, target, details)
        db.x("INSERT INTO audit(ts,actor,action,target,details_json,prev_hash,hash) VALUES(?,?,?,?,?,?,?)",
             (ts, actor, action, target, json.dumps(details, sort_keys=True), prev, h))
    return h


def verify():
    rows = db.q("SELECT * FROM audit ORDER BY seq")
    prev = GENESIS
    for r in rows:
        d = json.loads(r["details_json"])
        if r["prev_hash"] != prev or _digest(prev, r["ts"], r["actor"], r["action"], r["target"], d) != r["hash"]:
            return {"ok": False, "broken_at_seq": r["seq"], "entries": len(rows)}
        prev = r["hash"]
    return {"ok": True, "entries": len(rows), "head": prev}


def recent(limit=200, action=None):
    if action:
        rows = db.q("SELECT * FROM audit WHERE action=? ORDER BY seq DESC LIMIT ?", (action, limit))
    else:
        rows = db.q("SELECT * FROM audit ORDER BY seq DESC LIMIT ?", (limit,))
    for r in rows:
        r["details"] = json.loads(r.pop("details_json"))
    return rows

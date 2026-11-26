"""Domain services: resume ingestion, job extraction, erasure and retention."""
import hashlib
import json
import re
import shutil
import uuid
from pathlib import Path

from . import db
from .audit import log
from .config import DATA_DIR, RETENTION_DAYS, UPLOAD_DIR
from .parsing import skills as sk
from .parsing.parser import parse_file
from .security import blind_text, detect_injection, detect_sensitive

ALLOWED_EXT = {".pdf", ".docx", ".txt"}
MAX_BYTES = 8 * 1024 * 1024


def ingest(path, actor="system", candidate_id=None, source="upload", copy=True):
    path = Path(path)
    if path.suffix.lower() not in ALLOWED_EXT:
        raise ValueError(f"unsupported file type {path.suffix}; allowed: {sorted(ALLOWED_EXT)}")
    data = path.read_bytes()
    if len(data) > MAX_BYTES:
        raise ValueError("file larger than 8 MB")
    if path.suffix.lower() == ".pdf" and not data.startswith(b"%PDF"):
        raise ValueError("file is not a valid PDF")
    if path.suffix.lower() == ".docx" and not data.startswith(b"PK"):
        raise ValueError("file is not a valid DOCX")
    sha = hashlib.sha256(data).hexdigest()
    dup = db.q("SELECT id FROM candidates WHERE sha256=? AND deleted_at IS NULL", (sha,), one=True)
    if dup:
        return {"id": dup["id"], "duplicate": True}
    cid = candidate_id or ("C" + uuid.uuid4().hex[:8].upper())
    dest = UPLOAD_DIR / f"{cid}{path.suffix.lower()}"
    if copy:
        shutil.copyfile(path, dest)
    parsed = parse_file(dest if copy else path)
    name = parsed["fields"].get("name", {}).get("value")
    text = parsed["text"]
    flags = {
        "sensitive": detect_sensitive(text),
        "injection": detect_injection(text) + [dict(h, hidden=True) for ht in parsed["hidden_text"]
                                               for h in detect_injection(ht["text"])],
        "hidden_text": parsed["hidden_text"],
        "low_confidence": parsed["meta"]["mean_confidence"] < 0.85,
    }
    blinded = blind_text(text, name)
    fmt = parsed["meta"]["format"]
    db.x("INSERT OR REPLACE INTO candidates(id,file_name,file_path,sha256,format,parsed_json,redacted_text,flags_json,"
         "source,consent,created_at,deleted_at) VALUES(?,?,?,?,?,?,?,?,?,1,?,NULL)",
         (cid, path.name, str(dest if copy else path), sha, fmt, db.dumps(parsed), blinded, db.dumps(flags), source,
          db.now()))
    log(actor, "candidate.ingest", cid, {"format": fmt, "chars": len(text), "skills": len(parsed["fields"]["skills"]),
                                         "sensitive_flags": len(flags["sensitive"]), "injection_flags": len(flags["injection"]),
                                         "parse_ms": parsed["meta"]["parse_ms"]})
    return {"id": cid, "duplicate": False, "format": fmt, "flags": {k: (len(v) if isinstance(v, list) else v)
                                                                     for k, v in flags.items()}}


def extract_job_spec(title, text):
    """JD extractor: title, must-have and nice-to-have canonical skills, minimum years."""
    low = text.lower()
    must_txt, nice_txt = text, ""
    m = re.search(r"(requirements|must[ -]have|what you need|qualifications)", low)
    n = re.search(r"(nice[ -]to[ -]have|preferred|bonus|desirable)", low)
    if m and n and n.start() > m.start():
        must_txt, nice_txt = text[m.start():n.start()], text[n.start():]
    elif m:
        must_txt = text[m.start():]
    must = [s for s in dict.fromkeys(x["skill"] for x in sk.find_skills(must_txt))]
    nice = [s for s in dict.fromkeys(x["skill"] for x in sk.find_skills(nice_txt)) if s not in must]
    if not must:  # unstructured JD: treat everything as must-have
        must = [s for s in dict.fromkeys(x["skill"] for x in sk.find_skills(text))]
    ym = re.search(r"(\d+)\s*\+?\s*(years|yrs)", low)
    spans = {s: next(([x["start"], x["end"]] for x in sk.find_skills(text) if x["skill"] == s), None) for s in must + nice}
    return {"title": title or text.strip().split("\n", 1)[0][:120], "must": must, "nice": nice,
            "min_years": int(ym.group(1)) if ym else 0, "skill_spans": spans,
            "must_names": [sk.display(s) for s in must], "nice_names": [sk.display(s) for s in nice]}


def create_job(title, text, actor, job_id=None):
    jid = job_id or ("J" + uuid.uuid4().hex[:6].upper())
    spec = extract_job_spec(title, text)
    db.x("INSERT OR REPLACE INTO jobs(id,title,text,spec_json,created_by,created_at) VALUES(?,?,?,?,?,?)",
         (jid, spec["title"], text, db.dumps(spec), actor, db.now()))
    log(actor, "job.create", jid, {"must": spec["must"], "nice": spec["nice"], "min_years": spec["min_years"]})
    return {"id": jid, "spec": spec}


def erase_candidate(cid, actor, reason="data subject request"):
    """Right to erasure: delete file, parsed data, text and decisions content; keep a PII-free tombstone."""
    row = db.q("SELECT * FROM candidates WHERE id=?", (cid,), one=True)
    if not row or row["deleted_at"]:
        return False
    if row["file_path"] and Path(row["file_path"]).exists() and Path(row["file_path"]).parent == UPLOAD_DIR:
        Path(row["file_path"]).unlink()
    db.x("UPDATE candidates SET file_name=NULL,file_path=NULL,parsed_json=NULL,redacted_text=NULL,flags_json=NULL,"
         "deleted_at=? WHERE id=?", (db.now(), cid))
    db.x("UPDATE decisions SET recommendation_json=NULL, reason='[erased]' WHERE candidate_id=?", (cid,))
    db.x("DELETE FROM pipeline WHERE candidate_id=?", (cid,))
    # purge the candidate from stored run results so no copy of their data survives
    for r in db.q("SELECT id,result_json FROM runs WHERE result_json LIKE ?", (f'%"{cid}"%',)):
        res = db.loads(r["result_json"], {})
        res["shortlist"] = [s for s in res.get("shortlist", []) if s["candidate_id"] != cid]
        res["erased_candidates"] = res.get("erased_candidates", []) + [cid]
        db.x("UPDATE runs SET result_json=? WHERE id=?", (db.dumps(res), r["id"]))
    log(actor, "candidate.erase", cid, {"reason": reason, "sha256_prefix": (row["sha256"] or "")[:8]})
    from .retrieval.index import build_from_db
    build_from_db(actor)
    return True


def retention_purge(actor, days=RETENTION_DAYS):
    cutoff = db.now() - days * 86400
    old = db.q("SELECT id FROM candidates WHERE deleted_at IS NULL AND created_at < ? AND source != 'seed'", (cutoff,))
    for r in old:
        erase_candidate(r["id"], actor, reason=f"retention policy ({days} days)")
    log(actor, "retention.purge", "", {"days": days, "erased": len(old)})
    return [r["id"] for r in old]


def seed(force=False):
    """Load the seeded offline dataset: users, 12 jobs, 300 resumes; build index v1."""
    from .auth import create_user
    from .retrieval.index import build_from_db
    create_user("recruiter@ats.local", "Rehana Recruiter", "recruiter", "Recruiter#2026")
    create_user("manager@ats.local", "Hamid Hiring-Manager", "hiring_manager", "Manager#2026")
    create_user("admin@ats.local", "Asma Admin", "admin", "Admin#2026")
    n = db.q("SELECT COUNT(*) c FROM candidates", one=True)["c"]
    if n and not force:
        return {"seeded": False, "candidates": n}
    for j in json.loads((DATA_DIR / "jobs" / "jobs.json").read_text()):
        create_job(j["title"], (DATA_DIR / "jobs" / j["file"]).read_text(encoding="utf-8"), "seed", job_id=j["id"])
    manifest = json.loads((DATA_DIR / "resumes" / "manifest.json").read_text())
    for i, m in enumerate(manifest):
        ingest(DATA_DIR / "resumes" / m["file"], "seed", candidate_id=m["id"], source="seed", copy=False)
        if (i + 1) % 25 == 0:
            print(f"  ingested {i + 1}/{len(manifest)}", flush=True)
    build_from_db("seed")
    return {"seeded": True, "candidates": len(manifest)}

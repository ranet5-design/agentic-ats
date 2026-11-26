"""SQLite persistence (single file, zero setup, works offline)."""
import json
import sqlite3
import threading
import time

from .config import DB_PATH

_lock = threading.RLock()
_conn = None

SCHEMA = """
CREATE TABLE IF NOT EXISTS users(
  id INTEGER PRIMARY KEY, email TEXT UNIQUE NOT NULL, name TEXT, role TEXT NOT NULL,
  pw_hash TEXT NOT NULL, created_at REAL);
CREATE TABLE IF NOT EXISTS candidates(
  id TEXT PRIMARY KEY, file_name TEXT, file_path TEXT, sha256 TEXT, format TEXT,
  parsed_json TEXT, redacted_text TEXT, flags_json TEXT, source TEXT, consent INTEGER DEFAULT 1,
  created_at REAL, deleted_at REAL);
CREATE TABLE IF NOT EXISTS jobs(
  id TEXT PRIMARY KEY, title TEXT, text TEXT, spec_json TEXT, created_by TEXT, created_at REAL);
CREATE TABLE IF NOT EXISTS runs(
  id TEXT PRIMARY KEY, job_id TEXT, status TEXT, state TEXT, created_by TEXT, created_at REAL,
  finished_at REAL, checkpoint_json TEXT, result_json TEXT, trace_json TEXT, error TEXT,
  config_json TEXT, index_version INTEGER);
CREATE TABLE IF NOT EXISTS decisions(
  id TEXT PRIMARY KEY, run_id TEXT, job_id TEXT, candidate_id TEXT, action TEXT, status TEXT,
  reason TEXT, recommendation_json TEXT, requested_by TEXT, requested_at REAL,
  decided_by TEXT, decided_at REAL, signature TEXT);
CREATE TABLE IF NOT EXISTS pipeline(
  job_id TEXT, candidate_id TEXT, stage TEXT, updated_at REAL, PRIMARY KEY(job_id, candidate_id));
CREATE TABLE IF NOT EXISTS audit(
  seq INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, actor TEXT, action TEXT, target TEXT,
  details_json TEXT, prev_hash TEXT, hash TEXT);
CREATE TABLE IF NOT EXISTS index_versions(
  version INTEGER PRIMARY KEY, created_at REAL, n_docs INTEGER, doc_hash TEXT, params_json TEXT, active INTEGER);
"""


def conn():
    global _conn
    with _lock:
        if _conn is None:
            DB_PATH.parent.mkdir(parents=True, exist_ok=True)
            _conn = sqlite3.connect(str(DB_PATH), check_same_thread=False)
            _conn.row_factory = sqlite3.Row
            _conn.execute("PRAGMA journal_mode=WAL")
            _conn.executescript(SCHEMA)
        return _conn


def reset_connection():
    global _conn
    with _lock:
        if _conn is not None:
            _conn.close()
        _conn = None


def q(sql, args=(), one=False):
    with _lock:
        cur = conn().execute(sql, args)
        rows = cur.fetchall()
    rows = [dict(r) for r in rows]
    return (rows[0] if rows else None) if one else rows


def x(sql, args=()):
    with _lock:
        c = conn()
        cur = c.execute(sql, args)
        c.commit()
        return cur.lastrowid


def dumps(o):
    return json.dumps(o, default=str, separators=(",", ":"))


def loads(s, default=None):
    return json.loads(s) if s else default


def now():
    return time.time()

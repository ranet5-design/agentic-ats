"""Central configuration. Every value can be overridden by an ATS_* environment variable."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get("ATS_DATA_DIR", ROOT / "data"))
STORE_DIR = Path(os.environ.get("ATS_STORE_DIR", ROOT / "store"))
UPLOAD_DIR = STORE_DIR / "uploads"
DB_PATH = Path(os.environ.get("ATS_DB_PATH", STORE_DIR / "ats.sqlite3"))
INDEX_DIR = STORE_DIR / "index"

SECRET_KEY = os.environ.get("ATS_SECRET_KEY", "dev-only-change-me-7f3a9c")
TOKEN_TTL_SECONDS = int(os.environ.get("ATS_TOKEN_TTL", 8 * 3600))

# Retrieval / ranking budget
RETRIEVE_K = int(os.environ.get("ATS_RETRIEVE_K", 100))      # per retriever
RERANK_K = int(os.environ.get("ATS_RERANK_K", 50))           # cross-scorer runs on top-50 only
SHORTLIST_K = int(os.environ.get("ATS_SHORTLIST_K", 20))
RRF_K = 60

# Agent caps
MAX_ITERATIONS = int(os.environ.get("ATS_MAX_ITERATIONS", 3))
MAX_STEPS = int(os.environ.get("ATS_MAX_STEPS", 20))
RUN_TIME_BUDGET_S = float(os.environ.get("ATS_RUN_BUDGET_S", 60))
TOOL_RETRIES = 2

# Privacy
RETENTION_DAYS = int(os.environ.get("ATS_RETENTION_DAYS", 180))
BLIND_MODE = os.environ.get("ATS_BLIND_MODE", "1") == "1"   # redact sensitive attributes before scoring

# Rate limiting (token bucket)
RATE_LIMIT_PER_MIN = int(os.environ.get("ATS_RATE_LIMIT", 120))

# Optional hosted LLM judge (off unless a key is present -> local fallback)
ANTHROPIC_API_KEY = os.environ.get("ANTHROPIC_API_KEY", "")
LLM_JUDGE_MODEL = os.environ.get("ATS_LLM_MODEL", "claude-haiku-5-5")

for d in (STORE_DIR, UPLOAD_DIR, INDEX_DIR):
    d.mkdir(parents=True, exist_ok=True)

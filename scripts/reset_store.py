"""Wipe store/ and rebuild it from the seeded dataset (users, 12 jobs, 300 resumes, index v1).

    python scripts/reset_store.py
"""
import shutil
import sys
import warnings
from pathlib import Path

warnings.filterwarnings("ignore")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from app.config import STORE_DIR  # noqa: E402

shutil.rmtree(STORE_DIR, ignore_errors=True)
for d in (STORE_DIR, STORE_DIR / "uploads", STORE_DIR / "index"):
    d.mkdir(parents=True, exist_ok=True)
from app import services  # noqa: E402

print(services.seed())

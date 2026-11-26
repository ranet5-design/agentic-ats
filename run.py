"""Start the Agentic ATS.

    python run.py            # seeds the offline dataset on first start, then serves http://127.0.0.1:8000
    python run.py --reset    # wipe store/ and re-seed from data/
    python run.py --port 9000
"""
import argparse
import shutil
import sys
import warnings

warnings.filterwarnings("ignore")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--reset", action="store_true", help="delete store/ and re-seed")
    a = ap.parse_args()
    from app.config import STORE_DIR
    if a.reset:
        shutil.rmtree(STORE_DIR, ignore_errors=True)
        STORE_DIR.mkdir(parents=True, exist_ok=True)
        for d in ("uploads", "index"):
            (STORE_DIR / d).mkdir(exist_ok=True)
    import subprocess
    from app.config import ROOT
    if not (ROOT / "data/jobs_real/cache").exists():  # real postings are not redistributed: fetch them once (needs internet)
        subprocess.run([sys.executable, str(ROOT / "data/fetch_real_jobs.py")], check=False)
    from app import db, services
    db.conn()
    print("Seeding (first start parses 300 resumes incl. OCR; ~2 minutes)..." if not db.q("SELECT id FROM users LIMIT 1") else "Store found.")
    print(services.seed())
    import uvicorn
    print(f"Agentic ATS on http://{a.host}:{a.port}/app/   API docs: http://{a.host}:{a.port}/docs")
    uvicorn.run("app.main:app", host=a.host, port=a.port, log_level="warning")


if __name__ == "__main__":
    sys.exit(main())

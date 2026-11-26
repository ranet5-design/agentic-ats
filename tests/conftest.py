"""Test fixtures: an isolated temporary store seeded with a 34-resume subset (30 digital + 4 scans)."""
import json
import os
import sys
import tempfile
import warnings
from pathlib import Path

warnings.filterwarnings("ignore")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
_tmp = tempfile.mkdtemp(prefix="ats_test_")
os.environ["ATS_STORE_DIR"] = _tmp
os.environ["ATS_DB_PATH"] = str(Path(_tmp) / "test.sqlite3")
os.environ["ATS_RATE_LIMIT"] = "100000"
os.environ.pop("ANTHROPIC_API_KEY", None)

import pytest  # noqa: E402

from app import db, services  # noqa: E402
from app.auth import create_user  # noqa: E402
from app.retrieval.index import build_from_db  # noqa: E402

DATA = ROOT / "data"


@pytest.fixture(scope="session", autouse=True)
def seeded():
    create_user("recruiter@ats.local", "Rec", "recruiter", "Recruiter#2026")
    create_user("manager@ats.local", "Man", "hiring_manager", "Manager#2026")
    create_user("manager2@ats.local", "Man2", "hiring_manager", "Manager2#2026")
    create_user("admin@ats.local", "Adm", "admin", "Admin#2026")
    for j in json.loads((DATA / "jobs" / "jobs.json").read_text()):
        services.create_job(j["title"], (DATA / "jobs" / j["file"]).read_text(encoding="utf-8"), "seed", job_id=j["id"])
    manifest = json.loads((DATA / "resumes" / "manifest.json").read_text())
    digital = [m for m in manifest if m["format"] != "scan"][:30]
    scans = [m for m in manifest if m["format"] == "scan"][:4]
    for m in digital + scans:
        services.ingest(DATA / "resumes" / m["file"], "seed", candidate_id=m["id"], source="seed", copy=False)
    # make sure at least one planted injection resume is present
    latent = json.loads((DATA / "_hidden" / "latent_profiles.json").read_text())
    inj = next(c for c, v in latent.items() if v["injection"] and v["format"] != "scan")
    m = next(x for x in manifest if x["id"] == inj)
    services.ingest(DATA / "resumes" / m["file"], "seed", candidate_id=m["id"], source="seed", copy=False)
    build_from_db("seed")
    yield
    db.reset_connection()


@pytest.fixture(scope="session")
def client(seeded):
    from fastapi.testclient import TestClient
    from app.main import app
    return TestClient(app)


def _login(client, email, pw):
    r = client.post("/api/v1/auth/login", json={"email": email, "password": pw})
    assert r.status_code == 200, r.text
    return {"Authorization": "Bearer " + r.json()["access_token"]}


@pytest.fixture(scope="session")
def rec(client):
    return _login(client, "recruiter@ats.local", "Recruiter#2026")


@pytest.fixture(scope="session")
def mgr(client):
    return _login(client, "manager@ats.local", "Manager#2026")


@pytest.fixture(scope="session")
def mgr2(client):
    return _login(client, "manager2@ats.local", "Manager2#2026")


@pytest.fixture(scope="session")
def adm(client):
    return _login(client, "admin@ats.local", "Admin#2026")


@pytest.fixture(scope="session")
def completed_run(seeded):
    from app.agents import orchestrator
    rid = orchestrator.create_run("J01", "test")
    res = orchestrator.execute(rid)
    return rid, res

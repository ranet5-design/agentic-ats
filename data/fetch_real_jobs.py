"""Fetch real, public job postings for the 12 evaluation roles (query set from real job descriptions).

Source: the public Greenhouse job-board API (boards-api.greenhouse.io), which companies publish for their careers
pages. For each role we pick one live posting whose title matches the role and whose requirements overlap most with
the role's skills. The posting TEXT is cached locally only (data/jobs_real/cache/, git-ignored - it is the employer's
copyrighted text); the repository keeps just the source list (company, title, URL, fetch date) in sources.json so the
set can be re-fetched. If a posting has been taken down, re-running picks the closest live replacement.

    python data/fetch_real_jobs.py            # use sources.json if present, else select fresh postings
    python data/fetch_real_jobs.py --reselect # select fresh postings
"""
import html
import json
import re
import sys
from datetime import date
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from app.services import extract_job_spec  # noqa: E402

OUT = ROOT / "data" / "jobs_real"
CACHE = OUT / "cache"
COMPANIES = ["stripe", "gitlab", "databricks", "cloudflare", "mongodb", "elastic", "coinbase", "robinhood", "airbnb",
             "figma", "gomotive", "discord"]
ROLES = {  # real-job id -> (role family, synthetic counterpart, title regex)
    "R01": ("backend", "J01", r"\b(backend|back-end|back end)\b.*engineer|software engineer.*\b(backend|back-end|api|platform)\b"),
    "R02": ("frontend", "J02", r"\b(frontend|front-end|front end)\b.*engineer|software engineer.*\b(frontend|front-end|web)\b"),
    "R03": ("ml_engineer", "J03", r"machine learning engineer|\bml engineer|ml platform|ai engineer"),
    "R04": ("data_scientist", "J04", r"data scientist"),
    "R05": ("devops", "J05", r"site reliability|\bsre\b|devops|infrastructure engineer|production engineer"),
    "R06": ("data_analyst", "J06", r"data analyst|analytics analyst|business intelligence analyst|\bbi analyst"),
    "R07": ("data_engineer", "J07", r"data engineer|analytics engineer"),
    "R08": ("mobile", "J08", r"android|mobile (software )?engineer|software engineer.*\b(android|mobile)\b"),
    "R09": ("qa", "J09", r"\bqa\b|quality (assurance|engineer)|test (automation|engineer)|\bsdet\b|software engineer in test"),
    "R10": ("security", "J10", r"security engineer"),
    "R11": ("product_manager", "J11", r"product manager"),
    "R12": ("fullstack", "J12", r"full[- ]?stack"),
}
EXCLUDE = r"\b(manager|director|head|vp|principal|staff|intern|lead|recruit)\b"


def clean(content):
    t = html.unescape(html.unescape(content or ""))
    t = re.sub(r"<\s*(br|/p|/li|/h\d|/div)\s*/?>", "\n", t, flags=re.I)
    t = re.sub(r"<li[^>]*>", "- ", t, flags=re.I)
    t = re.sub(r"<[^>]+>", "", t)
    t = re.sub(r"[ \t ]+", " ", t)
    return re.sub(r"\n\s*\n+", "\n\n", t).strip()


def fetch_board(c):
    r = httpx.get(f"https://boards-api.greenhouse.io/v1/boards/{c}/jobs", params={"content": "true"}, timeout=60)
    r.raise_for_status()
    return r.json().get("jobs", [])


def select():
    specs = json.loads((ROOT / "data/_hidden/job_specs.json").read_text())
    boards = {}
    for c in COMPANIES:
        try:
            boards[c] = fetch_board(c)
            print(f"  {c}: {len(boards[c])} postings")
        except Exception as e:
            print(f"  {c}: skipped ({type(e).__name__})")
    chosen, used = {}, set()
    for rid, (role, jid, pat) in ROLES.items():
        target = set(specs[jid]["must"]) | set(specs[jid]["nice"])
        best = None
        for c, jobs in boards.items():
            for j in jobs:
                title = j.get("title", "")
                excl = EXCLUDE if role != "product_manager" else r"\b(director|head|vp|intern|group)\b"
                if not re.search(pat, title, re.I) or re.search(excl, title, re.I):
                    continue
                text = clean(j.get("content"))
                if len(text) < 800:
                    continue
                spec = extract_job_spec(title, text)
                overlap = len(target & set(spec["must"] + spec["nice"]))
                key = (overlap, spec["min_years"] > 0, -abs(len(text) - 4000), c not in used, str(j["id"]))
                if best is None or key > best[0]:
                    best = (key, c, j, text)
        if best:
            _, c, j, text = best
            used.add(c)
            chosen[rid] = {"id": rid, "role": role, "synthetic_counterpart": jid, "company": c, "title": j["title"],
                           "greenhouse_id": j["id"], "url": j.get("absolute_url"), "fetched": str(date.today())}
            (CACHE / f"{rid}.txt").write_text(f"{j['title']} ({c})\n\n{text}", encoding="utf-8")
            print(f"{rid} {role:16s} <- {c}: {j['title']}  (skill overlap {best[0][0]})")
        else:
            print(f"{rid} {role}: no matching live posting")
    return chosen


def refetch(sources):
    missing = []
    for rid, s in sources.items():
        try:
            r = httpx.get(f"https://boards-api.greenhouse.io/v1/boards/{s['company']}/jobs/{s['greenhouse_id']}", timeout=60)
            r.raise_for_status()
            j = r.json()
            (CACHE / f"{rid}.txt").write_text(f"{j['title']} ({s['company']})\n\n{clean(j.get('content'))}", encoding="utf-8")
        except Exception:
            missing.append(rid)
    return missing


def main():
    CACHE.mkdir(parents=True, exist_ok=True)
    src = OUT / "sources.json"
    if src.exists() and "--reselect" not in sys.argv:
        sources = json.loads(src.read_text())
        missing = [r for r in sources if not (CACHE / f"{r}.txt").exists()]
        if missing:
            gone = refetch({r: sources[r] for r in missing})
            if gone:
                print("postings no longer live:", gone, "- run with --reselect")
        print(f"{len(sources)} real job descriptions available in {CACHE}")
        return
    sources = select()
    src.write_text(json.dumps(sources, indent=2), encoding="utf-8")
    print(f"saved {len(sources)} sources -> {src}")


if __name__ == "__main__":
    main()

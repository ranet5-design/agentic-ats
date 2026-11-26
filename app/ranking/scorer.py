"""Evidence cross-scorer (the reranking stage) and decomposed, calibrated scores.

Unlike the retrievers, which score the resume and the job independently, this stage reads the job's
requirements and the candidate's parsed document *together*: for every requirement it searches the resume
for evidence, grades where that evidence appears, and keeps the exact span. It is too costly to run on the
whole corpus, so it runs only on the top RERANK_K (50) fused candidates.

Subscores (all in [0, 1]) and documented weights:
  must_have    0.40  mean evidence quality over must-have skills
  nice_to_have 0.10  mean evidence quality over nice-to-have skills
  experience   0.15  min(1, years / required years)
  title_fit    0.20  overlap between the job title's role terms and the candidate's job titles
  semantic     0.15  dense cosine between job and resume (clipped to [0, 1])
Evidence quality: skill shown in experience/projects/summary = 1.0, only in a skills list = 0.6,
only in another section (e.g. a trailing keyword line) = 0.25, absent = 0.
"""
import json
import math
import re
from pathlib import Path

from ..config import ROOT
from ..parsing import skills as sk

MODEL_ID = "evidence-cross-scorer-v1"
CALIBRATOR_ID = "platt-calibrator-v1"
WEIGHTS = {"must_have": 0.40, "nice_to_have": 0.10, "experience": 0.15, "title_fit": 0.20, "semantic": 0.15}
QUALITY = {"experience": 1.0, "projects": 1.0, "summary": 0.9, "skills": 0.6, "header": 0.6, "contact": 0.6}
OTHER_QUALITY = 0.25
GENERIC = {"engineer", "developer", "senior", "junior", "lead", "specialist", "the", "and", "of", "i", "ii", "iii",
           "intern", "associate", "principal", "staff", "head"}
ROLE_SYNONYMS = {"sre": "devops", "site": "devops", "reliability": "devops", "ml": "machine", "fullstack": "full",
                 "full-stack": "full", "js": "javascript", "qa": "qa", "analyst": "analyst", "scientist": "scientist",
                 "ux": "ux", "ui": "ux", "designer": "designer", "frontend": "frontend", "front-end": "frontend",
                 "backend": "backend", "back-end": "backend", "android": "mobile", "ios": "mobile", "mobile": "mobile"}
CALIB_PATH = ROOT / "eval" / "results" / "calibration.json"  # fitted by eval/run_eval.py, versioned with the results


def _role_terms(text):
    toks = re.findall(r"[a-z][a-z\-+#]*", text.lower())
    out = set()
    for t in toks:
        t = ROLE_SYNONYMS.get(t, t)
        if t not in GENERIC and len(t) > 1:
            out.add(t)
    return out


def skill_evidence(parsed, skill_id, text, exclude=()):
    """Best evidence for one canonical skill: (quality, [mentions with snippet]).
    Mentions inside `exclude` spans (lines carrying a prompt injection) never count as evidence."""
    entry = next((s for s in parsed["fields"].get("skills", []) if s["skill"] == skill_id), None)
    if not entry:
        return 0.0, []
    best, ev = 0.0, []
    for m in entry["mentions"]:
        if any(s <= m["start"] < e for s, e in exclude):
            continue
        q = QUALITY.get(m["section"], OTHER_QUALITY)
        ls = text.rfind("\n", 0, m["start"]) + 1
        le = text.find("\n", m["end"])
        le = len(text) if le == -1 else le
        ev.append({"skill": skill_id, "surface": m["surface"], "span": [m["start"], m["end"]],
                   "line_span": [ls, le], "snippet": text[ls:le].strip()[:220], "section": m["section"],
                   "page": m["page"], "quality": q, "kind": m["kind"], "confidence": m["confidence"]})
        best = max(best, q * min(1.0, 0.5 + m["confidence"] / 2))
    ev.sort(key=lambda e: -e["quality"])
    seen, uniq = set(), []
    for e in ev:  # one evidence item per resume line
        if tuple(e["line_span"]) not in seen:
            seen.add(tuple(e["line_span"]))
            uniq.append(e)
    return round(best, 3), uniq[:3]


def score_candidate(job_spec, parsed, dense_cos, exclude=()):
    text = parsed["text"]
    must, nice = job_spec.get("must", []), job_spec.get("nice", [])
    crit, gaps, evidence = {}, [], []
    must_q = []
    for s in must:
        q, ev = skill_evidence(parsed, s, text, exclude)
        must_q.append(q)
        crit[f"must:{s}"] = {"criterion": f"Must have: {sk.display(s)}", "kind": "must", "skill": s, "quality": q,
                             "met": q >= 0.5, "evidence": ev}
        if q < 0.5:
            gaps.append({"criterion": f"Must have: {sk.display(s)}",
                         "detail": "no evidence found" if q == 0 else "only weak evidence (keyword line, no experience)"})
    nice_q = []
    for s in nice:
        q, ev = skill_evidence(parsed, s, text, exclude)
        nice_q.append(q)
        crit[f"nice:{s}"] = {"criterion": f"Nice to have: {sk.display(s)}", "kind": "nice", "skill": s, "quality": q,
                             "met": q >= 0.5, "evidence": ev}
    years = parsed["fields"].get("years_experience", {}).get("value", 0) or 0
    req = job_spec.get("min_years") or 0
    exp_score = 1.0 if req == 0 else min(1.0, years / req)
    exp_ev = [{"span": e["span"], "snippet": e["title_company"] + " | " + e["value"], "page": e["page"],
               "section": "experience", "quality": 1.0, "confidence": e["confidence"]}
              for e in parsed["fields"].get("experience", [])][:4]
    crit["experience"] = {"criterion": f"{req}+ years relevant experience", "kind": "years", "quality": round(exp_score, 3),
                          "met": years >= req, "value": years, "evidence": exp_ev}
    if years < req:
        gaps.append({"criterion": f"{req}+ years experience", "detail": f"{years} years found in dated roles"})
    jt = _role_terms(job_spec.get("title", ""))
    titles = " ".join(e.get("title_company", "") for e in parsed["fields"].get("experience", []))
    head = text.split("\n", 3)[1] if text.count("\n") > 2 else ""
    ct = _role_terms(titles + " " + head)
    title_fit = len(jt & ct) / len(jt) if jt else 0.0
    sub = {
        "must_have": round(sum(must_q) / len(must_q), 4) if must_q else 1.0,
        "nice_to_have": round(sum(nice_q) / len(nice_q), 4) if nice_q else 0.0,
        "experience": round(exp_score, 4),
        "title_fit": round(min(1.0, title_fit), 4),
        "semantic": round(max(0.0, min(1.0, dense_cos)), 4),
    }
    total = round(sum(WEIGHTS[k] * v for k, v in sub.items()), 4)
    for c in crit.values():
        evidence.extend(c["evidence"])
    return {"score": total, "subscores": sub, "weights": WEIGHTS,
            "contributions": {k: round(WEIGHTS[k] * v, 4) for k, v in sub.items()},
            "criteria": list(crit.values()), "gaps": gaps,
            "must_haves_met": sum(q >= 0.5 for q in must_q), "must_haves_total": len(must_q),
            "title_terms": {"job": sorted(jt), "matched": sorted(jt & ct)}}


# ---------------------------------------------------------------- calibration (Platt scaling)
def load_calibration():
    if CALIB_PATH.exists():
        return json.loads(CALIB_PATH.read_text())
    return {"a": 9.0, "b": -5.0, "fitted": False, "note": "default prior, run eval/run_eval.py to fit"}


def calibrate(score, cal=None):
    cal = cal or load_calibration()
    return round(1 / (1 + math.exp(-(cal["a"] * score + cal["b"]))), 4)


def fit_calibration(scores, labels, out=CALIB_PATH):
    """Fit P(relevant | score) by logistic regression on a development split; ranking is unchanged."""
    from sklearn.linear_model import LogisticRegression
    import numpy as np
    X = np.array(scores).reshape(-1, 1)
    y = np.array(labels)
    lr = LogisticRegression(C=100).fit(X, y)
    cal = {"a": float(lr.coef_[0][0]), "b": float(lr.intercept_[0]), "fitted": True, "n": int(len(y))}
    Path(out).write_text(json.dumps(cal, indent=2))
    return cal

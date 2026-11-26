# Agentic ATS — Advanced Agentic Applicant Tracking System

Given a job description, the system finds the right resumes, orders them defensibly, shows the evidence,
and never lets the machine make a consequential call alone.

- **Hybrid retrieval:** BM25 + dense embeddings, fused with reciprocal rank fusion, over a versioned index.
- **Reranking:** an evidence cross-scorer reranks the top 50. The score is split into five subscores with
  documented weights, and it is calibrated.
- **Agents:** seven agents (planner, extractor, retriever, ranker, critic, compliance, explainer) run on an
  explicit state machine with checkpoints, caps and full traces.
- **Evidence:** every claim links to a resume span (page, characters, section), and every item names the
  model ids it used.
- **Model registry:** `GET /api/v1/models` lists version, task, licence, cost and *measured* p95 latency,
  with model cards.
- **Human approval:** rejections, offers and advances need a signed approval from a different hiring manager.
- **Controls:** privacy, audit, retention and bias controls, each demonstrated by tests and the evaluation.
- **Offline:** runs on a laptop with no GPU, no internet and no API key. 300 seeded resumes and 12 jobs are
  included.

## Quick start (clean clone)

```powershell
git clone https://github.com/ranet5-design/agentic-ats.git
cd agentic-ats
pip install -r requirements.txt
python run.py
```

`python run.py` seeds on first start (~2 min, OCR on the scans), then serves the app.

- App: http://127.0.0.1:8000/app/
- API docs (OpenAPI 3.1): http://127.0.0.1:8000/docs

Demo accounts (local test data only — change them for any real use):

| Role | Email | Password |
|---|---|---|
| Recruiter | recruiter@ats.local | Recruiter#2026 |
| Hiring manager (approver) | manager@ats.local | Manager#2026 |
| Admin | admin@ats.local | Admin#2026 |

## Human relevance labelling (two annotators)

Sign in as `rania@ats.local` / `RaniaLabels#2026` (annotator A) or `sadia@ats.local` / `SadiaLabels#2026` (annotator B), open **Labelling**, and grade each (job, resume) pair 3/2/1/0 with the keyboard (`u` undoes). Each annotator sees the pairs in their own random order and never sees the system's scores. When both have finished, run `python eval/run_eval.py`: it exports `eval/labels/human_real_A.tsv` / `human_real_B.tsv`, computes Cohen's kappa and the metrics for the real-posting query set from your labels. Change these passwords for any real use.

## Real job postings

`python data/fetch_real_jobs.py` downloads the 12 public postings listed in `data/jobs_real/sources.json` from the companies' public Greenhouse job boards (the text is the employers' and is cached locally only, never committed). `run.py` does this automatically on first start when the cache is missing.

## Reproduce everything

```powershell
python data/generate_dataset.py   # regenerate the seeded corpus (deterministic, seed 42)
python scripts/reset_store.py     # wipe store/ and ingest the 300 resumes, build index v1
python eval/run_eval.py           # full evaluation -> eval/results/ (summary.json, report.md, charts)
python -m pytest -q tests         # 36 requirement-traced tests
```

Optional:

- `set ANTHROPIC_API_KEY=...` and `pip install anthropic` turns on the hosted rubric judge
  (Claude Haiku 5.5). Without it, the local judge is used.
- `set ATS_DENSE_MODEL=BAAI/bge-m3` with `pip install sentence-transformers` swaps LSA for a
  transformer encoder.

## Repository map

| Path | What |
|---|---|
| `app/parsing/` | Layout-aware PDF/DOCX parser, OCR fallback + spacing repair, skill ontology |
| `app/retrieval/` | BM25, LSA dense encoder, RRF, versioned hybrid index with filters |
| `app/ranking/` | Evidence cross-scorer (subscores, weights, calibration), rubric judge with local fallback |
| `app/agents/orchestrator.py` | Agents, tool registry, state machine, checkpoints, caps, traces |
| `app/main.py` | REST API (auth, roles, rate limit, async contract, approvals, audit, erasure) |
| `app/security.py`, `app/audit.py`, `app/auth.py` | PII redaction, blind text, injection detection, rate limiter, hash-chained audit, tokens/signatures |
| `app/models_registry.py` | Model registry with live latency measurement |
| `web/` | Recruiter UI |
| `data/` | Generator, 300 resumes, 12 jobs, 50-resume parsing golden set, hidden profiles for simulated annotators |
| `eval/` | `run_eval.py`, `make_label_sheet.py`, `results/` |
| `tests/` | Requirement-traced pytest suite |
| `docs/` | Requirements, architecture, threat model, model cards, OpenAPI, demo script, report |

## Key API

| Method | Path | Purpose |
|---|---|---|
| POST | `/api/v1/auth/login` | Get a bearer token |
| GET | `/api/v1/models`, `/api/v1/models/{id}` | Model registry and model card |
| POST | `/api/v1/candidates` | Upload resumes (multipart) |
| DELETE | `/api/v1/candidates/{id}` | Right to erasure |
| POST | `/api/v1/jobs` | Create a job |
| POST | `/api/v1/jobs/{id}/rankings` | Start a ranking → `202` + `Location` (supports `Idempotency-Key`) |
| GET | `/api/v1/runs/{id}` | Poll status and result |
| GET | `/api/v1/runs/{id}/trace` | Agent trace |
| POST | `/api/v1/runs/{id}/resume` | Resume a run from its checkpoint |
| POST | `/api/v1/decisions` | Request a decision |
| POST | `/api/v1/decisions/{id}/review` | Approve or deny (different hiring manager, signed) |
| GET | `/api/v1/audit`, `/api/v1/audit/verify` | Audit log and hash-chain check |
| GET | `/api/v1/eval/latest` | Latest evaluation summary |

## Honest limitations

- **Relevance labels are simulated.** Until the team labels the pool by hand, two simulated annotators
  grade it from the generator's hidden profiles. `eval/make_label_sheet.py` creates the human labelling
  sheets, and `run_eval.py` uses human labels automatically once they exist.
- **The corpus is synthetic.** It is generated to contain the hard cases (paraphrase, narrative resumes,
  scans, two-column layouts, keyword stuffing, injections, sensitive attributes). It is not real
  applicant data.
- **Dense retrieval is weak.** It is LSA by default (offline), and the ablation shows it does not beat
  BM25 on its own.

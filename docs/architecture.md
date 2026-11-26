# Architecture

## Layers

```
 Recruiter UI (web/, vanilla JS)          OpenAPI 3.1 REST API (app/main.py, FastAPI)
        │                                   auth · roles · rate limit · async 202 contract · audit
        ▼
 ┌──────────────────────────── Orchestrator: explicit state machine (app/agents/orchestrator.py) ──────────────────┐
 │ PLAN ─► EXTRACT ─► RETRIEVE ─► RERANK ─► CRITIQUE ─┬─ok─► COMPLIANCE ─► EXPLAIN ─► AWAIT_HUMAN_REVIEW           │
 │                       ▲                            └─retry_retrieval (≤ MAX_ITERATIONS)                        │
 │                       └──────────────────────────────┘                                                         │
 │ Planner · Extractor · Retriever · Ranker · Critic · Compliance · Explainer   (each agent: tool allow-list)    │
 │ checkpoint after every state · step cap 20 · iteration cap 3 · time budget 60 s · tool retries with backoff   │
 └─────────────────────────────────────────────────────────────────────────────────────────────────────────────────┘
        │ tool registry (ToolRegistry: name → fn, allowed agents, model ids)
        ▼
 Retrieval (app/retrieval)            Ranking (app/ranking)                   Ingestion (app/parsing, services.py)
 BM25 (k1 1.5, b .75)                 evidence cross-scorer (top-50 only)     PyMuPDF layout blocks → column order
 LSA dense (TF-IDF→SVD 192d)          subscores × documented weights          RapidOCR fallback + spacing repair
 RRF k=60 · filters · versioned       Platt calibration · rubric judge        provenance spans · skill ontology
        │                                                                     sensitive / injection / hidden text
        ▼
 SQLite (store/ats.sqlite3): users · candidates · jobs · runs (checkpoint, trace, result) · decisions · pipeline ·
 audit (hash chain) · index_versions          store/index/v{n}.pkl immutable index snapshots
```

## Why it is layered this way

Each layer can be measured, swapped and defended on its own.

- **Classic IR does the broad, cheap, reproducible work.** BM25 over 300 resumes takes about 1 ms. It is
  exact on acronyms and rare skills, and there is nothing to train.
- **Dense retrieval covers paraphrase.** A narrative resume that says "orchestrated containers on EKS"
  shares no tokens with "Kubernetes". The dense model is LSA (TF-IDF + truncated SVD), trained on the
  corpus itself. It runs offline in milliseconds with no GPU and no model download. The trade-off: it is
  much weaker than a transformer encoder such as bge-m3. The adapter (`STEncoder`) uses bge-m3
  automatically when `ATS_DENSE_MODEL` is set and sentence-transformers is installed. We kept LSA as the
  default so a clean clone runs on any laptop. The ablation reports honestly that dense alone does not
  beat BM25 on nDCG@10.
- **RRF fuses ranks, not scores.** BM25 scores are unbounded and cosine similarities are not, so we never
  add the two scores together.
- **The reranker spends more compute where it matters.** The evidence cross-scorer reads the job
  requirements and the resume *together*. For each requirement it finds evidence, grades where that
  evidence appears (experience > skills list > trailing keyword line) and keeps the span. It is about
  50× slower per document than BM25 (≈1 ms/doc), which is why it runs only on the fused top-50.
  - We chose a transparent, feature-based cross-scorer over a neural cross-encoder (bge-reranker) for
    three reasons: no GPU or model download, every subscore is explainable, and the evaluation can
    ablate each weight.
  - The cost: it depends on the skill ontology. The failure analysis shows misses when evidence is
    phrased in ways the ontology does not cover.
- **Agents orchestrate tools; they do not replace them.** No agent ranks by prompting. Agents decide
  *what to do next* (for example, the critic asking for a wider retrieval). The state machine, not a
  free-running loop, makes every transition. Each transition is listed in `TRANSITIONS` and checked in
  the tests.

## Agents

| Agent | Responsibility | Tools (allow-list) | Can change the flow? |
|---|---|---|---|
| Planner | Budgeted plan: k values, filters, judge on/off, caps | – | no |
| Extractor | Job description → must / nice / years (+ spans) | extract_job_spec | no |
| Retriever | Hybrid search; on retry widens the query with ontology aliases, doubles k, drops hard filters | hybrid_search, bm25_explain | no |
| Ranker | Loads candidates, dense similarity, cross-score, calibrate | load_candidate, dense_similarity, cross_score | no |
| Critic | Verifies every evidence span, must-have coverage, keyword stuffing, parse confidence | load_candidate | **yes**: `retry_retrieval` if < max(3, k/4) candidates meet all must-haves |
| Compliance | Sensitive attributes, injection (visible + hidden), blind-invariance check | load_candidate, detect_sensitive, detect_injection | no (flags only) |
| Explainer | Per-criterion evidence, gaps, model ids, adjacent-rank comparison, rubric judge, recommendation | load_candidate, bm25_explain, rubric_judge | no |

An agent calling a tool outside its allow-list raises `PermissionError` (least privilege).

## Checkpoints, caps and traces

- After every completed state, `runs.checkpoint_json` stores `{state, ctx}`. `execute(run_id)` on a
  failed run reloads that checkpoint and continues; completed states are not redone. This is tested by
  crashing a run at RERANK.
- Caps: `MAX_STEPS=20`, `MAX_ITERATIONS=3`, `RUN_TIME_BUDGET_S=60`, `TOOL_RETRIES=2` (exponential
  backoff). Exceeding a cap raises `CapExceeded`, marks the run failed and is traced.
- The trace stores each step's state, agent, outcome, next state, summary, latency and iteration, plus
  every tool call (tool, agent, ms, ok, attempt, model ids). It is served at `/api/v1/runs/{id}/trace`
  and shown in the UI.

## Score

`score = 0.40·must_have + 0.10·nice_to_have + 0.15·experience + 0.20·title_fit + 0.15·semantic`

The weights are documented in `app/ranking/scorer.py`. The evaluation's weight ablation removes each
subscore in turn: must-have and experience matter most, while title_fit and semantic contribute little
on this corpus.

The calibrated probability `σ(a·score + b)` is fitted by Platt scaling on jobs J01–J04 and reported on
J05–J12 (ECE, Brier). Calibration never changes the order.

## Human in the loop

The system only *recommends*: advance_to_interview / consider / manual_review / not_a_strong_match.

- `reject`, `offer`, `advance` and `withdraw_offer` create a **pending** decision.
- Only a hiring manager or admin who is **not the requester** can approve it (four-eyes rule).
- On approval, an HMAC-SHA256 signature binds the approver to the exact decision content. Only then
  does the pipeline stage change.
- Non-consequential actions (shortlist, hold, note) apply immediately and are still audited.

## UI

Screens:

- Login
- Jobs (create + run)
- Shortlist (decomposed score bars, flags, recommendation)
- Explanation drawer (score table, evidence spans with "show on page", gaps, model ids, judge, why
  rank N beats N+1, decision form, highlighted resume)
- Agent trace (steps, tool calls, state machine, tool registry)
- Candidates (drag-and-drop upload, search) and Candidate detail (fields with provenance, normalised
  skills, privacy flags, blinded text, erasure)
- Approvals queue
- Audit log with chain verification
- Model registry and model cards
- Evaluation dashboard

Every screen has loading, empty and error states; errors include the request id.

Accessibility:

- skip link;
- visible focus ring;
- `j`/`k`/arrows/Enter/Esc on the shortlist and `/` for search;
- focus trap and Escape in the drawer;
- ARIA live regions for status;
- all interactive elements are buttons or links;
- the blind-review toggle hides names everywhere.

## Technology choices

| Need | Choice | Why / trade-off |
|---|---|---|
| API | FastAPI | OpenAPI 3.1 generated from the code; typed request models |
| Storage | SQLite (WAL) | Zero setup for a clean-clone demo; a single writer is enough for one team. Postgres is the upgrade path. |
| PDF | PyMuPDF | Text blocks with bboxes, font size and colour (needed for layout order and hidden-text detection); fast |
| OCR | RapidOCR (PP-OCRv4, ONNX) | Pip-installable and offline, no Tesseract binary needed; drops spaces, which we repair with a unigram segmenter |
| Dense | LSA by default, bge-m3 optional | Offline and CPU-only vs. quality (see above) |
| Rerank | Evidence cross-scorer | Explainable and ablatable vs. ontology-dependent |
| LLM | Claude Haiku 5.5 (optional judge) | Low cost (~$1.9 per 1,000 rankings if enabled); never the scorer; quotes verified against the resume |
| UI | Vanilla JS | No build step; strict CSP (`script-src 'self'`) |

# Definition and requirements

## Scope

**In scope.** An applicant tracking system for one hiring team that turns a job description and a pile of
resumes (PDF, DOCX, scanned PDF) into a ranked, explained shortlist. It includes:

- layout-aware parsing with provenance;
- hybrid retrieval (BM25 + dense, fused with RRF);
- evidence-based reranking with a decomposed, calibrated score;
- a seven-agent workflow on an explicit state machine;
- a model registry API and model cards;
- human approval for every consequential decision;
- privacy, audit, retention and bias controls;
- a recruiter web UI;
- an offline evaluation with pooled relevance judgements.

**Out of scope.** Job-board posting, candidate self-service portal, email/calendar integration,
interview scheduling, multi-tenant organisations, payroll/HR onboarding, non-English resumes.

**Users.**

- Recruiter: uploads resumes, creates jobs, runs rankings, requests decisions.
- Hiring manager: also approves or denies consequential decisions and erases data.
- Administrator: users, index, retention, audit.

**Success criteria.**

- hybrid+rerank beats BM25 by ≥10% nDCG@10, with a significant test;
- p95 ranking ≤ 3 s on the 300-resume demo corpus;
- ≤ $5 per 1,000 rankings;
- no adverse action without a signed human approval;
- erasure demonstrably removes a candidate everywhere.

## Functional requirements (21)

| ID | Requirement | Verified by |
|---|---|---|
| FR-01 | Parse PDF, DOCX and scanned (image-only) PDF resumes; OCR fallback when a page has no text layer | `test_FR01_parse_pdf_docx_scan[pdf/docx/scan]`, parsing eval |
| FR-02 | Every extracted field stores value, character span, page, bbox, method and confidence | `test_FR02_fields_carry_provenance_and_confidence` |
| FR-03 | Normalise skills to a canonical ontology (aliases, acronyms, activity phrases) | `test_FR03_skill_normalisation_aliases_and_implied` |
| FR-04 | Detect hidden text (white / <3pt) and prompt-injection patterns at ingestion | `test_FR04_hidden_text_and_injection_detected_at_ingest` |
| FR-05 | Create a job and extract must-haves, nice-to-haves and minimum years from its description | `test_FR05_job_extraction_must_nice_years` |
| FR-06 | Lexical retrieval with BM25 | `test_FR06_bm25_ranks_exact_term_match_first` |
| FR-07 | Dense (embedding) retrieval | `test_FR07_dense_retrieval_returns_semantic_neighbours` |
| FR-08 | Fuse lexical and dense rankings with reciprocal rank fusion | `test_FR08_rrf_combines_ranks_not_scores` |
| FR-09 | Structured filters (min years, required skills, formats) applied before fusion | `test_FR09_filters_apply_before_fusion` |
| FR-10 | Versioned, immutable index; each run records the version it used | `test_FR10_index_is_versioned` |
| FR-11 | Rerank only the top-K (50) with a stronger scorer; score decomposed into subscores × documented weights; calibrated probability | `test_FR11_rerank_only_topk_with_decomposed_score` |
| FR-12 | At least four agents coordinated by an explicit state machine (7 agents, 7 states) | `test_FR12_state_machine_with_at_least_four_agents` |
| FR-13 | Checkpoint after every state; a failed run resumes from the last checkpoint without redoing completed states | `test_FR13_checkpoint_and_resume_after_crash` |
| FR-14 | Iteration cap, step cap and time budget | `test_FR14_iteration_and_step_caps` |
| FR-15 | Complete traces: every step, tool call, model id, latency and outcome | `test_FR15_trace_records_tool_calls_models_and_latency` |
| FR-16 | Every explanation claim links to a verifiable resume span; every item names the model ids used | `test_FR16_every_evidence_span_matches_resume_and_items_name_models` |
| FR-17 | Model registry API (`/api/v1/models`) with version, task, cost and latency; model cards; async ranking contract (202 + Location + idempotency) | `test_FR17_model_registry_api_lists_every_model_used`, `test_FR17b_async_ranking_contract` |
| FR-18 | Reject/offer/advance require approval by a different authenticated hiring manager, signed; the system never takes an adverse action itself | `test_FR18_consequential_actions_need_another_humans_signed_approval`, `test_FR18b_system_never_rejects_automatically` |
| FR-19 | Right to erasure: file, parsed data, index entries and stored run copies removed; PII-free tombstone kept; retention purge erases uploads older than the retention window | `test_FR19_erasure_removes_data_index_and_run_copies`, `test_FR19c_retention_purge_erases_expired_uploads_only`, eval deletion test |
| FR-20 | Append-only, hash-chained audit log with tamper verification | `test_FR20_audit_chain_detects_tampering` |
| FR-21 | Two annotators label pooled (job, resume) pairs independently in the app, blind to system scores, each in their own random order; labels feed the evaluation | `test_FR21_human_relevance_labelling_two_blind_annotators` |

## Non-functional requirements (10)

| ID | Requirement | Target | Verified by |
|---|---|---|---|
| NFR-01 | Security: authentication on every API call except health/models/eval; role-based authorisation | 401/403 enforced | `test_NFR01_authentication_and_roles` |
| NFR-02 | Abuse resistance: rate limiting per user / IP and login throttling | token bucket 120/min | `test_NFR02_rate_limiter_blocks_bursts` |
| NFR-03 | Performance: full agentic ranking run | p95 ≤ 3 s on 300 resumes | `test_NFR03_ranking_latency_budget`, eval Q4 |
| NFR-04 | Availability offline: runs with no network; hosted LLM optional with local fallback | 0 network calls by default | `test_NFR04_offline_llm_judge_falls_back_locally` |
| NFR-05 | Privacy: PII (email, phone, national id) redacted from audit logs and LLM prompts | no raw PII in logs | `test_NFR05_pii_redacted_from_audit_log` |
| NFR-06 | Safety: injected instructions cannot raise a score | Δscore ≤ 0 | `test_NFR06_injection_cannot_raise_score`, eval injection suite |
| NFR-07 | Fairness: identity and protected attributes masked before retrieval/scoring, offsets preserved | 0 leaks | `test_NFR07_blind_text_masks_identity_and_sensitive_attributes`, eval blind invariance |
| NFR-08 | Reproducibility: deterministic rankings and evaluation (fixed seeds) | identical output | `test_NFR08_rankings_are_deterministic`, `python eval/run_eval.py` |
| NFR-09 | Interoperability: OpenAPI 3.1 contract published | `openapi: 3.1.x` | `test_NFR09_openapi_3_1_contract`, `docs/openapi.json` |
| NFR-10 | Robustness: uploads validated by extension, magic bytes and size (8 MB) | bad files rejected | `test_NFR10_upload_validation_rejects_bad_files` |

Usability and accessibility (rubric criterion 7) are checked manually against the list in
`docs/architecture.md` §UI: skip link, keyboard shortcuts, focus trap in the drawer, ARIA live
regions, and empty/error states on every screen.

Run all tests with `python -m pytest -q tests` (36 tests).

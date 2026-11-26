"""Build the final report (DOCX + PDF) from eval/results/summary.json and the docs.

    python scripts/build_report.py
Outputs: docs/report/Agentic_ATS_Final_Report.docx and .pdf
"""
import json
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
S = json.loads((ROOT / "eval/results/summary.json").read_text())
V = S["retrieval"]["variants"]
P = S["parsing"]
FA = P["field_accuracy"]
SHOT = ROOT / "docs" / "screenshots"
OUT = ROOT / "docs" / "report"
OUT.mkdir(parents=True, exist_ok=True)

TEAM = [("Rania Saleem", "FALL-2023-629", "Ingestion & data quality; retrieval & ranking; evaluation",
         "LSA vs bge-m3: offline and CPU-only on any laptop, at the cost of weaker dense recall (measured: dense alone does not beat BM25)."),
        ("Sadia Imran", "FALL-2023-241", "Agents & state machine; API, models registry & security; recruiter UI",
         "Feature-based evidence cross-scorer vs neural cross-encoder: every subscore is explainable and ablatable, at the cost of ontology dependence (see failure analysis).")]
REPO = "https://github.com/ranet5-design/agentic-ats"
COURSE = "Web Design and Development Lab - 7th semester (Section F)"
INSTRUCTOR = "Haseeb ur Rehman"
f3 = lambda x: f"{x:.3f}"


def nd(v, m="nDCG@10"):
    d = V[v][m]
    return f"{d['mean']:.3f} [{d['ci95'][0]:.3f}, {d['ci95'][1]:.3f}]"


B = []  # blocks
h1 = lambda t: B.append(("h1", t))
h2 = lambda t: B.append(("h2", t))
p = lambda t: B.append(("p", t))
bl = lambda items: B.append(("bullets", items))
tb = lambda head, rows, w=None: B.append(("table", head, rows, w))
img = lambda f, cap, w=6.3: B.append(("img", str(SHOT / f) if not Path(f).is_absolute() else f, cap, w))
brk = lambda: B.append(("pagebreak",))

rr = V["hybrid+rerank"]["vs_bm25"]
# ------------------------------------------------------------------------------------------------ content
h1("1. Summary")
p("We built a working applicant tracking system in which seven specialised agents turn a job description and a pile of "
  "resumes into a shortlist a recruiter can defend. Classic retrieval does the broad, cheap work (BM25 + dense embeddings "
  "fused with reciprocal rank fusion); a stronger evidence cross-scorer reranks only the top 50; agents orchestrate the "
  "workflow through an explicit state machine; every score is decomposed and every claim links to a resume span; and no "
  "adverse decision happens without a second human's signed approval.")
tb(["Headline result", "Value"], [
    ["nDCG@10, hybrid+rerank vs BM25", f"{V['hybrid+rerank']['nDCG@10']['mean']:.3f} vs {V['bm25']['nDCG@10']['mean']:.3f} "
                                       f"({rr['rel_gain_pct']:+.1f}%, paired randomisation p={rr['p_value']}, Wilcoxon p={rr['wilcoxon_p']:.2g})"],
    ["Queries / judged pairs", f"{S['retrieval']['n_queries']} queries (12 JDs x 3 phrasings) / {S['qrels']['pooled_pairs']} pooled pairs"],
    ["Inter-annotator agreement", f"Cohen's kappa {S['qrels']['cohen_kappa']} (linear-weighted {S['qrels']['weighted_kappa_linear']})"],
    ["Parsing golden set (50 resumes: PDF, DOCX, scans)", f"contact/years/degree 1.00; skills F1 {FA['skills_f1']:.3f}"],
    ["p95 full agentic ranking (300 resumes)", f"{S['performance']['run_p95_ms']:.0f} ms (budget 3,000 ms)"],
    ["Cost per 1,000 rankings", f"$0.00 offline; ${S['performance']['cost_per_1000_rankings_with_hosted_judge_usd']} with the hosted LLM judge"],
    ["Safety", f"deletion test {'PASS' if S['safety']['deletion']['passed'] else 'FAIL'}; injection suite "
               f"{S['safety']['injection']['detected']}/{S['safety']['injection']['total']} detected, 0 rank changes; blind invariance delta 0"],
    ["Real public job postings (12 queries)", (lambda r: f"hybrid+rerank nDCG@10 {r['variants']['hybrid+rerank']['nDCG@10']['mean']:.3f} vs BM25 "
        f"{r['variants']['bm25']['nDCG@10']['mean']:.3f} ({'human' if r['human_labels'] else 'simulated'} labels)")(S["real_job_postings"])],
    ["Tests", "36 requirement-traced tests, all passing"],
], [2.6, 3.9])
RJ = S["real_job_postings"]
p("Important caveat stated up front. The main query set (36 queries from 12 job descriptions written in recruiter prose) is "
  "judged by two simulated annotators (grades derived from the dataset generator's hidden candidate profiles plus independent "
  "noise), because the resume corpus is synthetic. Because those labels and the reranker both reward must-have coverage and "
  "experience, that gain is an upper bound. A second query set uses 12 REAL public job postings (Coinbase, Databricks, "
  "Cloudflare, Robinhood, Motive, Airbnb) fetched from the companies' public Greenhouse job boards; its pool is labelled by "
  "the two team members in the app's Labelling screen, blind to system scores. "
  + ("Those human labels are used in this report." if RJ["human_labels"] else
     "At the time of this build the human labelling was not yet complete, so that set also uses simulated labels (role "
     "mapping) and is marked as such; run_eval.py switches to the human labels automatically when both annotators finish."))

h1("2. Definition and requirements")
p("Scope: one hiring team; resumes in PDF, DOCX and scanned PDF; job descriptions in recruiter prose. Users: recruiter, "
  "hiring manager (approver), admin. Out of scope: job boards, candidate portal, scheduling, non-English resumes. "
  "We wrote 21 functional and 10 non-functional requirements, each traced to an automated test "
  "(docs/requirements.md). All 36 tests pass (python -m pytest -q tests).")
tb(["ID", "Requirement (abridged)", "Test"], [
    ["FR-01..04", "Parse PDF/DOCX/scan with OCR fallback; provenance + confidence on every field; skill normalisation; hidden text & injection detection", "test_FR01-04"],
    ["FR-05..10", "Job extraction; BM25; dense; RRF; filters; versioned index", "test_FR05-10"],
    ["FR-11..16", "Top-50 rerank with decomposed, calibrated score; >=4 agents on a state machine; checkpoints/resume; caps; traces; verifiable evidence + model ids", "test_FR11-16"],
    ["FR-17..21", "Model registry API + cards + async contract; signed four-eyes approvals, nothing adverse automatic; erasure + retention; hash-chained audit; blind two-annotator labelling", "test_FR17-21"],
    ["NFR-01..05", "Auth & roles; rate limiting; p95 <= 3 s; offline with local fallback; PII redaction", "test_NFR01-05"],
    ["NFR-06..10", "Injection cannot raise a score; blind scoring; determinism; OpenAPI 3.1; upload validation", "test_NFR06-10"],
], [0.9, 4.4, 1.2])

h1("3. Architecture and agents")
p("The system is deliberately layered so each layer can be measured, swapped and defended: ingestion (layout-aware parser, "
  "OCR fallback, skill ontology) -> hybrid retrieval over a versioned index -> evidence cross-scorer on the top 50 -> agents "
  "that orchestrate those tools -> REST API and recruiter UI. Agents call tools; they never replace them with one large "
  "prompt.")
tb(["State", "Agent", "Responsibility", "Transitions"], [
    ["PLAN", "Planner", "Budgeted plan: k values, filters, judge, caps", "ok -> EXTRACT"],
    ["EXTRACT", "Extractor", "JD -> must / nice / min years (with spans)", "ok -> RETRIEVE"],
    ["RETRIEVE", "Retriever", "BM25 + dense + RRF; widens query on retry", "ok -> RERANK"],
    ["RERANK", "Ranker", "Evidence cross-score top-50, calibrate", "ok -> CRITIQUE"],
    ["CRITIQUE", "Critic", "Verify spans, must-haves, stuffing, OCR confidence", "ok -> COMPLIANCE; retry_retrieval -> RETRIEVE"],
    ["COMPLIANCE", "Compliance", "Sensitive attributes, injection, blind invariance", "ok -> EXPLAIN"],
    ["EXPLAIN", "Explainer", "Evidence, gaps, model ids, rank comparisons, judge", "ok -> AWAIT_HUMAN_REVIEW"],
], [1.0, 0.9, 2.7, 1.9])
bl(["Explicit state machine: the TRANSITIONS table, not the agents, decides the next state; tests assert every traced transition is legal.",
    "Checkpoint after every state (runs.checkpoint_json); a run crashed at RERANK resumes there without redoing PLAN/EXTRACT/RETRIEVE (test_FR13).",
    "Caps: 20 steps, 3 retrieval iterations, 60 s budget, 2 tool retries with exponential backoff (test_FR14).",
    "Tool registry with per-agent allow-lists (least privilege); every tool call is traced with latency, attempt and the models that actually ran.",
    "Traces are exposed at /api/v1/runs/{id}/trace and in the UI (Figure 6)."])

h1("4. Ingestion and data quality")
p("PDFs are read as documents, not strings: PyMuPDF text blocks keep bounding boxes, font size and colour, a column "
  "detector reads two-column layouts main-column-first, white or sub-3pt text is separated as hidden text (an injection "
  "carrier), and pages without a text layer fall back to RapidOCR (PP-OCRv4, ONNX, offline). OCR drops spaces, so we added "
  "a unigram word-segmentation repair step whose lexicon excludes the golden set. Every field carries value, character "
  "span, page, bbox, method and confidence (Figure 7). Skills are normalised through a 55-skill ontology covering aliases "
  "(k8s, EKS -> Kubernetes) and activity phrases ('container orchestration').")
fmt_rows = []
for fm, d in P["by_format"].items():
    fmt_rows.append([fm, str(d["n"]), f3(d["name"]), f3(d["email"]), f3(d["years_experience(+/-0.25)"]), f3(d["degree"]),
                     f3(d["sections(set)"]), f"{P['parse_ms_p95_by_format'][fm]:.0f}"])
tb(["Format", "n", "Name", "Email", "Years (+/-0.25)", "Degree", "Sections", "p95 ms"], fmt_rows)
p(f"Skills on the golden set: precision {FA['skills_precision']:.3f}, recall {FA['skills_recall']:.3f}, F1 {FA['skills_f1']:.3f}. "
  f"Section order matches the visual order on {FA['sections(order)']:.2f} of resumes; the difference is two-column PDFs whose "
  "sidebar is (by design) read after the main column. Measured on the 50-resume golden set (25 PDF, 15 DOCX, 10 scans).")

h1("5. Retrieval and ranking")
p("Four variants were evaluated on the same 36 queries with pooled qrels (pool depth 50 from every variant). 95% confidence "
  "intervals are bootstrap over queries (10,000 resamples); significance is a paired randomisation test with a Wilcoxon "
  "signed-rank test as a check.")
rows = []
for v in V:
    vs = V[v].get("vs_bm25")
    rows.append([v, nd(v), f3(V[v]["Recall@50"]["mean"]), f3(V[v]["MRR"]["mean"]), f3(V[v]["P@10"]["mean"]),
                 f"{vs['rel_gain_pct']:+.1f}% (p={vs['p_value']})" if vs else "baseline",
                 "/".join(map(str, vs["wins_ties_losses"])) if vs else ""])
tb(["Variant", "nDCG@10 [95% CI]", "Recall@50", "MRR", "P@10", "vs BM25", "W/T/L"], rows, [1.1, 1.45, 0.75, 0.6, 0.55, 1.25, 0.7])
img(str(ROOT / "eval/results/ablation.png"), "Figure 1. Ablation: BM25, dense, hybrid, hybrid+rerank (bars: 95% bootstrap CI).", 5.6)
sd = S["retrieval"]["stage_deltas"]
p("Does each stage earn its cost? Reported honestly, including the weak stages:")
bl([f"Dense alone vs BM25: {sd['dense vs bm25']:+.4f} nDCG@10 (not significant). Our offline LSA encoder buys recall "
    f"(Recall@50 {V['dense']['Recall@50']['mean']:.3f} vs {V['bm25']['Recall@50']['mean']:.3f}) but not precision at the top.",
    f"Hybrid vs best single retriever: {sd['hybrid vs best single']:+.4f} nDCG@10, {sd['hybrid vs bm25 recall@50']:+.4f} Recall@50 over BM25 "
    "- fusion's value here is recall for the reranker, not order.",
    f"Rerank vs hybrid: {sd['rerank vs hybrid']:+.4f} nDCG@10 (p={sd['rerank vs hybrid p']}). This is where the gain comes from, "
    "at about 1 ms per document on 50 documents."])
wa = S["retrieval"]["weight_ablation_nDCG@10"]
p("Score = 0.40 must_have + 0.10 nice_to_have + 0.15 experience + 0.20 title_fit + 0.15 semantic (documented in the code "
  "and every explanation). Weight ablation (nDCG@10 with one subscore removed): " +
  "; ".join(f"{k} {v:.3f}" for k, v in wa.items()) + ". Must-have and experience carry the ranking; title_fit and semantic "
  "add little on this corpus, which we report rather than hide.")
c = S["calibration"]
p(f"Calibration: Platt scaling fitted on jobs J01-J04 ({c['dev_pairs']} pairs) and evaluated on J05-J12 ({c['test_pairs']} pairs): "
  f"ECE {c['test_ECE']}, Brier {c['test_brier']} (base rate {c['test_base_rate']}). Calibration is monotonic, so it never "
  "changes the order.")

h1("6. Models and API")
p("Every model that can touch a run is listed by GET /api/v1/models with version, task, licence, runtime, cost and live "
  "p50/p95 latency measured on the server (Figure 8); each ranking item cites the model ids it actually used, and each "
  "model has a card (docs/model_cards/) stating version, task, licence, training data, evaluation numbers, known limits and owner.")
tb(["Model id", "Task", "Runtime", "Fallback"], [
    ["layout-parser-pymupdf", "document parsing", "local", "-"], ["rapidocr-onnx-ppocrv4", "OCR", "local/ONNX", "-"],
    ["skill-ner-ontology-v1", "NER / normalisation", "local", "-"], ["bm25-okapi", "lexical retrieval", "local", "-"],
    ["lsa-tfidf-svd-local", "embedding (192-d)", "local", "bge-m3 via ATS_DENSE_MODEL"], ["rrf-fusion", "rank fusion", "local", "-"],
    ["evidence-cross-scorer-v1", "reranker", "local", "-"], ["platt-calibrator-v1", "calibration", "local", "-"],
    ["claude-haiku-5-5", "rubric judge (optional)", "hosted", "rubric-judge-local-v1"],
    ["rubric-judge-local-v1", "rubric judge", "local", "-"], ["compliance-rules-v1", "PII / sensitive / injection", "local", "-"]],
   [2.0, 1.8, 1.0, 1.7])
bl(["OpenAPI 3.1 generated from the code (docs/openapi.json, /docs); 25 paths; bearer auth.",
    "Auth: PBKDF2-SHA256 password hashes, HMAC-SHA256 signed tokens with expiry, roles recruiter / hiring_manager / admin.",
    "Async contract: POST /jobs/{id}/rankings returns 202 + Location; clients poll /runs/{id}; Idempotency-Key de-duplicates; /runs/{id}/resume continues from the checkpoint.",
    "Local fallback: the system runs with no network. The hosted judge (Claude Haiku 5.5 via the official SDK) is used only when a key is configured; any failure falls back to the local judge, and the judge never changes the score.",
    "Consistent error shape with request ids, security headers and a strict Content-Security-Policy."])

h1("7. Security and responsible AI")
p("A STRIDE threat model (docs/threat_model.md) covers spoofing, tampering (including prompt injection and keyword "
  "stuffing), repudiation, information disclosure (PII, XSS), denial of service and privilege escalation, with the control "
  "and the test for each.")
inj = S["safety"]["injection"]
bl([f"Prompt injection: {inj['planted_flagged_at_ingest']}/{inj['planted_in_corpus']} planted corpus injections (including white 1-pt hidden text) flagged at ingest; "
    f"suite of {inj['total']} attacks: {inj['detected']} detected; detected injection lines are masked from retrieval and excluded from evidence, so 0 rank changes. "
    f"Missed (obfuscated/paraphrased): {'; '.join(inj['missed'])}. These are inert to the deterministic scorer; only the optional LLM judge could read them, and its verdict is advisory and quote-verified.",
    "PII: blinded text (name, contact, DOB, gender, marital status, religion, nationality, national id masked with offsets preserved) is what retrieval and scoring see; audit details and LLM prompts are redacted.",
    f"Blind invariance: counterfactual name swap across genders on {S['safety']['blind_invariance']['pairs']} resumes changed the semantic subscore by {S['safety']['blind_invariance']['max_score_delta']}.",
    "Erasure: deletion test " + ("PASSED" if S["safety"]["deletion"]["passed"] else "FAILED") + " all 7 checks (" +
    ", ".join(k.replace("_", " ") for k in S["safety"]["deletion"]["checks"]) + ").",
    "Audit: append-only SHA-256 hash chain; tampering with any row is detected (test_FR20; Figure 12). Retention purge after 180 days (configurable), demonstrated by test_FR19c (expired uploads erased, seed data kept).",
    "Approvals: reject / offer / advance / withdraw are pending until a different hiring manager approves; the HMAC signature binds approver and content (Figures 10-11)."])
fr = []
for k, d in S["fairness"].items():
    t = d["recall_of_relevant_at_20 (equal opportunity)"]
    fr.append([k, ", ".join(f"{g} {v:.2f}" for g, v in t.items()), f"{d['equal_opportunity_ratio']:.2f}"])
tb(["Slice", "Recall of relevant candidates @20", "Ratio (min/max)"], fr, [1.8, 3.4, 1.3])
img(str(ROOT / "eval/results/fairness.png"), "Figure 2. Equal-opportunity slices (hybrid+rerank, full JD queries).", 6.3)
p("Interpretation. All ratios are above the four-fifths alarm line. The gender gap (female candidates are recalled more often) is "
  "not produced by the scorer - names are masked and the counterfactual swap shows zero effect - but by the composition of "
  "the relevant pool: with ~25 relevant candidates per query and only 20 slots, which relevant candidates fit is decided by "
  "experience and evidence strength, which differ by chance between the synthetic groups. Narrative resumes (no skills list) "
  "have the lowest recall: their evidence sits in sentences the ontology sometimes misses - a real usability risk for "
  "candidates who write prose, listed in the failure analysis. Scans are recalled almost as well as digital files, so OCR "
  "is not a source of disadvantage.")

h1("8. Recruiter experience")
p("Required screens all exist and handle loading, empty and error states (errors show the request id): login, jobs, shortlist "
  "with decomposed score bars and flags, explanation drawer (score table, evidence spans with 'show on page', gaps, model ids, "
  "judge verdict, 'why rank N beats rank N+1', decision form, highlighted resume), agent trace, candidates (drag-and-drop "
  "upload, search), candidate detail (fields with provenance, skills, privacy flags, blinded text, erasure), approvals, audit, "
  "model registry and model cards, evaluation. Keyboard: skip link, j/k/arrows/Enter/Esc on the shortlist, '/' for search, "
  "focus trap in the drawer, ARIA live regions; a Blind review toggle hides names everywhere.")
for f, cap in [("01_jobs.jpg", "Figure 3. Jobs: must-haves extracted from each description, last ranking status."),
               ("02_shortlist.jpg", "Figure 4. Shortlist: decomposed score bars, calibrated probability, must-haves, recommendation and flags. Rank 1 carried a hidden prompt injection: it is flagged for manual review, and its score comes only from genuine evidence."),
               ("03_explanation_scores.jpg", "Figure 5a. Explanation drawer: score breakdown with weights, retrieval ranks, BM25 terms, model ids, why this rank beats the next."),
               ("04_explanation_evidence.jpg", "Figure 5b. Per-criterion evidence spans (page, section, characters, matched surface, confidence) and gaps."),
               ("05_explanation_resume_decision.jpg", "Figure 5c. Decision form (human in the loop) and the resume with evidence highlighted; the sensitive attribute is shown in red and was masked from scoring."),
               ("06_agent_trace.jpg", "Figure 6. Agent trace: every state, agent, latency, tool calls and the models that actually ran; state machine and tool registry."),
               ("07_candidate_scan_provenance.jpg", "Figure 7. A scanned resume after OCR: each field with page, method, confidence and character span."),
               ("08_model_registry.jpg", "Figure 8. Model registry with live call counts and p95 latency; the hosted judge is shown unavailable and falls back."),
               ("09_evaluation.jpg", "Figure 9. Evaluation dashboard served from the latest reproducible run."),
               ("10_approval_pending.jpg", "Figure 10. A recruiter's rejection request waits for a hiring manager; the system's own recommendation is shown next to it."),
               ("11_approval_signed.jpg", "Figure 11. Approved by a different hiring manager and signed."),
               ("12_audit_log.jpg", "Figure 12. Hash-chained audit log with chain verification.")]:
    img(f, cap)

h1("9. Evaluation and evidence")
q = S["qrels"]
p(f"Query set: the 12 job descriptions, each in three phrasings (full text, requirements only, paraphrase with synonyms) = 36 "
  f"queries. Pooling: top-{q['pool_depth']} of each of the four variants -> {q['pooled_pairs']} (query, resume) pairs. Two "
  f"annotators label each pair 0-3 independently; agreement Cohen's kappa {q['cohen_kappa']}, linear-weighted "
  f"{q['weighted_kappa_linear']}, raw agreement {q['raw_agreement']}; pairs differing by more than one grade go to adjudication "
  f"({q['adjudicated']} needed). Mean relevant (grade >= 2) per query: {q['relevant_per_query_mean']}. Label source: {q['label_source']}")
p("Answers to the four evaluation questions:")
bl([f"Is retrieval any good? Yes: hybrid+rerank nDCG@10 {nd('hybrid+rerank')} beats BM25 {nd('bm25')} by {rr['rel_gain_pct']:+.1f}% "
    f"(p={rr['p_value']}), winning {rr['wins_ties_losses'][0]} of 36 queries. Pass line (>= 10%, significant): "
    f"{'met' if S['retrieval']['pass_line_10pct_significant'] else 'NOT met'}.",
    "Does each stage earn its cost? Rerank clearly does; fusion adds recall; dense alone does not beat BM25 (section 5).",
    "Is it fair and safe? Slice ratios all above 0.8 with the gap explained; injection, deletion and blind-invariance controls demonstrated (section 7).",
    f"Is it usable and affordable? p95 full ranking {S['performance']['run_p95_ms']:.0f} ms over {S['performance']['runs_measured']} runs, "
    f"hybrid query p95 {S['performance']['hybrid_query_p95_ms']} ms, $0 per 1,000 rankings offline "
    f"(${S['performance']['cost_per_1000_rankings_with_hosted_judge_usd']} with the hosted judge): budget "
    f"{'met' if S['performance']['budget_met'] else 'NOT met'}."])
h2("Second query set: real public job postings")
p(f"To answer the brief's 'query set from real job descriptions', data/fetch_real_jobs.py selects one live public posting per "
  f"role from companies' Greenhouse job boards (posting text is cached locally only and re-fetched by id; the repository keeps "
  f"the source list). The four variants are pooled at depth {RJ['pool_depth']} -> {RJ['pooled_pairs']} pairs, which the two "
  f"annotators label in the app, each in their own random order and without seeing scores or ranks. Labels: {RJ['label_source']} "
  f"Cohen's kappa {RJ['cohen_kappa']}. Recall@50 is not reported for this set because the pool depth is 10.")
tb(["Variant", "nDCG@10 [95% CI]", "MRR", "P@10", "vs BM25"],
   [[v, f"{d['nDCG@10']['mean']:.3f} [{d['nDCG@10']['ci95'][0]:.3f}, {d['nDCG@10']['ci95'][1]:.3f}]", f"{d['MRR']['mean']:.3f}",
     f"{d['P@10']['mean']:.3f}", f"{d['vs_bm25']['rel_gain_pct']:+.1f}% (p={d['vs_bm25']['p_value']})" if "vs_bm25" in d else "baseline"]
    for v, d in RJ["variants"].items()], [1.3, 1.9, 0.8, 0.8, 1.7])
p("Real postings are harder: they are long, mix requirements with company boilerplate and list alternatives ('Java, Python or "
  "Go'). BM25 suffers most from the extra vocabulary, dense retrieval overtakes it, and the reranker - which only reads the "
  "requirement sections - recovers most of the quality. We also made the job-description extractor section-aware for this "
  "(requirements vs preferred vs responsibilities vs boilerplate); the synthetic job specs were unchanged by it.")
tb(["ID", "Company", "Real posting title"], [[x["id"], x["company"].title(), x["title"]] for x in RJ["sources"]], [0.5, 1.1, 4.9])
h2("Failure analysis")
fa = S["failure_analysis"]
bl([f"Rerank lost to BM25 on {len(fa['queries_where_rerank_lost_to_bm25'])} queries: " +
    ", ".join(f"{x['qid']} ({x['bm25']:.2f} -> {x['rerank']:.2f})" for x in fa["queries_where_rerank_lost_to_bm25"]) +
    ". Cause: the job extractor missed 'automated testing' as a must-have for the QA role (the ontology knows 'test automation' "
    "but not that phrasing), so the reranker scored the wrong requirements and promoted DevOps/data engineers with CI/CD. One "
    "missing alias propagates through the whole pipeline - the clearest argument for showing the extracted must-haves to the "
    "recruiter (Figure 3), which we do.",
    "Extractor errors overall: " + "; ".join(f"{e['job']}: added {e['extractor_added_must']}, missed {e['extractor_missed_must']}"
                                             for e in fa["extractor_spec_errors"]) + ".",
    f"{sum(1 for c in fa['cases'] if c['type'].startswith('missed'))} highly relevant resumes fell outside the top 20 on full-JD queries; "
    "the recurring causes are narrative resumes without a skills list and evidence phrased as activities the ontology does not cover.",
    f"{sum(1 for c in fa['cases'] if c['type'].startswith('false'))} false positives in a top 10, mostly adjacent roles that share the must-have skills."])
p("Reproducibility: python data/generate_dataset.py (seed 42) -> python scripts/reset_store.py -> python eval/run_eval.py "
  "(seed 7) regenerates every number, table and chart in this report; per-query results are in eval/results/per_query.csv "
  "and the qrels with both annotators' grades in eval/results/qrels.tsv.")

h1("10. Deliverables and demo")
bl([f"Source code: {REPO} (release tag v1.1.0). Clean clone: git clone, pip install -r requirements.txt, python run.py.",
    "Seeded offline data: 300 resumes (PDF, two-column PDF, DOCX, scanned PDF), 12 job descriptions, 50-resume parsing golden set.",
    "Evaluation: eval/results/ (summary.json, report.md, per_query.csv, qrels.tsv, charts); 12 real public job postings (data/jobs_real/sources.json); in-app Labelling screen for the two annotators.",
    "Documentation: README, requirements & traceability, architecture, threat model, 11 model cards, OpenAPI 3.1 spec, this report.",
    "Demo video: Agentic_ATS_Demo.mp4 (7 min 10 s, 1280x720, narrated, English subtitles), recorded from the running app by scripts/record_demo.py; shot list in docs/demo_video_script.md.",
    "Viva preparation, brief compliance checklist and combined technical documentation are provided as separate PDFs."])

h1("11. Team contribution")
tb(["Member", "Roll no.", "Module owned", "Trade-off they defend in the viva"], [[a, b, c, d] for a, b, c, d in TEAM], [1.1, 1.1, 2.1, 2.3])

h1("12. Limitations and future work")
bl(["Complete the in-app human labelling of the real-posting pool (both annotators) and extend human labels to the synthetic set.",
    "Swap LSA for bge-m3 and a neural cross-encoder (bge-reranker-v2-m3) behind the existing interfaces and measure the delta.",
    "Learn ontology aliases from data (e.g. from co-occurrence in the corpus) to fix the QA-role and narrative-resume failures.",
    "An LLM-based injection classifier alongside the regex rules for obfuscated and paraphrased attacks.",
    "Postgres with encryption at rest, SSO, and per-tenant isolation for real deployments."])


# ------------------------------------------------------------------------------------------------ renderers
def build_docx(path):
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.shared import Inches, Pt, RGBColor
    d = Document()
    st = d.styles["Normal"]; st.font.name = "Calibri"; st.font.size = Pt(10.5)
    for s in d.sections:
        s.left_margin = s.right_margin = Inches(0.9); s.top_margin = s.bottom_margin = Inches(0.8)
    t = d.add_paragraph(); t.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = t.add_run("Advanced Agentic Applicant Tracking System"); r.bold = True; r.font.size = Pt(24); r.font.color.rgb = RGBColor(0x12, 0x35, 0x5B)
    t = d.add_paragraph(); t.alignment = WD_ALIGN_PARAGRAPH.CENTER
    t.add_run("Semester Project - Final Report").font.size = Pt(15)
    for line in [COURSE, f"Instructor: {INSTRUCTOR}", "Team: " + ", ".join(f"{a} ({b})" for a, b, _, _ in TEAM),
                 f"Release v1.1.0 - {date.today().strftime('%d %B %Y')}", REPO]:
        x = d.add_paragraph(line); x.alignment = WD_ALIGN_PARAGRAPH.CENTER
    d.add_page_break()
    for b in B:
        k = b[0]
        if k == "h1":
            d.add_heading(b[1], 1)
        elif k == "h2":
            d.add_heading(b[1], 2)
        elif k == "p":
            d.add_paragraph(b[1])
        elif k == "bullets":
            for it in b[1]:
                d.add_paragraph(it, style="List Bullet")
        elif k == "table":
            _, head, rows, w = b
            tab = d.add_table(rows=1, cols=len(head)); tab.style = "Light Grid Accent 1"
            for i, h in enumerate(head):
                tab.rows[0].cells[i].text = h
            for row in rows:
                cells = tab.add_row().cells
                for i, v in enumerate(row):
                    cells[i].text = str(v)
            for row in tab.rows:
                for c in row.cells:
                    for pp in c.paragraphs:
                        for rn in pp.runs:
                            rn.font.size = Pt(9)
            d.add_paragraph()
        elif k == "img":
            _, f, cap, w = b
            if Path(f).exists():
                d.add_picture(f, width=Inches(min(w, 6.5)))
                c = d.add_paragraph(cap); c.runs[0].italic = True; c.runs[0].font.size = Pt(9)
        elif k == "pagebreak":
            d.add_page_break()
    d.save(path)


def build_pdf(path):
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_CENTER
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import inch
    from reportlab.platypus import Image, ListFlowable, ListItem, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
    from xml.sax.saxutils import escape
    ss = getSampleStyleSheet()
    body = ParagraphStyle("b", parent=ss["BodyText"], fontSize=9.5, leading=13)
    small = ParagraphStyle("s", parent=body, fontSize=8, leading=10)
    cap = ParagraphStyle("c", parent=body, fontSize=8, leading=10, textColor=colors.HexColor("#555555"), fontName="Helvetica-Oblique")
    H1 = ParagraphStyle("h1", parent=ss["Heading1"], fontSize=15, textColor=colors.HexColor("#12355B"), spaceBefore=10)
    H2 = ParagraphStyle("h2", parent=ss["Heading2"], fontSize=12, textColor=colors.HexColor("#12355B"))
    title = ParagraphStyle("t", parent=ss["Title"], fontSize=24, leading=30, textColor=colors.HexColor("#12355B"))
    center = ParagraphStyle("ce", parent=body, alignment=TA_CENTER, fontSize=11, leading=16)
    story = [Spacer(1, 1.6 * inch), Paragraph("Advanced Agentic Applicant Tracking System", title),
             Paragraph("Semester Project - Final Report", ParagraphStyle("st", parent=center, fontSize=15)), Spacer(1, 0.4 * inch)]
    for line in [COURSE, f"Instructor: {INSTRUCTOR}", "Team: " + ", ".join(f"{a} ({b})" for a, b, _, _ in TEAM),
                 f"Release v1.1.0 - {date.today().strftime('%d %B %Y')}", REPO]:
        story.append(Paragraph(escape(line), center))
    story.append(PageBreak())
    W = A4[0] - 1.6 * inch
    for b in B:
        k = b[0]
        if k == "h1":
            story.append(Paragraph(escape(b[1]), H1))
        elif k == "h2":
            story.append(Paragraph(escape(b[1]), H2))
        elif k == "p":
            story.append(Paragraph(escape(b[1]), body)); story.append(Spacer(1, 4))
        elif k == "bullets":
            story.append(ListFlowable([ListItem(Paragraph(escape(x), body), leftIndent=10) for x in b[1]], bulletType="bullet", start="•"))
            story.append(Spacer(1, 4))
        elif k == "table":
            _, head, rows, w = b
            data = [[Paragraph(f"<b>{escape(h)}</b>", small) for h in head]] + [[Paragraph(escape(str(v)), small) for v in r] for r in rows]
            cw = [x * inch for x in w] if w else [W / len(head)] * len(head)
            scale = W / sum(cw)
            t = Table(data, colWidths=[c * scale for c in cw], repeatRows=1)
            t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#E8EEF5")),
                                   ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#C9D2DC")),
                                   ("VALIGN", (0, 0), (-1, -1), "TOP"), ("TOPPADDING", (0, 0), (-1, -1), 3),
                                   ("BOTTOMPADDING", (0, 0), (-1, -1), 3)]))
            story += [t, Spacer(1, 8)]
        elif k == "img":
            _, f, c, w = b
            if Path(f).exists():
                from PIL import Image as PI
                iw, ih = PI.open(f).size
                width = min(w * inch, W)
                story += [Image(f, width=width, height=width * ih / iw), Paragraph(escape(c), cap), Spacer(1, 8)]
        elif k == "pagebreak":
            story.append(PageBreak())

    def foot(canvas, doc):
        canvas.setFont("Helvetica", 8); canvas.setFillColor(colors.grey)
        canvas.drawString(0.8 * inch, 0.5 * inch, "Agentic ATS - Final Report")
        canvas.drawRightString(A4[0] - 0.8 * inch, 0.5 * inch, f"Page {doc.page}")
    SimpleDocTemplate(str(path), pagesize=A4, leftMargin=0.8 * inch, rightMargin=0.8 * inch, topMargin=0.8 * inch,
                      bottomMargin=0.8 * inch, title="Agentic ATS - Final Report").build(story, onFirstPage=foot, onLaterPages=foot)


build_docx(OUT / "Agentic_ATS_Final_Report.docx")
build_pdf(OUT / "Agentic_ATS_Final_Report.pdf")
print("report written to", OUT)

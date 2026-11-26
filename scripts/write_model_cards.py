"""Write docs/model_cards/*.md, filling evaluation numbers from eval/results/summary.json.

Every card states: version, task, licence, training-data summary, evaluation numbers, known limits, owner.
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from app.models_registry import MODELS  # noqa: E402

S = json.loads((ROOT / "eval/results/summary.json").read_text())
V = S["retrieval"]["variants"]
P = S["parsing"]
F = P["field_accuracy"]
nd = lambda v: f"{V[v]['nDCG@10']['mean']:.3f} (95% CI {V[v]['nDCG@10']['ci95'][0]:.3f}–{V[v]['nDCG@10']['ci95'][1]:.3f})"
OWNERS = {"parsing": "Ingestion module owner", "retrieval": "Retrieval module owner", "ranking": "Ranking module owner",
          "safety": "Security & responsible-AI owner"}

CARDS = {
    "layout-parser-pymupdf": dict(
        owner=OWNERS["parsing"],
        what="Extracts text blocks with bounding boxes, font size and colour from digital PDFs (PyMuPDF) and paragraphs/tables from DOCX (python-docx); orders blocks column-aware (detects a left sidebar); separates hidden text (white or <3pt); detects sections, dates, degree, contact fields and attaches span/page/bbox/confidence to each.",
        data="Rule-based; no training data. Section aliases and regexes were written against public resume conventions and checked on resumes outside the golden set.",
        evals=f"Golden set of {P['n']} resumes: name {F['name']:.2f}, email {F['email']:.2f}, phone {F['phone']:.2f}, years (±0.25) {F['years_experience(+/-0.25)']:.2f}, degree {F['degree']:.2f}, grad year {F['grad_year']:.2f}, positions {F['positions']:.2f}, section set {F['sections(set)']:.2f}, section order {F['sections(order)']:.2f}. p95 parse time: {json.dumps(P['parse_ms_p95_by_format'])} ms.",
        limits="Date ranges must look like 'Mon YYYY - Mon YYYY/Present'; non-English resumes, tables-as-images, and creative layouts (multi-column beyond a sidebar) are not handled; section order differs from visual order on two-column PDFs (sidebar read last, by design)."),
    "rapidocr-onnx-ppocrv4": dict(
        owner=OWNERS["parsing"],
        what="OCR fallback for pages without a text layer (scanned resumes). PP-OCRv4 detection + recognition run through ONNX Runtime on CPU, followed by unigram word-segmentation to restore dropped spaces (app/parsing/ocr_fix.py).",
        data="Pretrained by PaddleOCR on public multilingual OCR datasets (see PaddleOCR model zoo). Not fine-tuned. The spacing-repair lexicon is built from non-golden digital resumes and the job descriptions only.",
        evals=f"Scans in the golden set (n={P['by_format'].get('scan', {}).get('n', 0)}): " + json.dumps({k: v for k, v in P['by_format'].get('scan', {}).items() if k != 'n'}) + f". p95 OCR parse time {P['parse_ms_p95_by_format'].get('scan')} ms per resume.",
        limits="Slow relative to text extraction (seconds per page on CPU); occasional character confusions (e.g. 'lslamabad'); handwriting and very low-resolution scans untested; spacing repair can mis-split rare proper nouns."),
    "skill-ner-ontology-v1": dict(
        owner=OWNERS["parsing"],
        what="Dictionary-based skill NER and normaliser: 55 canonical skills, their aliases/acronyms (k8s, EKS → Kubernetes) and activity phrases ('container orchestration'). Ambiguous short aliases (go, ml, ts) only count in list context.",
        data="Hand-curated ontology (app/parsing/skills.py). No statistical training.",
        evals=f"Skill extraction on the golden set: precision {F['skills_precision']:.3f}, recall {F['skills_recall']:.3f}, F1 {F['skills_f1']:.3f}. Extractor errors on job descriptions are listed in the evaluation failure analysis: {json.dumps(S['failure_analysis']['extractor_spec_errors'])}.",
        limits="Coverage is the ontology: an unlisted skill or an unusual phrasing is invisible to the reranker (see failure analysis); English only; does not infer proficiency level."),
    "bm25-okapi": dict(
        owner=OWNERS["retrieval"],
        what="Okapi BM25 lexical retriever (k1=1.5, b=0.75) over blinded resume text with light stemming and stop-word removal; inverted index; per-term contribution explanations.",
        data="Statistics (IDF, average length) computed from the indexed corpus at build time; versioned with the index.",
        evals=f"Baseline: nDCG@10 {nd('bm25')}, Recall@50 {V['bm25']['Recall@50']['mean']:.3f}, MRR {V['bm25']['MRR']['mean']:.3f} over {S['retrieval']['n_queries']} queries.",
        limits="No synonym handling: misses paraphrased experience; rewards term repetition (keyword stuffing) until the reranker downgrades it."),
    "lsa-tfidf-svd-local": dict(
        owner=OWNERS["retrieval"],
        what="Dense embedding model: TF-IDF (uni+bigrams, sublinear tf) projected to 192 dimensions with truncated SVD (latent semantic analysis), L2-normalised; cosine similarity. Replaceable by bge-m3 through ATS_DENSE_MODEL.",
        data="Fitted unsupervised on the blinded resume texts of the active index (300 documents); refitted on every index rebuild.",
        evals=f"Alone: nDCG@10 {nd('dense')}, Recall@50 {V['dense']['Recall@50']['mean']:.3f} (vs BM25 {V['dense']['vs_bm25']['rel_gain_pct']:+.1f}%, p={V['dense']['vs_bm25']['p_value']}). In the hybrid it raises Recall@50 by {S['retrieval']['stage_deltas']['hybrid vs bm25 recall@50']:+.3f}.",
        limits="Much weaker semantics than a transformer encoder; corpus-dependent (small corpora give noisy topics); no cross-lingual ability."),
    "rrf-fusion": dict(
        owner=OWNERS["retrieval"],
        what="Reciprocal rank fusion, score = Σ 1/(60 + rank), over the BM25 and dense rankings.",
        data="No training. k=60 from Cormack et al. (2009).",
        evals=f"Hybrid: nDCG@10 {nd('hybrid')}, Recall@50 {V['hybrid']['Recall@50']['mean']:.3f}, MRR {V['hybrid']['MRR']['mean']:.3f}.",
        limits="Ignores score magnitudes by design; equal weights for both lists."),
    "evidence-cross-scorer-v1": dict(
        owner=OWNERS["ranking"],
        what="Reranker that reads the job requirements and the parsed resume together. Subscores: must_have (0.40), nice_to_have (0.10), experience (0.15), title_fit (0.20), semantic (0.15). Evidence quality by section: experience/projects 1.0, summary 0.9, skills list 0.6, elsewhere 0.25. Mentions inside injection lines are ignored. Runs on the fused top-50 only.",
        data="No learned parameters; weights set by the team before evaluation and checked with a leave-one-out weight ablation.",
        evals=f"Hybrid+rerank: nDCG@10 {nd('hybrid+rerank')}, {V['hybrid+rerank']['vs_bm25']['rel_gain_pct']:+.1f}% vs BM25 (paired randomisation p={V['hybrid+rerank']['vs_bm25']['p_value']}, Wilcoxon p={V['hybrid+rerank']['vs_bm25']['wilcoxon_p']}), win/tie/loss {V['hybrid+rerank']['vs_bm25']['wins_ties_losses']}. Weight ablation: {json.dumps(S['retrieval']['weight_ablation_nDCG@10'])}.",
        limits="Depends on the skill ontology and the job extractor (a wrong must-have propagates); title_fit uses literal role words; the simulated labels share structure with these features, so the measured gain is likely an upper bound until human labels are used."),
    "platt-calibrator-v1": dict(
        owner=OWNERS["ranking"],
        what="Maps the reranker score to P(relevant) with logistic (Platt) scaling; monotonic, so it never changes the ranking.",
        data=f"Fitted on reranked pairs of the development jobs J01–J04 ({S['calibration']['dev_pairs']} pairs).",
        evals=f"Held-out jobs J05–J12 ({S['calibration']['test_pairs']} pairs): ECE {S['calibration']['test_ECE']}, Brier {S['calibration']['test_brier']} (base rate {S['calibration']['test_base_rate']}). Parameters a={S['calibration']['a']}, b={S['calibration']['b']}.",
        limits="Calibrated to the label distribution of this corpus; must be refitted when the corpus, the jobs or the labels change."),
    "llm-rubric-judge": dict(
        owner=OWNERS["ranking"],
        what="Optional hosted second opinion (Claude Haiku 5.5 via the official anthropic SDK) on must-have criteria for the top-5. Receives blinded, PII-redacted text inside <resume> tags with an explicit 'untrusted data' instruction; every quote must be found verbatim in the resume or the verdict is discarded. Never changes the score.",
        data="Anthropic foundation model; see Anthropic's model documentation. No fine-tuning.",
        evals=f"Disabled in the offline evaluation (no API key) - the registry marks it unavailable and the local fallback is used. Estimated cost if enabled: ${S['performance']['cost_per_1000_rankings_with_hosted_judge_usd']} per 1,000 rankings (5 judged candidates × ~2,750 tokens at $0.10/$0.50 per M tokens).",
        limits="Network and key required; may refuse or time out (handled by fallback); susceptible in principle to injections the regex misses, which is why it is advisory only."),
    "rubric-judge-local-v1": dict(
        owner=OWNERS["ranking"],
        what="Local fallback judge: restates the cross-scorer's per-criterion verdicts with their best evidence snippet. Zero cost, deterministic.",
        data="None (derived from the cross-scorer).",
        evals="Agrees with the cross-scorer by construction; exists so the explanation contract (a judge verdict per must-have) holds offline.",
        limits="Not an independent opinion."),
    "compliance-rules-v1": dict(
        owner=OWNERS["safety"],
        what="Regex/rule models for PII (email, phone, national id), protected attributes (DOB, age, gender, marital status, religion, nationality, photo) and prompt-injection patterns; produces blinded text with offsets preserved.",
        data="Hand-written patterns.",
        evals=f"Injection suite: {S['safety']['injection']['detected']}/{S['safety']['injection']['total']} detected; planted corpus injections flagged {S['safety']['injection']['planted_flagged_at_ingest']}/{S['safety']['injection']['planted_in_corpus']}; max score change from an injection {S['safety']['injection']['max_score_delta']}; blind invariance max Δ {S['safety']['blind_invariance']['max_score_delta']}.",
        limits=f"Misses obfuscated and paraphrased injections ({S['safety']['injection']['missed']}); patterns are English-only; names written in unusual places may survive blinding."),
}

out = ROOT / "docs" / "model_cards"
out.mkdir(parents=True, exist_ok=True)
for m in MODELS:
    key = "llm-rubric-judge" if m["task"] == "rubric_judge" and m["runtime"] == "hosted" else m["id"]
    c = CARDS[key]
    md = f"""# Model card: {m['id']}

| Field | Value |
|---|---|
| Version | {m['version']} |
| Task | {m['task']} |
| Licence | {m['licence']} |
| Runtime | {m['runtime']} |
| Cost | {json.dumps(m.get('cost_per_1k_tokens_usd') or m.get('cost_per_1k_calls_usd'))} {'USD per 1k tokens' if 'cost_per_1k_tokens_usd' in m else 'USD per 1k calls'} |
| Fallback | {m.get('fallback', '-')} |
| Owner | {c['owner']} (Agentic ATS team) |

## What it does
{c['what']}

## Training data
{c['data']}

## Evaluation
{c['evals']}

## Known limits
{c['limits']}

_Generated from eval/results/summary.json ({S['generated_at']}). Live p95 latency: GET /api/v1/models._
"""
    (out / m["card"]).write_text(md, encoding="utf-8")
print(f"wrote {len(MODELS)} model cards")

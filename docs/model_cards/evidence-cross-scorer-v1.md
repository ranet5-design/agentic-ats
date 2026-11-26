# Model card: evidence-cross-scorer-v1

| Field | Value |
|---|---|
| Version | 1.0 |
| Task | reranker |
| Licence | MIT (project) |
| Runtime | local |
| Cost | 0.0 USD per 1k calls |
| Fallback | - |
| Owner | Ranking module owner (Agentic ATS team) |

## What it does
Reranker that reads the job requirements and the parsed resume together. Subscores: must_have (0.40), nice_to_have (0.10), experience (0.15), title_fit (0.20), semantic (0.15). Evidence quality by section: experience/projects 1.0, summary 0.9, skills list 0.6, elsewhere 0.25. Mentions inside injection lines are ignored. Runs on the fused top-50 only.

## Training data
No learned parameters; weights set by the team before evaluation and checked with a leave-one-out weight ablation.

## Evaluation
Hybrid+rerank: nDCG@10 0.928 (95% CI 0.898–0.951), +20.9% vs BM25 (paired randomisation p=0.0001, Wilcoxon p=2.2e-05), win/tie/loss [32, 2, 2]. Weight ablation: {"without must_have": 0.8808, "without nice_to_have": 0.9127, "without experience": 0.8664, "without title_fit": 0.9268, "without semantic": 0.9317, "all (documented weights)": 0.9278}.

## Known limits
Depends on the skill ontology and the job extractor (a wrong must-have propagates); title_fit uses literal role words; the simulated labels share structure with these features, so the measured gain is likely an upper bound until human labels are used.

_Generated from eval/results/summary.json (2026-11-27T01:01:29). Live p95 latency: GET /api/v1/models._

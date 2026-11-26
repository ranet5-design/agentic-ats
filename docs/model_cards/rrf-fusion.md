# Model card: rrf-fusion

| Field | Value |
|---|---|
| Version | k=60 |
| Task | rank_fusion |
| Licence | MIT (project) |
| Runtime | local |
| Cost | 0.0 USD per 1k calls |
| Fallback | - |
| Owner | Retrieval module owner (Agentic ATS team) |

## What it does
Reciprocal rank fusion, score = Σ 1/(60 + rank), over the BM25 and dense rankings.

## Training data
No training. k=60 from Cormack et al. (2009).

## Evaluation
Hybrid: nDCG@10 0.777 (95% CI 0.729–0.821), Recall@50 0.972, MRR 1.000.

## Known limits
Ignores score magnitudes by design; equal weights for both lists.

_Generated from eval/results/summary.json (2026-11-27T02:16:27). Live p95 latency: GET /api/v1/models._

# Model card: platt-calibrator-v1

| Field | Value |
|---|---|
| Version | 1.0 |
| Task | score_calibration |
| Licence | MIT (project) |
| Runtime | local |
| Cost | 0.0 USD per 1k calls |
| Fallback | - |
| Owner | Ranking module owner (Agentic ATS team) |

## What it does
Maps the reranker score to P(relevant) with logistic (Platt) scaling; monotonic, so it never changes the ranking.

## Training data
Fitted on reranked pairs of the development jobs J01–J04 (600 pairs).

## Evaluation
Held-out jobs J05–J12 (1200 pairs): ECE 0.0644, Brier 0.0693 (base rate 0.4467). Parameters a=14.2689, b=-6.8142.

## Known limits
Calibrated to the label distribution of this corpus; must be refitted when the corpus, the jobs or the labels change.

_Generated from eval/results/summary.json (2026-11-27T01:01:29). Live p95 latency: GET /api/v1/models._

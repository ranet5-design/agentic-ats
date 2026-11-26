# Model card: bm25-okapi

| Field | Value |
|---|---|
| Version | k1=1.5,b=0.75 |
| Task | lexical_retrieval |
| Licence | MIT (project) |
| Runtime | local |
| Cost | 0.0 USD per 1k calls |
| Fallback | - |
| Owner | Retrieval module owner (Agentic ATS team) |

## What it does
Okapi BM25 lexical retriever (k1=1.5, b=0.75) over blinded resume text with light stemming and stop-word removal; inverted index; per-term contribution explanations.

## Training data
Statistics (IDF, average length) computed from the indexed corpus at build time; versioned with the index.

## Evaluation
Baseline: nDCG@10 0.767 (95% CI 0.714–0.819), Recall@50 0.942, MRR 0.972 over 36 queries.

## Known limits
No synonym handling: misses paraphrased experience; rewards term repetition (keyword stuffing) until the reranker downgrades it.

_Generated from eval/results/summary.json (2026-11-27T02:16:27). Live p95 latency: GET /api/v1/models._

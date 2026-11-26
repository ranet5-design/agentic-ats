# Model card: lsa-tfidf-svd-local

| Field | Value |
|---|---|
| Version | 1.0 |
| Task | embedding |
| Licence | MIT (project) |
| Runtime | local |
| Cost | 0.0 USD per 1k calls |
| Fallback | - |
| Owner | Retrieval module owner (Agentic ATS team) |

## What it does
Dense embedding model: TF-IDF (uni+bigrams, sublinear tf) projected to 192 dimensions with truncated SVD (latent semantic analysis), L2-normalised; cosine similarity. Replaceable by bge-m3 through ATS_DENSE_MODEL.

## Training data
Fitted unsupervised on the blinded resume texts of the active index (300 documents); refitted on every index rebuild.

## Evaluation
Alone: nDCG@10 0.771 (95% CI 0.726–0.814), Recall@50 0.987 (vs BM25 +0.5%, p=0.77882). In the hybrid it raises Recall@50 by +0.030.

## Known limits
Much weaker semantics than a transformer encoder; corpus-dependent (small corpora give noisy topics); no cross-lingual ability.

_Generated from eval/results/summary.json (2026-11-27T01:01:29). Live p95 latency: GET /api/v1/models._

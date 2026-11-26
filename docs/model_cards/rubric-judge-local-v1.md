# Model card: rubric-judge-local-v1

| Field | Value |
|---|---|
| Version | 1.0 |
| Task | rubric_judge |
| Licence | MIT (project) |
| Runtime | local |
| Cost | 0.0 USD per 1k calls |
| Fallback | - |
| Owner | Ranking module owner (Agentic ATS team) |

## What it does
Local fallback judge: restates the cross-scorer's per-criterion verdicts with their best evidence snippet. Zero cost, deterministic.

## Training data
None (derived from the cross-scorer).

## Evaluation
Agrees with the cross-scorer by construction; exists so the explanation contract (a judge verdict per must-have) holds offline.

## Known limits
Not an independent opinion.

_Generated from eval/results/summary.json (2026-11-27T01:01:29). Live p95 latency: GET /api/v1/models._

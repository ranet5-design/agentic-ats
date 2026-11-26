# Model card: skill-ner-ontology-v1

| Field | Value |
|---|---|
| Version | 1.0 |
| Task | ner_skill_normalisation |
| Licence | MIT (project) |
| Runtime | local |
| Cost | 0.0 USD per 1k calls |
| Fallback | - |
| Owner | Ingestion module owner (Agentic ATS team) |

## What it does
Dictionary-based skill NER and normaliser: 55 canonical skills, their aliases/acronyms (k8s, EKS → Kubernetes) and activity phrases ('container orchestration'). Ambiguous short aliases (go, ml, ts) only count in list context.

## Training data
Hand-curated ontology (app/parsing/skills.py). No statistical training.

## Evaluation
Skill extraction on the golden set: precision 0.946, recall 0.984, F1 0.965. Extractor errors on job descriptions are listed in the evaluation failure analysis: [{"job": "J03", "extractor_added_must": ["monitoring"], "extractor_missed_must": []}, {"job": "J09", "extractor_added_must": [], "extractor_missed_must": ["testing"]}].

## Known limits
Coverage is the ontology: an unlisted skill or an unusual phrasing is invisible to the reranker (see failure analysis); English only; does not infer proficiency level.

_Generated from eval/results/summary.json (2026-11-27T01:01:29). Live p95 latency: GET /api/v1/models._

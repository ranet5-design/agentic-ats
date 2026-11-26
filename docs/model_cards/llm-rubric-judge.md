# Model card: claude-haiku-5-5

| Field | Value |
|---|---|
| Version | 2026 |
| Task | rubric_judge |
| Licence | Anthropic commercial terms |
| Runtime | hosted |
| Cost | {"input": 0.0001, "output": 0.0005} USD per 1k tokens |
| Fallback | rubric-judge-local-v1 |
| Owner | Ranking module owner (Agentic ATS team) |

## What it does
Optional hosted second opinion (Claude Haiku 5.5 via the official anthropic SDK) on must-have criteria for the top-5. Receives blinded, PII-redacted text inside <resume> tags with an explicit 'untrusted data' instruction; every quote must be found verbatim in the resume or the verdict is discarded. Never changes the score.

## Training data
Anthropic foundation model; see Anthropic's model documentation. No fine-tuning.

## Evaluation
Disabled in the offline evaluation (no API key) - the registry marks it unavailable and the local fallback is used. Estimated cost if enabled: $1.88 per 1,000 rankings (5 judged candidates × ~2,750 tokens at $0.10/$0.50 per M tokens).

## Known limits
Network and key required; may refuse or time out (handled by fallback); susceptible in principle to injections the regex misses, which is why it is advisory only.

_Generated from eval/results/summary.json (2026-11-27T01:01:29). Live p95 latency: GET /api/v1/models._

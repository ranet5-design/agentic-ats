# Threat model, privacy and responsible-AI controls

## Assets
Candidate resumes and the PII in them (name, email, phone, national id, date of birth, other protected
attributes); hiring decisions; the audit trail; the user accounts; the ranking integrity itself.

## Actors
Recruiters, hiring managers and admins (trusted but fallible); candidates (untrusted input: a resume is
attacker-controlled data); an external network attacker; a malicious insider.

## STRIDE

| Threat | Example | Control (where) | Demonstrated by |
|---|---|---|---|
| **S**poofing | Forged or replayed token | HMAC-SHA256 signed tokens with expiry; PBKDF2 (200k) password hashes; login throttling (`auth.py`, `main.py`) | `test_NFR01`, `test_NFR02` |
| **T**ampering | Editing a past decision or log row | Hash-chained audit log; `/api/v1/audit/verify`; signed approvals (`audit.py`) | `test_FR20` |
| **T**ampering (ranking) | Prompt injection / hidden white text in a resume | Hidden-text extraction, injection patterns, injection lines masked from retrieval and excluded from evidence, LLM judge sees blinded text in `<resume>` tags with "untrusted data" instruction and quote verification (`security.py`, `scorer.py`, `judge.py`) | `test_NFR06`, eval injection suite |
| **T**ampering (ranking) | Keyword stuffing | Evidence graded by section; critic flags ≥5 skills with no experience evidence | eval failure analysis, UI flag |
| **R**epudiation | "I never rejected that candidate" | Every request/approval audited with actor; approval signature binds approver + content | approvals screen |
| **I**nformation disclosure | PII in logs or in an LLM prompt | `redact_pii` on audit details and judge prompts; blinded text for retrieval/scoring; role-gated file download; no PII in URLs | `test_NFR05`, `test_NFR07` |
| **I**nformation disclosure | Stored XSS from resume text in the UI | All untrusted text escaped (`esc()`), strict CSP `script-src 'self'`, `X-Content-Type-Options`, `X-Frame-Options: DENY` | code review |
| **D**enial of service | Upload floods, huge files, ranking spam | Token-bucket rate limit, 8 MB / 50-file caps, magic-byte validation, step/time caps on runs | `test_NFR10`, `test_FR14` |
| **E**levation of privilege | Recruiter approving own rejection | Role checks + four-eyes rule (requester ≠ approver) | `test_FR18` |
| **E**levation (agent) | An agent calling a tool it should not | Tool allow-lists per agent → `PermissionError` | `ToolRegistry.call` |

## PII lifecycle
1. **Collect** - upload only via authenticated API; checksum de-duplicates.
2. **Use** - ranking uses the *blinded* text (name, contact, DOB, gender, marital status, religion,
   nationality, national id masked with same-length blanks so evidence offsets stay valid). Recruiters can
   additionally switch on **Blind review** in the UI to hide names.
3. **Retain** - `ATS_RETENTION_DAYS` (default 180). `POST /api/v1/admin/retention/purge` erases uploads
   older than the window (seed data is exempt so the demo stays reproducible).
4. **Erase** - `DELETE /api/v1/candidates/{id}`: deletes the file, parsed JSON, blinded text and flags,
   strips the candidate from stored run results and decision recommendations, rebuilds the index without
   them, and writes a PII-free tombstone (`sha256` prefix only) to the audit log. Verified by the deletion
   test (7 checks) in `eval/run_eval.py` and `test_FR19`.

## Bias controls
- Blind scoring (above) - verified by a counterfactual name swap: semantic subscore delta 0.
- Protected attributes are never features; the compliance agent flags their presence so the reviewer
  knows the resume disclosed them.
- Slice metrics in every evaluation run: equal-opportunity recall of relevant candidates @20 by gender,
  file format (scan vs digital), resume style and disclosure of sensitive attributes, with the ratio
  (four-fifths rule as the alarm line). Any gap is discussed in the report.
- Human approval for every adverse decision; the system records its recommendation next to the human's
  decision so disagreements can be audited.

## Residual risks (stated, not hidden)
- Regex injection detection misses obfuscated / paraphrased injections (3 of 12 in the suite). Mitigation:
  the deterministic scorer has no instruction-following component, so undetected text is inert; only the
  optional LLM judge could be influenced and its verdict never changes the score.
- The skill ontology encodes the team's view of equivalent skills; gaps disadvantage candidates who
  describe experience in unusual words (see failure analysis).
- Simulated relevance labels (until replaced by human labels) can share structure with the scorer.
- SQLite file is not encrypted at rest; production should use an encrypted volume or Postgres with TDE.
- The dev `ATS_SECRET_KEY` default must be replaced in any real deployment.

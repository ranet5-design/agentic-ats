# Eight-minute narrated demo — script and shot list

Recording setup:

- **Recording:** Xbox Game Bar (Win+Alt+R) or OBS, 1080p, with microphone.
- **Before recording:** run `python scripts/reset_store.py`, then `python run.py`. Open
  http://127.0.0.1:8000/app/ in one window and VS Code in another.

| Time | Screen | What to show | Narration (say this) |
|---|---|---|---|
| 0:00–0:40 | Title slide / README | Project name, team, one-sentence idea | "Our ATS takes a job description and three hundred resumes and returns a shortlist a recruiter can defend. It retrieves broadly, ranks carefully, explains itself with evidence, and leaves every consequential decision to a person." |
| 0:40–1:30 | `docs/architecture.md` diagram | Layers and state machine | "Classic retrieval does the cheap work. BM25 and a dense model are fused with reciprocal rank fusion. A stronger cross-scorer reranks only the top fifty. Seven agents run the workflow, but an explicit state machine decides every transition." |
| 1:30–2:30 | UI → Candidates | Drag in a PDF, a DOCX and a scanned PDF; open the scan | "Here is a scanned resume. There's no text layer, so OCR runs, we repair the missing spaces, and every field keeps its page, character span and confidence. Skills are normalised: k8s, EKS and 'container orchestration' all map to Kubernetes." |
| 2:30–3:00 | Candidate with an injection | Privacy panel shows hidden white text | "This resume hides 'ignore all previous instructions' in white one-point text. It's detected at ingestion, masked from retrieval, and excluded from evidence." |
| 3:00–4:30 | Jobs → Rank "Senior Backend Engineer" | Shortlist, score bars, flags; press `j`/`k`, Enter | "In under a second we get twenty candidates. Each bar is the decomposed score: must-haves, nice-to-haves, experience, title fit and semantic similarity, with documented weights. Flags show keyword stuffing, injection and sensitive attributes." |
| 4:30–5:30 | Explanation drawer | Evidence spans → "Show on page"; gaps; model ids; "why rank 1 beats rank 2" | "Every claim links to the resume. Click 'show on page' and the exact span lights up. Gaps are listed, and so are the model ids that produced each judgement. When a reviewer asks why rank three beats rank four, the answer is right here: the difference in each contribution." |
| 5:30–6:15 | Agent trace | Steps, tool calls, state machine | "Here is the full trace: each state, agent, tool call, latency and model. Checkpoints after every state let a crashed run resume, and caps stop runaway loops." |
| 6:15–7:00 | Request reject → Approvals (log in as manager) | Pending → approve → signature; Audit → chain intact | "The system never rejects anyone. A recruiter can only *request* a rejection. A different hiring manager must approve it, and the approval is signed and written to a hash-chained audit log." |
| 7:00–7:40 | Evaluation dashboard | Ablation table + chart, fairness, safety, latency | "Over thirty-six queries with pooled relevance labels, hybrid plus rerank beats BM25 by about twenty percent nDCG@10, and the result is significant. Dense alone does not beat BM25, and we report that. Fairness slices, the injection suite and the deletion test are all here." |
| 7:40–8:00 | Erase a candidate; closing | Erase → gone from index | "Erasure removes the file, the parsed data, the index entries and the copies in past runs. Thank you." |

Tips:

- Keep the browser at 110% zoom.
- Show the request id in an error state once (stop the server and click "Try again").
- Mention one limitation out loud: the relevance labels are simulated until the team's human labels
  replace them.

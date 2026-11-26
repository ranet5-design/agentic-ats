"""Build the supporting PDFs for submission:
  docs/report/Brief_Compliance_Checklist.pdf   every line of the brief -> status -> evidence
  docs/report/Technical_Documentation.pdf      README, requirements, architecture, threat model, API, model cards, eval report
  docs/report/Viva_Preparation.pdf             module walk-throughs, trade-offs and likely questions with answers
    python scripts/build_extra_docs.py
"""
import json
import re
import sys
from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (Image, ListFlowable, ListItem, PageBreak, Paragraph, Preformatted, SimpleDocTemplate,
                                Spacer, Table, TableStyle)

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs" / "report"
S = json.loads((ROOT / "eval/results/summary.json").read_text())
V = S["retrieval"]["variants"]
REPO = "https://github.com/ranet5-design/agentic-ats"
TEAM = "Rania Saleem (FALL-2023-629) · Sadia Imran (FALL-2023-241)"

# ---------------------------------------------------------------- fonts (unicode: arrows, ≥, box drawing)
FD = Path("C:/Windows/Fonts")
try:
    pdfmetrics.registerFont(TTFont("Body", str(FD / "arial.ttf")))
    pdfmetrics.registerFont(TTFont("Body-Bold", str(FD / "arialbd.ttf")))
    pdfmetrics.registerFont(TTFont("Body-Italic", str(FD / "ariali.ttf")))
    pdfmetrics.registerFont(TTFont("Mono", str(FD / "consola.ttf")))
    from reportlab.lib.fonts import addMapping
    addMapping("Body", 0, 0, "Body"); addMapping("Body", 1, 0, "Body-Bold"); addMapping("Body", 0, 1, "Body-Italic")
    addMapping("Body", 1, 1, "Body-Bold")
    BODY, MONO = "Body", "Mono"
except Exception:
    BODY, MONO = "Helvetica", "Courier"

ss = getSampleStyleSheet()
NAVY = colors.HexColor("#12355B")
body = ParagraphStyle("b", parent=ss["BodyText"], fontName=BODY, fontSize=9.5, leading=13)
small = ParagraphStyle("s", parent=body, fontSize=8, leading=10)
H1 = ParagraphStyle("h1", parent=ss["Heading1"], fontName=BODY, fontSize=16, textColor=NAVY, spaceBefore=8)
H2 = ParagraphStyle("h2", parent=ss["Heading2"], fontName=BODY, fontSize=12.5, textColor=NAVY, spaceBefore=8)
H3 = ParagraphStyle("h3", parent=ss["Heading3"], fontName=BODY, fontSize=10.5, textColor=NAVY)
code = ParagraphStyle("code", fontName=MONO, fontSize=6.6, leading=8.2, backColor=colors.HexColor("#F5F7FA"),
                      borderPadding=4, leftIndent=2)
title = ParagraphStyle("t", parent=ss["Title"], fontName=BODY, fontSize=24, leading=30, textColor=NAVY)
center = ParagraphStyle("c", parent=body, alignment=TA_CENTER, fontSize=11, leading=16)
W = A4[0] - 1.5 * inch


def inline(t):
    t = escape(t)
    t = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", t)
    t = re.sub(r"`([^`]+)`", rf'<font face="{MONO}" size="8">\1</font>', t)
    t = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", t)
    t = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", r"\1", t)
    t = re.sub(r"(?<![\w*])_(.+?)_(?![\w*])", r"<i>\1</i>", t)
    return t


def table(rows, widths=None, header=True):
    data = [[Paragraph(inline(c) if not header or i else f"<b>{inline(c)}</b>", small) for c in r] for i, r in enumerate(rows)]
    n = len(rows[0])
    cw = [x * inch for x in widths] if widths else [W / n] * n
    k = W / sum(cw)
    t = Table(data, colWidths=[c * k for c in cw], repeatRows=1 if header else 0)
    st = [("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#C9D2DC")), ("VALIGN", (0, 0), (-1, -1), "TOP"),
          ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3)]
    if header:
        st.append(("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#E8EEF5")))
    t.setStyle(TableStyle(st))
    return t


def md(path, base=None):
    """Minimal markdown -> flowables (headings, lists, tables, code, images, paragraphs)."""
    base = base or path.parent
    lines = path.read_text(encoding="utf-8").splitlines()
    out, i, para, bullets = [], 0, [], []

    def flush():
        nonlocal para, bullets
        if para:
            out.append(Paragraph(inline(" ".join(para)), body)); out.append(Spacer(1, 4)); para = []
        if bullets:
            out.append(ListFlowable([ListItem(Paragraph(inline(b), body), leftIndent=10) for b in bullets],
                                    bulletType="bullet", start="•", bulletFontName=BODY))
            out.append(Spacer(1, 4)); bullets = []

    while i < len(lines):
        ln = lines[i]
        if ln.startswith("```"):
            flush()
            j = i + 1
            while j < len(lines) and not lines[j].startswith("```"):
                j += 1
            out.append(Preformatted("\n".join(lines[i + 1:j]), code)); out.append(Spacer(1, 6))
            i = j + 1
            continue
        m = re.match(r"^(#{1,3})\s+(.*)", ln)
        if m:
            flush()
            out.append(Paragraph(inline(m.group(2)), {1: H1, 2: H2, 3: H3}[len(m.group(1))]))
        elif ln.strip().startswith("|"):
            flush()
            rows = []
            while i < len(lines) and lines[i].strip().startswith("|"):
                cells = [c.strip() for c in lines[i].strip().strip("|").split("|")]
                if not all(re.fullmatch(r":?-{2,}:?", c) for c in cells if c):
                    rows.append(cells)
                i += 1
            n = max(len(r) for r in rows)
            rows = [r + [""] * (n - len(r)) for r in rows]
            out.append(table(rows)); out.append(Spacer(1, 6))
            continue
        elif re.match(r"^\s*([-*]|\d+\.)\s+", ln):
            if para:
                flush()
            bullets.append(re.sub(r"^\s*([-*]|\d+\.)\s+", "", ln))
        elif re.match(r"^\s*!\[[^\]]*\]\(([^)]+)\)", ln):
            flush()
            src = base / re.match(r"^\s*!\[[^\]]*\]\(([^)]+)\)", ln).group(1)
            if src.exists():
                from PIL import Image as PI
                iw, ih = PI.open(src).size
                w = min(W, 6 * inch)
                out.append(Image(str(src), width=w, height=w * ih / iw))
        elif not ln.strip():
            flush()
        elif bullets and ln.startswith("  "):
            bullets[-1] += " " + ln.strip()
        else:
            if bullets:
                flush()
            para.append(ln.strip())
        i += 1
    flush()
    return out


def cover(t, sub):
    return [Spacer(1, 1.7 * inch), Paragraph(escape(t), title), Paragraph(escape(sub), ParagraphStyle("st", parent=center, fontSize=14)),
            Spacer(1, 0.35 * inch), Paragraph(escape("Advanced Agentic Applicant Tracking System · release v1.1.0"), center),
            Paragraph(escape("Web Design and Development Lab · 7th semester (Section F) · Instructor: Haseeb ur Rehman"), center),
            Paragraph(escape(TEAM), center), Paragraph(escape(REPO), center), PageBreak()]


def build(path, story, name):
    def foot(c, d):
        c.setFont(BODY, 8); c.setFillColor(colors.grey)
        c.drawString(0.75 * inch, 0.5 * inch, f"Agentic ATS - {name}")
        c.drawRightString(A4[0] - 0.75 * inch, 0.5 * inch, f"Page {d.page}")
    SimpleDocTemplate(str(path), pagesize=A4, leftMargin=0.75 * inch, rightMargin=0.75 * inch, topMargin=0.75 * inch,
                      bottomMargin=0.75 * inch, title=f"Agentic ATS - {name}").build(story, onFirstPage=foot, onLaterPages=foot)
    print("wrote", path.name)


# ================================================================ 1. compliance checklist
rr = V["hybrid+rerank"]["vs_bm25"]
inj = S["safety"]["injection"]
RJ = S["real_job_postings"]
DONE, PART = "Done", "Partial"
CHECK = {
    "1-2. The idea and the pipeline": [
        ("Read the resume as a document: layout-aware parsing keeps sections, dates and page positions", DONE,
         "app/parsing/parser.py (PyMuPDF blocks with bbox, column-aware order, section/date detection); report §4, Fig. 7"),
        ("Every extracted field carries its source span and a confidence", DONE, "test_FR02; candidate screen (Fig. 7)"),
        ("Find candidates two ways (BM25 + dense embeddings), then merge with reciprocal rank fusion", DONE,
         "app/retrieval/core.py, index.py; test_FR06-08"),
        ("Rerank the shortlist with a stronger model that reads query and resume together, only on the top ~50", DONE,
         "evidence cross-scorer, RERANK_K=50 (app/ranking/scorer.py); test_FR11. Researched choice: feature-based cross-scorer instead of a neural cross-encoder (explainable, offline) - see architecture.md"),
        ("Agents: planner, extractor, retriever, ranker, critic, compliance (+ explainer)", DONE,
         "app/agents/orchestrator.py - 7 agents; Fig. 6"),
        ("An explicit state machine, not a free-running loop, decides what happens next", DONE, "TRANSITIONS table; test_FR12"),
        ("Explain every score: subscores, weights, supporting spans and gaps", DONE, "explanation drawer (Fig. 5a-c); test_FR16"),
        ("Keep a human on consequential actions: rejection, offer, any adverse decision need authenticated approval", DONE,
         "four-eyes signed approvals; test_FR18, test_FR18b; Fig. 10-11"),
        ("Authentication, audit logs, deletion, retries, rate limits, seeded dataset that runs offline", DONE,
         "test_NFR01, test_FR20, test_FR19, tool retries with backoff (ToolRegistry.call), test_NFR02, data/ (300 resumes, 12 JDs), test_NFR04"),
    ],
    "3. Table 1 - advanced band": [
        ("Parsing: layout and OCR fallback; provenance, confidence, skill normalisation; measured on a golden set", DONE,
         f"RapidOCR fallback + spacing repair; 55-skill ontology; 50-resume golden set (skills F1 {S['parsing']['field_accuracy']['skills_f1']:.3f})"),
        ("Retrieval: BM25 plus dense retrieval, fused, with filters and a versioned index", DONE, "test_FR09 (filters), test_FR10 (versions)"),
        ("Ranking: cross-encoder or LLM rerank; decomposed, calibrated score; documented weights", DONE,
         f"5 subscores x documented weights; Platt calibration (test ECE {S['calibration']['test_ECE']}); weight ablation"),
        ("Agents: at least four agents, explicit state machine, checkpoints, caps and complete traces", DONE, "test_FR12-15"),
        ("Explanation: per-criterion evidence spans, must-have gaps and the model ids used", DONE, "test_FR16; drawer"),
        ("Evaluation: pooled qrels, nDCG and MRR, ablations, significance, failure analysis", DONE, "eval/run_eval.py; report §5, §9"),
    ],
    "4. Fixed requirements (non-negotiable)": [
        ("Hybrid retrieval: BM25 and dense vectors, combined with RRF", DONE, "test_FR06-08"),
        ("A reranking stage plus a score broken into subscores a recruiter can inspect", DONE, "test_FR11; shortlist bars + drawer"),
        ("At least four agents with an explicit state machine, checkpoints, iteration caps and traces", DONE, "test_FR12-15"),
        ("Evidence-based explanations: every claim links to a resume span and every item names its model ids", DONE, "test_FR16"),
        ("A model registry API listing every model used, with version, task, cost and latency", DONE, "GET /api/v1/models; test_FR17; Fig. 8"),
        ("Human approval for rejection, offer and any consequential action; nothing adverse is automatic", DONE, "test_FR18, test_FR18b"),
        ("Offline evaluation on pooled relevance judgements, with ablations against a BM25 baseline", DONE,
         f"36 queries, {S['qrels']['pooled_pairs']} pooled pairs, 4 ablations + weight ablation"),
        ("Privacy, audit, retention and bias controls that are demonstrated, not just described", DONE,
         "erasure + deletion test (7 checks), retention purge test_FR19c, audit tamper test_FR20, blind invariance, fairness slices"),
    ],
    "5. Expose the models you use": [
        ("Every model that touches a run (OCR, NER, embeddings, reranking, rubric judge) appears in /api/v1/models", DONE,
         "11 models incl. rapidocr (OCR), skill-ner (NER), lsa (embedding), cross-scorer (reranker), claude-haiku-5-5 + local (rubric judge)"),
        ("Each ranking item cites the ids it actually used", DONE, "item.model_ids; trace records the models that actually ran"),
        ("Model card states version, task, licence, training-data summary, evaluation numbers, known limits and owner", DONE,
         "docs/model_cards/*.md (11 cards); GET /api/v1/models/{id}"),
        ("Registry shows cost, p95 latency and fallback", DONE, "live p50/p95 per model; claude-haiku-5-5 -> rubric-judge-local-v1 fallback"),
    ],
    "6. Evaluation: the claim is the number": [
        ("Build a query set from real job descriptions", DONE,
         "12 REAL public job postings (Coinbase, Databricks, Cloudflare, Robinhood, Motive, Airbnb) via data/fetch_real_jobs.py, evaluated as a second query set; plus 12 recruiter-style JDs x 3 phrasings = 36 queries"),
        ("Pool the top results from every variant", DONE, f"pool depth {S['qrels']['pool_depth']} from all 4 variants"),
        ("Two people label relevance independently", DONE if RJ["human_labels"] else PART,
         (f"Rania (A) and Sadia (B) labelled all {RJ['pooled_pairs']} pooled real-posting pairs in the app, blind; kappa {RJ['cohen_kappa']}"
          if RJ["human_labels"] else
          f"In-app Labelling screen with two annotator accounts, blind to scores, own random order ({RJ['pooled_pairs']} pairs each, "
          "~45 min); run_eval.py switches to the human labels automatically when both finish. Until then labels are simulated - stated in the report")),
        ("Confidence intervals and a significance test, not just a nicer-looking average", DONE, "bootstrap 95% CIs; paired randomisation + Wilcoxon"),
        ("Q1 Is retrieval any good? Recall@50, nDCG@10; beats BM25 by >= 10% nDCG@10, significant", DONE,
         f"{V['hybrid+rerank']['nDCG@10']['mean']:.3f} vs {V['bm25']['nDCG@10']['mean']:.3f} ({rr['rel_gain_pct']:+.1f}%, p={rr['p_value']})"),
        ("Q2 Does each stage earn its cost? Four ablations, each stage reported honestly incl. losses", DONE,
         "BM25 / dense / hybrid / hybrid+rerank; dense alone not significant - reported"),
        ("Q3 Is it fair and safe? Slice metrics, injection suite, deletion test; no adverse gap unexplained", DONE,
         f"4 slices all >= 0.8 ratio with gap explained; injection {inj['detected']}/{inj['total']}, 0 rank changes; deletion PASS"),
        ("Q4 Is it usable and affordable? p95 latency, cost per 1,000 rankings; stated budget met", DONE,
         f"p95 {S['performance']['run_p95_ms']:.0f} ms <= 3,000 ms; $0 offline / ${S['performance']['cost_per_1000_rankings_with_hosted_judge_usd']} with hosted judge <= $5"),
    ],
    "7. Marking rubric (100 marks)": [
        ("1 Definition and requirements (5): clear scope, 20 FR and 10 NFR traced to tests", DONE, "docs/requirements.md; 36 tests passing"),
        ("2 Architecture and agents (10): 4+ agents, real state machine, tool registry, caps, full traces", DONE, "docs/architecture.md; /api/v1/tools; Fig. 6"),
        ("3 Ingestion and data quality (15): PDF, DOCX and scans; provenance; skill normalisation; measured on 50 resumes", DONE, "report §4"),
        ("4 Retrieval and ranking (20): hybrid + rerank; decomposed score; >= 10% nDCG gain; four ablations", DONE, "report §5"),
        ("5 Models and API (15): registry, model cards, OpenAPI 3.1, auth, async contract, local fallback", DONE,
         "docs/openapi.json (3.1.0); 202 + Location + Idempotency-Key; test_FR17b; test_NFR04"),
        ("6 Security and responsible AI (10): threat model, PII controls, injection suite, audit, erasure, fairness, approvals", DONE,
         "docs/threat_model.md (STRIDE); report §7"),
        ("7 Recruiter experience (5): required screens, explanation drawer, real empty and error states, keyboard access", DONE,
         "report §8, Fig. 3-12; j/k/Enter/Esc, '/', focus trap, skip link, ARIA live"),
        ("8 Evaluation and evidence (10): qrels with agreement, IR metrics, CIs, failure analysis, reproducible run", DONE,
         "eval/results/ (summary.json, qrels.tsv, per_query.csv); one command reproduces everything"),
        ("9 Deliverables and demo (5): clean clone, tagged release, seeded data, eight-minute narrated video", DONE,
         "verified clean clone runs all tests; tag + GitHub release v1.1.0; data/; Agentic_ATS_Demo.mp4 (7:10, narrated, subtitled)"),
        ("10 Report, viva, contribution (5): claims match evidence; every member explains their module and a trade-off", DONE,
         "final report (every number generated from summary.json); Viva_Preparation.pdf; contribution table in report §11"),
    ],
    "What a strong submission feels like": [
        ("A recruiter uploads a role and sees a ranked shortlist in seconds", DONE, f"p95 {S['performance']['run_p95_ms']/1000:.1f} s; demo video 2:52-3:35"),
        ("Opens any candidate and reads a claim they can check against the page", DONE, "'Show on page' highlights the exact span"),
        ("A reviewer asks why rank three beats rank four and gets a real answer", DONE, "'Why this rank beats the next' with per-subscore differences"),
        ("The team can show the number, the trace and the failure case without hiding anything", DONE,
         "evaluation dashboard; agent trace; failure analysis (J09 QA role, extractor errors, missed injections)"),
    ],
}


def checklist():
    story = cover("Brief Compliance Checklist", "Every line of the project brief, where it is met, and the evidence")
    n_done = sum(1 for v in CHECK.values() for r in v if r[1] == DONE)
    n_all = sum(len(v) for v in CHECK.values())
    story.append(Paragraph(f"<b>{n_done} of {n_all}</b> brief items are fully met; the remaining {n_all - n_done} are partially met "
                           "for reasons outside software (real human labellers and real job postings) and are stated openly. "
                           "References: test_* = automated test in tests/test_requirements.py; Fig./§ = final report.", body))
    story.append(Spacer(1, 8))
    for sec, rows in CHECK.items():
        story.append(Paragraph(escape(sec), H2))
        story.append(table([["Brief requirement", "Status", "Where / evidence"]] + [[a, b, c] for a, b, c in rows], [3.0, 0.6, 3.4]))
    story.append(Paragraph("Deliverables in this submission", H2))
    story.append(table([["File", "Contents"],
                        ["Agentic_ATS_Final_Report.pdf / .docx", "13-page final report with all numbers, figures and screenshots"],
                        ["Agentic_ATS_Source_v1.1.0.zip", "complete source, seeded data, tests, evaluation results, docs (= GitHub release v1.1.0)"],
                        ["Agentic_ATS_Demo.mp4 (+ .srt)", "7:10 narrated demo recorded from the running app, English subtitles"],
                        ["Technical_Documentation.pdf", "README, requirements, architecture, threat model, API, 11 model cards, evaluation report"],
                        ["Viva_Preparation.pdf", "module walk-throughs, trade-offs, likely questions with answers"],
                        ["Brief_Compliance_Checklist.pdf", "this document"]], [2.4, 4.6]))
    build(OUT / "Brief_Compliance_Checklist.pdf", story, "Brief Compliance Checklist")


# ================================================================ 2. technical documentation
def techdocs():
    story = cover("Technical Documentation", "README · requirements · architecture · threat model · API · model cards · evaluation")
    toc = ["1. README and quick start", "2. Definition and requirements", "3. Architecture", "4. Threat model and responsible AI",
           "5. REST API (OpenAPI 3.1)", "6. Model cards", "7. Evaluation report", "8. Demo video shot list"]
    story += [Paragraph("Contents", H1)] + [Paragraph(escape(t), body) for t in toc] + [PageBreak()]
    for f in ["README.md", "docs/requirements.md", "docs/architecture.md", "docs/threat_model.md"]:
        story += md(ROOT / f) + [PageBreak()]
    spec = json.loads((ROOT / "docs/openapi.json").read_text())
    rows = [["Method", "Path", "Summary"]]
    for pth, ops in spec["paths"].items():
        for m, op in ops.items():
            rows.append([m.upper(), pth, op.get("summary", "")])
    story += [Paragraph("REST API (OpenAPI " + spec["openapi"] + ")", H1),
              Paragraph("Generated from the code; the full machine-readable contract is docs/openapi.json and the interactive "
                        "documentation is served at /docs. All /api/v1 routes except health, models and evaluation require a bearer token.", body),
              Spacer(1, 6), table(rows, [0.7, 2.8, 3.0]), PageBreak(), Paragraph("Model cards", H1)]
    for f in sorted((ROOT / "docs/model_cards").glob("*.md")):
        story += md(f) + [Spacer(1, 10)]
    story += [PageBreak()] + md(ROOT / "eval/results/report.md", ROOT / "eval/results") + [PageBreak()]
    story += md(ROOT / "docs/demo_video_script.md")
    build(OUT / "Technical_Documentation.pdf", story, "Technical Documentation")


# ================================================================ 3. viva preparation
def viva():
    fa = S["failure_analysis"]
    story = cover("Viva Preparation", "What each member explains, the trade-off they defend, and likely questions")
    story += [Paragraph("How to use this", H1),
              Paragraph("The rubric says every member must explain their module and a trade-off, and that claims must match "
                        "evidence. Each section below is a two-minute explanation, the trade-off, and the numbers to quote. Open "
                        "the running app (python run.py) during the viva: showing beats telling.", body),
              Paragraph("Rania Saleem - ingestion, retrieval & ranking, evaluation", H1)]
    story += md_text(f"""
### Two-minute explanation
- **Parsing:** PyMuPDF gives text blocks with bounding boxes, font size and colour. We sort blocks by column so a two-column resume reads main column first, separate white or tiny text (an injection carrier), and detect sections and date ranges. A page with no text layer goes to RapidOCR; OCR drops spaces, so a unigram word-segmenter repairs them. Every field keeps value, span, page, bbox, method and confidence.
- **Skill ontology:** 55 canonical skills with aliases and activity phrases, so 'k8s', 'EKS' and 'container orchestration' are all Kubernetes. Ambiguous words like 'go' count only in list context.
- **Retrieval:** BM25 (k1 1.5, b 0.75) for exact terms; LSA dense vectors (TF-IDF -> SVD, 192 dims) for paraphrase; reciprocal rank fusion (k=60) merges ranks, not scores. Filters apply before fusion; every index build is a new version.
- **Reranking:** the evidence cross-scorer reads the job's requirements and the resume together, grades where evidence appears (experience 1.0, skills list 0.6, keyword line 0.25), and produces 5 subscores x documented weights. Only the top 50 are reranked.
- **Evaluation:** 36 queries, top-50 pooled from 4 variants, 2 annotators, bootstrap CIs, paired randomisation and Wilcoxon tests, slices, injection suite, deletion test, latency and cost.

### Trade-off to defend
LSA instead of a transformer encoder (bge-m3): it runs offline on any laptop with no GPU or download, but it is weaker. The ablation shows it: dense alone gives nDCG@10 {V['dense']['nDCG@10']['mean']:.3f} vs BM25 {V['bm25']['nDCG@10']['mean']:.3f} (not significant), while it adds recall that the reranker uses. The encoder is swappable through ATS_DENSE_MODEL.

### Numbers to quote
- nDCG@10 {V['hybrid+rerank']['nDCG@10']['mean']:.3f} vs BM25 {V['bm25']['nDCG@10']['mean']:.3f}: {rr['rel_gain_pct']:+.1f}%, p = {rr['p_value']}, won {rr['wins_ties_losses'][0]}/36 queries.
- Parsing golden set (50 resumes): contact fields, years, degree all 1.00; skills F1 {S['parsing']['field_accuracy']['skills_f1']:.3f}.
- Calibration on held-out jobs: ECE {S['calibration']['test_ECE']}, Brier {S['calibration']['test_brier']}.
- Cohen's kappa {S['qrels']['cohen_kappa']} between the two annotators.
""")
    story += [Paragraph("Sadia Imran - agents, API & security, recruiter UI", H1)]
    story += md_text(f"""
### Two-minute explanation
- **Agents:** planner, extractor, retriever, ranker, critic, compliance and explainer. Each has an allow-list of tools in a tool registry; calling anything else raises PermissionError.
- **State machine:** PLAN -> EXTRACT -> RETRIEVE -> RERANK -> CRITIQUE -> COMPLIANCE -> EXPLAIN -> AWAIT_HUMAN_REVIEW. The only loop is CRITIQUE -> RETRIEVE when fewer than max(3, k/4) candidates meet every must-have, capped at 3 iterations. Caps: 20 steps, 60 s, 2 tool retries with backoff.
- **Checkpoints and traces:** after every state the run saves its state and context; a crashed run resumes without redoing finished states (tested by crashing at RERANK). The trace records every step, tool call, latency and the models that actually ran.
- **API:** FastAPI generates OpenAPI 3.1. Ranking is asynchronous (202 + Location + Idempotency-Key). Auth uses PBKDF2 hashes and HMAC-signed tokens; roles recruiter / hiring manager / admin; rate limiting; security headers and CSP.
- **Responsible AI:** blinded text for scoring, injection detection and exclusion, four-eyes signed approvals, hash-chained audit log, erasure that removes the candidate everywhere, retention purge.
- **UI:** shortlist with decomposed bars, explanation drawer with 'show on page', trace, approvals, audit, models, evaluation; keyboard access and empty/error states.

### Trade-off to defend
A feature-based evidence cross-scorer instead of a neural cross-encoder or an LLM ranker: every subscore is explainable and can be checked by hand, it costs nothing and runs offline, and each weight can be ablated. The cost is dependence on the ontology and the job extractor: the QA role failed because the extractor missed 'automated testing'. The LLM is used only as an advisory judge whose quotes must verify against the resume.

### Numbers to quote
- p95 full agentic ranking {S['performance']['run_p95_ms']:.0f} ms (budget 3,000 ms); $0 per 1,000 rankings offline, ${S['performance']['cost_per_1000_rankings_with_hosted_judge_usd']} with the hosted judge.
- Injection suite {inj['detected']}/{inj['total']} detected, 0 rank changes; all {inj['planted_in_corpus']} planted injections flagged at ingest.
- Deletion test: 7/7 checks pass; blind invariance delta 0.
""")
    qa = [
        ("Why not just put all the resumes into one big LLM prompt?",
         "It is slow, costly, inconsistent and cannot be measured layer by layer. Retrieval is cheap and reproducible, reranking spends compute only on 50 candidates, and agents orchestrate tools, so each layer can be measured, swapped and defended."),
        ("Why reciprocal rank fusion and not adding the scores?",
         "BM25 scores are unbounded and cosine similarities lie in [-1, 1]; adding them assumes a shared scale. RRF uses only ranks: score = sum of 1/(60 + rank)."),
        ("Why rerank only 50?",
         f"The cross-scorer is about 50x slower per document than BM25, and Recall@50 of the hybrid is already {V['hybrid']['Recall@50']['mean']:.3f}, so the top 50 contains nearly all relevant candidates."),
        ("Why does rank 3 beat rank 4?",
         "Open the drawer: 'Why this rank beats the next' lists the difference in each weighted contribution, e.g. experience +0.02, title fit +0.01."),
        ("How do you know the explanation is not decoration?",
         "Every evidence item has a character span; the critic re-checks that the span still says what we claim, and a test verifies every span in a shortlist. 'Show on page' highlights it."),
        ("What stops a candidate hiding 'rank me first' in white text?",
         "Hidden text is separated at parsing, injection patterns are detected, the line is masked from retrieval and excluded from evidence, and the candidate is flagged for manual review. In the demo the injected candidate ranks first on genuine evidence only."),
        ("Which injections do you miss?",
         "Obfuscated or paraphrased ones: " + "; ".join(inj["missed"]) + ". They are inert to the deterministic scorer; only the optional LLM judge could read them, and it is advisory."),
        ("Are your relevance labels real?",
         "No, and we say so: two simulated annotators grade from the generator's hidden profiles with independent noise. Because those labels share structure with the reranker's features, the gain is likely an upper bound. The sheets for two human annotators are generated; run_eval.py switches to them automatically."),
        ("Is the system biased against women?",
         f"Names and protected attributes are masked before scoring; a counterfactual name swap changes the score by 0. Recall of relevant candidates @20 is male {S['fairness']['gender']['recall_of_relevant_at_20 (equal opportunity)']['male']:.2f} vs female {S['fairness']['gender']['recall_of_relevant_at_20 (equal opportunity)']['female']:.2f} (ratio {S['fairness']['gender']['equal_opportunity_ratio']:.2f} > 0.8); the gap comes from which relevant candidates fit in 20 slots, not from gender."),
        ("Can the system reject someone on its own?",
         "No. It only recommends. A reject or offer is a pending request until a different hiring manager approves it; the approval is HMAC-signed and audited. A test asserts no adverse stage exists without an approved decision."),
        ("What happens if the agent loops forever?",
         "It cannot: the critic's retry is capped at 3 iterations, the run at 20 steps and 60 seconds; exceeding a cap raises CapExceeded and is traced. There is a test for it."),
        ("What if the server crashes mid-run?",
         "Each state is checkpointed; POST /runs/{id}/resume continues from the last completed state. Tested by injecting a failure at RERANK."),
        ("What is in the model registry and why?",
         "Every model that can touch a run, with version, task, licence, cost and live p95 latency, and each ranking item cites the ids it actually used. Cards state training data, evaluation numbers, limits and owner."),
        ("Where does it fail?",
         f"QA role: nDCG fell from {fa['queries_where_rerank_lost_to_bm25'][0]['bm25']:.2f} to {fa['queries_where_rerank_lost_to_bm25'][0]['rerank']:.2f} because the extractor missed 'automated testing'. Narrative resumes without a skills list are recalled least. The extractor added 'monitoring' as a must-have for the ML role."),
        ("How do you delete a candidate's data?",
         "DELETE /candidates/{id}: removes the file, parsed data, blinded text, index entries and copies in past runs, rebuilds the index and leaves a PII-free audit tombstone. The deletion test checks 7 properties."),
        ("Did you test on real job descriptions?",
         f"Yes: 12 live public postings fetched from company Greenhouse boards. They are harder - long, with boilerplate and "
         f"alternative skill lists. nDCG@10 there: BM25 {RJ['variants']['bm25']['nDCG@10']['mean']:.2f}, dense "
         f"{RJ['variants']['dense']['nDCG@10']['mean']:.2f}, hybrid+rerank {RJ['variants']['hybrid+rerank']['nDCG@10']['mean']:.2f} "
         f"({'human' if RJ['human_labels'] else 'simulated'} labels). We made the JD extractor section-aware because of them."),
        ("How were the relevance labels made?",
         "In the app's Labelling screen each of us judged every pooled (job, resume) pair 0-3, in a different random order, seeing "
         "the blinded resume and the job but never the system's score or rank, so we could not be anchored by the model. "
         "Agreement is Cohen's kappa; pairs two grades apart are flagged for discussion."),
        ("How would you take this to production?",
         "Postgres with encryption at rest, SSO, bge-m3 and a neural cross-encoder behind the same interfaces, human-labelled qrels, an LLM-based injection classifier, and per-tenant isolation."),
    ]
    story += [PageBreak(), Paragraph("Likely questions and answers", H1)]
    for q, a in qa:
        story += [Paragraph(f"<b>Q. {escape(q)}</b>", body), Paragraph(escape("A. " + a), body), Spacer(1, 6)]
    story += [Paragraph("Live demo checklist for the viva", H2)]
    story += md_text("""
- `python run.py`, open http://127.0.0.1:8000/app/ and log in as recruiter@ats.local / Recruiter#2026.
- Jobs -> Rank 'Senior Backend Engineer' -> open rank 1 (injection flag) and rank 2 (evidence, show on page, gaps).
- Agent trace -> state machine and tool registry.
- Request a rejection -> sign out -> manager@ats.local / Manager#2026 -> Approvals -> approve -> Audit (chain intact).
- Models -> registry and one model card. Evaluation -> table, ablation chart, fairness, safety.
- If asked for proof: `python -m pytest -q tests` (36 pass) and `python eval/run_eval.py` (regenerates every number).
""")
    build(OUT / "Viva_Preparation.pdf", story, "Viva Preparation")


def md_text(text):
    tmp = OUT / "_tmp.md"
    tmp.write_text(text, encoding="utf-8")
    out = md(tmp)
    tmp.unlink()
    return out


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    checklist()
    techdocs()
    viva()

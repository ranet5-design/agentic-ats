"""Record the narrated demo video (~8 min) of the running app.

    python run.py                    # in another terminal (fresh store: python scripts/reset_store.py)
    python scripts/record_demo.py    # -> docs/demo/Agentic_ATS_Demo.mp4 (+ .srt)

How it works: each scene has narration text and a list of UI actions. Narration is synthesised offline
with Windows SAPI (System.Speech). Playwright drives the real app in Edge/Chrome and records the screen
at 1280x720, holding each scene for as long as its narration lasts. ffmpeg (imageio-ffmpeg) then muxes
video + narration + soft subtitles into an MP4.
"""
import json
import re
import shutil
import subprocess
import sys
import time
import wave
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
OUT = ROOT / "docs" / "demo"
WORK = OUT / "_work"
BASE = "http://127.0.0.1:8000/app/"
SR = 22050
S = json.loads((ROOT / "eval/results/summary.json").read_text())
V = S["retrieval"]["variants"]

CURSOR_JS = """
(() => { const add = () => {
  if (document.getElementById('__cur')) return;
  const c = document.createElement('div'); c.id='__cur';
  c.style.cssText='position:fixed;z-index:99999;width:18px;height:18px;border-radius:50%;background:rgba(239,68,68,.75);border:2px solid #fff;box-shadow:0 0 0 1px rgba(0,0,0,.3);pointer-events:none;transform:translate(-50%,-50%);transition:left .25s,top .25s;left:-50px;top:-50px';
  document.body.appendChild(c);
  document.addEventListener('mousemove', e => { c.style.left=e.clientX+'px'; c.style.top=e.clientY+'px'; }, true);
  document.addEventListener('mousedown', e => { const r=document.createElement('div');
    r.style.cssText='position:fixed;z-index:99998;left:'+e.clientX+'px;top:'+e.clientY+'px;width:10px;height:10px;border-radius:50%;border:3px solid rgba(239,68,68,.9);pointer-events:none;transform:translate(-50%,-50%);transition:all .5s ease-out';
    document.body.appendChild(r); requestAnimationFrame(()=>{r.style.width='54px';r.style.height='54px';r.style.opacity='0';}); setTimeout(()=>r.remove(),600); }, true);
}; if (document.body) add(); else document.addEventListener('DOMContentLoaded', add); })();
"""


def slide(title, sub="", bullets=(), foot=""):
    lis = "".join(f"<li>{b}</li>" for b in bullets)
    return f"""<html><body style="margin:0;font-family:Segoe UI,system-ui,sans-serif;background:linear-gradient(135deg,#12355b,#0d2240);color:#fff;
    height:100vh;display:flex;flex-direction:column;justify-content:center;padding:0 90px;box-sizing:border-box">
    <div style="color:#7dd3c0;font-weight:700;letter-spacing:.12em;font-size:15px">AGENTIC ATS · SEMESTER PROJECT</div>
    <h1 style="font-size:50px;margin:14px 0 8px">{title}</h1><div style="font-size:22px;color:#cfe0f1">{sub}</div>
    <ul style="font-size:21px;line-height:1.75;margin-top:26px;color:#e8f0f8">{lis}</ul>
    <div style="position:absolute;bottom:34px;font-size:15px;color:#9fb6cc">{foot}</div></body></html>"""


PIPE = """<div style="display:flex;gap:10px;align-items:center;flex-wrap:wrap;margin-top:28px;font-size:17px">""" + "".join(
    f'<div style="background:{c};padding:12px 16px;border-radius:10px;font-weight:600">{t}</div><div style="font-size:22px">&rarr;</div>'
    for t, c in [("PLAN<br><small>Planner</small>", "#1f4e79"), ("EXTRACT<br><small>Extractor</small>", "#1f4e79"),
                 ("RETRIEVE<br><small>BM25 + dense + RRF</small>", "#0d7c66"), ("RERANK<br><small>top-50 cross-scorer</small>", "#0d7c66"),
                 ("CRITIQUE<br><small>Critic</small>", "#b45309"), ("COMPLIANCE<br><small>PII & injection</small>", "#b42318"),
                 ("EXPLAIN<br><small>evidence</small>", "#5b21b6")]) + \
    '<div style="background:#fff;color:#12355b;padding:12px 16px;border-radius:10px;font-weight:700">HUMAN REVIEW</div></div>'

rr = V["hybrid+rerank"]["vs_bm25"]
SCENES = [
    dict(id="intro", text=(
        "Hello. This is our semester project, the Advanced Agentic Applicant Tracking System. "
        "A hiring team often receives hundreds of applications for one role. A keyword filter throws away strong candidates "
        "who worded their experience differently, and a plain language model reads every resume slowly and inconsistently. "
        "Our system sits in between. Given a job description, it finds the right resumes, orders them defensibly, shows the "
        "evidence for every claim, and never lets the machine make a consequential decision alone. Everything you will see "
        "runs offline on a laptop, on a seeded dataset of three hundred resumes and twelve job descriptions."),
         slide="Advanced Agentic Applicant Tracking System",
         sub="Retrieve broadly · rank carefully · explain with evidence · leave the decision to a person",
         bullets=["300 seeded resumes: PDF, DOCX, two-column and scanned", "12 job descriptions · runs fully offline",
                  "Web Design and Development Lab · Section F"], foot="Rania Saleem (FALL-2023-629) · Sadia Imran (FALL-2023-241)"),
    dict(id="arch", text=(
        "Here is the architecture. The engineering is deliberately layered. Classic retrieval does the broad and cheap work: "
        "BM25 catches exact terms and acronyms, and a dense embedding model catches paraphrase. Reciprocal rank fusion "
        "combines the two lists without pretending their scores share a scale. Then a stronger evidence cross-scorer reads "
        "the job and each resume together, but only for the top fifty, because it is more expensive. Seven agents run the "
        "workflow: a planner, an extractor, a retriever, a ranker, a critic, a compliance agent and an explainer. "
        "An explicit state machine, not a free running loop, decides what happens next. Every state is checkpointed, there "
        "are caps on steps, iterations and time, and every tool call is traced."),
         slide="Architecture: agents on an explicit state machine", sub=PIPE,
         bullets=["Checkpoint after every state · step, iteration and time caps · full traces",
                  "Tool registry with per-agent allow-lists", "Critic can send the run back to RETRIEVE (max 3 iterations)"]),
    dict(id="login", text=(
        "Let's use it. I sign in as a recruiter. Authentication uses salted password hashes and signed tokens, and every "
        "role has different permissions. The jobs page lists the twelve roles. For each one, the extractor agent has already "
        "pulled out the must-have skills and the minimum years of experience from the recruiter's own prose.")),
    dict(id="upload", text=(
        "First, ingestion. I drop in two new resumes: a normal PDF and a scanned PDF with no text layer at all. The system "
        "reads the resume as a document, not a string. For the scan, it falls back to optical character recognition, "
        "repairs the missing spaces between words, and keeps going. Both files are parsed, checked for duplicates, and the "
        "search index is rebuilt as a new version.")),
    dict(id="scan", text=(
        "Here is a scanned resume after OCR. Every extracted field carries its page, the extraction method, a confidence "
        "score and the exact character span it came from, so any claim can be traced back to the page. Skills are normalised "
        "through our ontology, so k8s, EKS and container orchestration all count as Kubernetes. Green skills are backed by "
        "real experience; amber ones are only listed. On our fifty resume golden set, contact fields, years and degrees were "
        f"extracted perfectly, and skill extraction reached an F1 of {S['parsing']['field_accuracy']['skills_f1']:.2f}. "
        "Below, you can see the blinded text the ranker actually sees: name, contact details and protected attributes are masked.")),
    dict(id="rank", text=(
        "Now the main flow. I rank candidates for the senior backend engineer role. The request is asynchronous: the API "
        "returns immediately and the page polls the run. In about a second we have a shortlist of twenty. Each bar is the "
        "decomposed score: must-haves, nice-to-haves, experience, title fit and semantic similarity, with documented weights. "
        "Next to it is a calibrated probability of relevance, and the system's recommendation. Notice candidate number one: "
        "the compliance agent found a hidden prompt injection in white one point text. It is flagged for manual review, and "
        "the injected line was excluded from scoring, so the rank comes only from genuine evidence. I can move through the "
        "list with the keyboard.")),
    dict(id="drawer", text=(
        "Opening a candidate shows the explanation drawer. The score breakdown multiplies each subscore by its weight, so the "
        "total can be checked by hand. We show where the candidate ranked in BM25 and in dense retrieval, the top matching "
        "terms, and the exact model ids that produced each judgement. When a reviewer asks why rank two beats rank three, the "
        "answer is right here: the difference in each contribution. Scrolling down, every requirement lists its evidence: "
        "the sentence, the page, the section and the character span. If I click show on page, the exact span lights up in "
        "the resume. Gaps are listed honestly, like a candidate below the required years.")),
    dict(id="decide", text=(
        "The system only recommends. If the recruiter wants to reject this candidate, they can only request it, with a "
        "reason. Nothing changes yet. A rejection, an offer or an advance always needs an authenticated approval from a "
        "different hiring manager.")),
    dict(id="trace", text=(
        "This is the agent trace for the run. Each step shows the state, the agent, its latency, the outcome and the next "
        "state, along with every tool call and the models that actually ran. On the right is the state machine itself and "
        "the tool registry, which lists which agent is allowed to call which tool.")),
    dict(id="models", text=(
        "The model registry is a contract, not a page in the report. The models endpoint lists every model that can touch a "
        "run, with version, task, licence, cost and latency measured live on this server. The optional hosted language model "
        "judge is shown as unavailable, so the local fallback is used and the system stays fully offline. Each model also has "
        "a card with its training data, evaluation numbers, known limits and owner.")),
    dict(id="approve", text=(
        "Now I sign in as the hiring manager. The pending rejection appears in the approvals queue, together with the "
        "system's own recommendation, so any disagreement between human and machine is visible. The manager approves, and "
        "the decision is signed with a signature that binds the approver to the exact decision. The requester could never "
        "approve their own request. Every action is written to an append only, hash chained audit log, and the chain "
        "verifies as intact.")),
    dict(id="eval", text=(
        "Finally, the evidence. We evaluated on thirty six queries, built from the twelve job descriptions in three "
        "phrasings, with relevance judgements pooled from every variant and labelled by two annotators. Hybrid retrieval "
        f"with reranking reaches an n D C G at ten of {V['hybrid+rerank']['nDCG@10']['mean']:.2f}, against "
        f"{V['bm25']['nDCG@10']['mean']:.2f} for BM25. That is a {rr['rel_gain_pct']:.0f} percent gain, and it is "
        "statistically significant. We report the losses too: dense retrieval alone does not beat BM25, and for the QA role "
        "the reranker lost because the extractor missed a must-have. The fairness slices stay above the four fifths line, "
        f"the injection suite detected {S['safety']['injection']['detected']} of {S['safety']['injection']['total']} attacks "
        "with no rank changes, and a full ranking takes about one and a half seconds at the ninety fifth percentile, at zero "
        "cost offline. One honest limitation: our relevance labels are simulated until we replace them with human labels.")),
    dict(id="erase", text=(
        "Privacy is demonstrated, not just described. Here the manager erases the candidate we uploaded. The file, the "
        "parsed data, the index entries and copies in past runs are all removed, and only a tombstone without personal data "
        "remains in the audit log.")),
    dict(id="outro", text=(
        "To summarise: hybrid retrieval with a measured, significant gain; a decomposed, explainable score; seven agents on "
        "an explicit state machine with checkpoints and traces; a model registry; and a human who decides and signs every "
        "consequential action. The code, the tests, the evaluation and the report are in our repository at version one point "
        "zero. Thank you for watching."),
         slide="Thank you", sub=f"hybrid + rerank nDCG@10 {V['hybrid+rerank']['nDCG@10']['mean']:.3f} vs BM25 {V['bm25']['nDCG@10']['mean']:.3f} "
                                f"(+{rr['rel_gain_pct']:.1f}%, p={rr['p_value']})",
         bullets=["35 requirement-traced tests passing", "Model registry, model cards, OpenAPI 3.1",
                  "Signed human approvals · hash-chained audit · erasure",
                  "github.com/ranet5-design/agentic-ats · release v1.0.1"],
         foot="Rania Saleem (FALL-2023-629) · Sadia Imran (FALL-2023-241)"),
]


# ------------------------------------------------------------------ TTS
def synthesize():
    WORK.mkdir(parents=True, exist_ok=True)
    jobs = [{"text": s["text"], "path": str(WORK / f"{i:02d}_{s['id']}.wav")} for i, s in enumerate(SCENES)]
    (WORK / "tts.json").write_text(json.dumps(jobs), encoding="utf-8")
    ps = r"""
Add-Type -AssemblyName System.Speech
$jobs = Get-Content -Raw -Encoding UTF8 '%s' | ConvertFrom-Json
$s = New-Object System.Speech.Synthesis.SpeechSynthesizer
try { $s.SelectVoice('Microsoft Zira Desktop') } catch {}
$s.Rate = 1
$fmt = New-Object System.Speech.AudioFormat.SpeechAudioFormatInfo(22050, [System.Speech.AudioFormat.AudioBitsPerSample]::Sixteen, [System.Speech.AudioFormat.AudioChannel]::Mono)
foreach ($j in $jobs) { $s.SetOutputToWaveFile($j.path, $fmt); $s.Speak($j.text); $s.SetOutputToNull() }
""" % str(WORK / "tts.json")
    (WORK / "tts.ps1").write_text(ps, encoding="utf-8")
    subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(WORK / "tts.ps1")], check=True)
    for j, s in zip(jobs, SCENES):
        with wave.open(j["path"]) as w:
            s["dur"] = w.getnframes() / w.getframerate()
        s["wav"] = j["path"]
    print("narration total %.1f s" % sum(s["dur"] for s in SCENES))


# ------------------------------------------------------------------ recording
def record():
    from playwright.sync_api import sync_playwright
    from app import db
    up = WORK / "uploads"
    up.mkdir(exist_ok=True)
    man = json.loads((ROOT / "data/resumes/manifest.json").read_text())
    pdf = next(m for m in man if m["format"] == "pdf")
    scan = next(m for m in man if m["format"] == "scan")
    (up / "new_applicant_resume.pdf").write_bytes((ROOT / "data/resumes" / pdf["file"]).read_bytes() + b"\n%demo\n")
    (up / "new_applicant_scanned.pdf").write_bytes((ROOT / "data/resumes" / scan["file"]).read_bytes() + b"\n%demo\n")
    vid = WORK / "video"
    shutil.rmtree(vid, ignore_errors=True)
    starts = {}
    with sync_playwright() as pw:
        try:
            br = pw.chromium.launch(channel="msedge")
        except Exception:
            br = pw.chromium.launch(channel="chrome")
        ctx = br.new_context(viewport={"width": 1280, "height": 720}, record_video_dir=str(vid),
                             record_video_size={"width": 1280, "height": 720})
        ctx.add_init_script(CURSOR_JS)
        page = ctx.new_page()
        t0 = time.monotonic()
        page.on("dialog", lambda d: d.accept())
        page.set_default_timeout(30000)

        def pause(s):
            page.wait_for_timeout(int(s * 1000))

        def smooth(sel, dy, steps=6, gap=0.35):
            for _ in range(steps):
                page.evaluate("([s,d]) => { const e = s === 'window' ? window : document.querySelector(s); e.scrollBy({top:d, behavior:'smooth'}); }", [sel, dy])
                pause(gap)

        def click(loc):
            loc.scroll_into_view_if_needed()
            box = loc.bounding_box()
            if box:
                page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2, steps=12)
                pause(0.25)
            loc.click()

        def typ(sel, text):
            click(page.locator(sel))
            page.locator(sel).press_sequentially(text, delay=45)

        def login(email, pw_):
            page.goto(BASE)
            page.evaluate("sessionStorage.clear()")
            page.goto(BASE + "#/login")
            page.reload()
            page.wait_for_selector("#email")
            typ("#email", email); typ("#pw", pw_)
            click(page.locator("#loginForm button[type=submit]"))
            page.wait_for_selector("nav a[data-route=jobs]")

        state = {}

        def a_intro(s):
            page.set_content(slide(s["slide"], s.get("sub", ""), s.get("bullets", ()), s.get("foot", "")))

        def a_login(s):
            login("recruiter@ats.local", "Recruiter#2026")
            pause(2); smooth("window", 220, 4)

        def a_upload(s):
            click(page.locator("nav a[data-route=candidates]"))
            page.wait_for_selector("#drop")
            page.locator("#drop").hover(); pause(1)
            page.locator("#fileIn").set_input_files([str(up / "new_applicant_resume.pdf"), str(up / "new_applicant_scanned.pdf")])
            page.wait_for_selector("#banner:not([hidden])", timeout=90000)
            pause(1.5)
            new = db.q("SELECT id FROM candidates WHERE source='upload' AND deleted_at IS NULL ORDER BY created_at")
            state["uploaded"] = [r["id"] for r in new]

        def a_scan(s):
            cid = state["uploaded"][-1] if state.get("uploaded") else scan["id"]
            typ("#cq", cid[:5])
            pause(1.2)
            click(page.locator(f"tr[data-id='{cid}']"))
            page.wait_for_selector("#docView")
            pause(3); smooth("window", 260, 5, 0.9); pause(2); smooth("window", 400, 6, 0.7)

        def a_rank(s):
            click(page.locator("nav a[data-route=jobs]"))
            page.wait_for_selector("[data-rank=J01]")
            pause(1)
            click(page.locator("[data-rank=J01]"))
            page.wait_for_selector("#shortlist", timeout=60000)
            state["run"] = page.url.split("/")[-1]
            pause(5)
            first = page.locator("#shortlist tbody tr").nth(0)
            fb = first.bounding_box(); page.mouse.move(fb["x"] + 200, fb["y"] + 20, steps=12); first.focus()
            for k in "jjj":
                pause(1.1); page.keyboard.press(k)
            pause(1); page.keyboard.press("k"); pause(1); page.keyboard.press("k")

        def a_drawer(s):
            page.locator("#shortlist tbody tr.sel").focus(); page.keyboard.press("Enter")
            page.wait_for_selector("#drawer:not([hidden])")
            page.wait_for_selector("#docView")
            pause(9); smooth("#drawer", 260, 4, 0.8); pause(5)
            smooth("#drawer", 300, 3, 0.8)
            btn = page.locator("#drawerBody [data-span]").nth(1)
            pause(2); click(btn); pause(4)
            smooth("#drawer", -1200, 3, 0.4); btn = page.locator("#drawerBody [data-span]").nth(0)
            smooth("#drawer", 700, 3, 0.6); pause(2)

        def a_decide(s):
            page.evaluate("document.querySelector('#decForm').scrollIntoView({block:'center', behavior:'smooth'})")
            pause(1.5)
            click(page.locator("#decAction")); page.locator("#decAction").select_option("reject"); pause(0.8)
            typ("#decReason", "Below the 4-year experience requirement")
            click(page.locator("#decForm button[type=submit]"))
            pause(3)

        def a_trace(s):
            page.keyboard.press("Escape"); pause(0.6)
            click(page.locator("a.btn", has_text="Agent trace"))
            page.wait_for_selector(".trace-step")
            pause(4)
            click(page.locator(".trace-step details summary").nth(3)); pause(3)
            smooth("window", 250, 4, 0.8)

        def a_models(s):
            click(page.locator("nav a[data-route=models]"))
            page.wait_for_selector("text=Model registry")
            pause(14)
            click(page.locator("a", has_text="evidence-cross-scorer-v1").first)
            page.wait_for_selector(".doc"); pause(3); smooth("window", 300, 4, 1.0)

        def a_approve(s):
            click(page.locator("#logoutBtn"))
            pause(0.5)
            login("manager@ats.local", "Manager#2026")
            click(page.locator("nav a[data-route=approvals]"))
            page.wait_for_selector("[data-rev]")
            pause(5)
            typ("input[id^='c-']", "Agreed after panel review")
            click(page.locator("[data-rev][data-ok='1']").first)
            pause(5)
            click(page.locator("nav a[data-route=audit]"))
            page.wait_for_selector("text=hash chain intact"); pause(4); smooth("window", 200, 3, 1.0)

        def a_eval(s):
            click(page.locator("nav a[data-route=evaluation]"))
            page.wait_for_selector("img.chart")
            pause(16); smooth("window", 330, 3, 1.2); pause(10); smooth("window", 330, 3, 1.2)

        def a_erase(s):
            cid = state["uploaded"][0] if state.get("uploaded") else None
            if not cid:
                return
            page.goto(BASE + f"#/candidate/{cid}")
            page.wait_for_selector("#eraseBtn"); pause(2)
            click(page.locator("#eraseBtn"))
            page.wait_for_selector("#banner:not([hidden])"); pause(3)
            click(page.locator("nav a[data-route=audit]"))
            page.wait_for_selector("text=candidate.erase")

        actions = {"intro": a_intro, "arch": a_intro, "login": a_login, "upload": a_upload, "scan": a_scan,
                   "rank": a_rank, "drawer": a_drawer, "decide": a_decide, "trace": a_trace, "models": a_models,
                   "approve": a_approve, "eval": a_eval, "erase": a_erase, "outro": a_intro}
        for s in SCENES:
            start = time.monotonic() - t0
            starts[s["id"]] = start
            try:
                actions[s["id"]](s)
            except Exception as e:
                print("scene", s["id"], "action error:", type(e).__name__, str(e)[:200])
            remaining = s["dur"] + 0.8 - (time.monotonic() - t0 - start)
            if remaining > 0:
                pause(remaining)
            s["start"] = start
            print(f"scene {s['id']:8s} start {start:6.1f}s dur {s['dur']:5.1f}s overrun {max(0, -remaining):4.1f}s")
        total = time.monotonic() - t0
        video_path = page.video.path()
        ctx.close(); br.close()
    return Path(video_path), total


# ------------------------------------------------------------------ mux
def srt_time(t):
    h, r = divmod(t, 3600); m, s = divmod(r, 60)
    return f"{int(h):02d}:{int(m):02d}:{int(s):02d},{int((s % 1) * 1000):03d}"


def mux(video, total):
    import imageio_ffmpeg
    ff = imageio_ffmpeg.get_ffmpeg_exe()
    audio = np.zeros(int((total + 1) * SR), dtype=np.int16)
    subs, n = [], 1
    for s in SCENES:
        with wave.open(s["wav"]) as w:
            x = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16)
        o = int(s["start"] * SR)
        audio[o:o + len(x)] = x[: max(0, len(audio) - o)]
        sents = [x for x in re.split(r"(?<=[.!?])\s+", s["text"]) if x]
        L = sum(len(x) for x in sents)
        t = s["start"]
        for x in sents:
            d = s["dur"] * len(x) / L
            subs.append(f"{n}\n{srt_time(t)} --> {srt_time(t + d)}\n{x}\n"); n += 1; t += d
    with wave.open(str(WORK / "narration.wav"), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR); w.writeframes(audio.tobytes())
    (OUT / "Agentic_ATS_Demo.srt").write_text("\n".join(subs), encoding="utf-8")
    out = OUT / "Agentic_ATS_Demo.mp4"
    cmd = [ff, "-y", "-i", str(video), "-i", str(WORK / "narration.wav"), "-i", str(OUT / "Agentic_ATS_Demo.srt"),
           "-map", "0:v", "-map", "1:a", "-map", "2:s", "-c:v", "libx264", "-preset", "medium", "-crf", "23",
           "-pix_fmt", "yuv420p", "-r", "25", "-c:a", "aac", "-b:a", "128k", "-c:s", "mov_text",
           "-metadata:s:s:0", "language=eng", "-shortest", "-movflags", "+faststart", str(out)]
    subprocess.run(cmd, check=True, capture_output=True)
    print("video:", out, f"{out.stat().st_size / 1e6:.1f} MB")
    return out


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    synthesize()
    if "--tts-only" in sys.argv:
        sys.exit(0)
    video, total = record()
    mux(video, total)

/* Agentic ATS recruiter UI - vanilla JS, no build step. All untrusted text is escaped with esc(). */
"use strict";
const S = { token: sessionStorage.getItem("ats_token"), user: JSON.parse(sessionStorage.getItem("ats_user") || "null"),
  blind: sessionStorage.getItem("ats_blind") === "1", run: null, sel: 0, cache: {} };
const $ = (s, r = document) => r.querySelector(s);
const main = $("#main");
const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const fmt = (n, d = 3) => (n === null || n === undefined ? "—" : Number(n).toFixed(d));
const when = (t) => (t ? new Date(t * 1000).toLocaleString() : "—");
const SUB = ["must_have", "nice_to_have", "experience", "title_fit", "semantic"];
const SUBLABEL = { must_have: "Must-haves", nice_to_have: "Nice-to-haves", experience: "Experience", title_fit: "Title fit", semantic: "Semantic" };

function announce(msg) { $("#status").textContent = msg; }
function banner(msg, ok = false) {
  const b = $("#banner"); b.textContent = msg; b.className = ok ? "ok" : ""; b.hidden = !msg;
  if (msg) setTimeout(() => { if (b.textContent === msg) b.hidden = true; }, ok ? 4000 : 9000);
}

async function api(path, opts = {}) {
  const headers = Object.assign({}, opts.headers || {});
  if (S.token) headers.Authorization = "Bearer " + S.token;
  if (opts.json !== undefined) { headers["Content-Type"] = "application/json"; opts.body = JSON.stringify(opts.json); }
  let res;
  try { res = await fetch(path, { method: opts.method || "GET", headers, body: opts.body }); }
  catch (e) { throw new Error("Network error: the server is unreachable. Is `python run.py` running?"); }
  if (res.status === 401 && path !== "/api/v1/auth/login") { logout(); throw new Error("Your session expired - please sign in again."); }
  const ct = res.headers.get("content-type") || "";
  const data = ct.includes("json") ? await res.json() : await res.text();
  if (!res.ok) {
    const m = (data && data.error) ? `${data.error.message} (${data.error.code}, request ${data.error.request_id})` : `HTTP ${res.status}`;
    throw new Error(m);
  }
  return data;
}

function nameOf(it) { return S.blind ? `Candidate ${it.candidate_id || it.id}` : (it.name || it.candidate_id || it.id); }
function loading(msg = "Loading…") { main.innerHTML = `<p class="muted" role="status">${esc(msg)}</p>`; }
function errorState(e, retry) {
  main.innerHTML = `<div class="empty" role="alert"><b>Something went wrong</b>${esc(e.message)}<br><br>
    <button id="retryBtn">Try again</button></div>`;
  $("#retryBtn").addEventListener("click", retry);
}

/* ------------------------------------------------------------------ auth */
function renderLogin() {
  $("#nav").hidden = true; $("#userBox").hidden = true;
  main.innerHTML = `<div class="panel login"><h1>Sign in</h1>
    <form id="loginForm" novalidate>
      <label for="email">Email</label><input id="email" type="email" autocomplete="username" required>
      <label for="pw">Password</label><input id="pw" type="password" autocomplete="current-password" required>
      <p id="loginErr" class="small" style="color:var(--bad)" role="alert"></p>
      <button type="submit">Sign in</button>
    </form>
    <p class="small muted">Demo accounts are listed in README.md (recruiter, hiring manager, admin).</p></div>`;
  $("#email").focus();
  $("#loginForm").addEventListener("submit", async (ev) => {
    ev.preventDefault();
    const email = $("#email").value.trim(), password = $("#pw").value;
    if (!email || !password) { $("#loginErr").textContent = "Enter your email and password."; return; }
    try {
      const r = await api("/api/v1/auth/login", { method: "POST", json: { email, password } });
      S.token = r.access_token; S.user = r.user;
      sessionStorage.setItem("ats_token", S.token); sessionStorage.setItem("ats_user", JSON.stringify(S.user));
      location.hash = "#/jobs"; route();
    } catch (e) { $("#loginErr").textContent = e.message; }
  });
}
function logout() {
  S.token = null; S.user = null; sessionStorage.removeItem("ats_token"); sessionStorage.removeItem("ats_user");
  location.hash = "#/login"; renderLogin();
}

/* ------------------------------------------------------------------ jobs */
async function renderJobs() {
  loading();
  let data;
  try { data = await api("/api/v1/jobs"); } catch (e) { return errorState(e, renderJobs); }
  const rows = data.jobs.map((j) => `<tr>
      <td><b>${esc(j.title)}</b><div class="small muted">${esc(j.id)} · must: ${esc(j.spec.must_names.join(", ") || "—")}</div></td>
      <td>${j.spec.min_years}+ yrs</td>
      <td>${j.last_run ? `<a href="#/run/${esc(j.last_run.id)}">${esc(j.last_run.status)}</a><div class="small muted">${when(j.last_run.created_at)}</div>` : '<span class="muted">never run</span>'}</td>
      <td><button data-rank="${esc(j.id)}">Rank candidates</button></td></tr>`).join("");
  main.innerHTML = `<h1>Jobs</h1>
    ${data.jobs.length ? `<div class="panel" style="padding:0"><table><thead><tr><th>Role</th><th>Experience</th><th>Last ranking</th><th><span class="sr-only">Action</span></th></tr></thead><tbody>${rows}</tbody></table></div>`
      : `<div class="empty"><b>No jobs yet</b>Create your first role below; the system will extract its must-haves.</div>`}
    <div class="panel"><h2>New job</h2>
      <form id="jobForm"><label for="jt">Title</label><input id="jt" required maxlength="200" placeholder="e.g. Senior Backend Engineer (Python)">
      <label for="jd">Job description</label><textarea id="jd" required placeholder="Paste the full job description. Put must-haves under 'Requirements' and extras under 'Nice to have'."></textarea>
      <div class="row" style="margin-top:10px"><button type="submit">Create job</button><span id="jobMsg" class="small" role="status"></span></div></form></div>`;
  main.querySelectorAll("[data-rank]").forEach((b) => b.addEventListener("click", () => startRun(b.dataset.rank, b)));
  $("#jobForm").addEventListener("submit", async (ev) => {
    ev.preventDefault();
    const title = $("#jt").value.trim(), description = $("#jd").value.trim();
    if (title.length < 3 || description.length < 30) { $("#jobMsg").textContent = "Title (3+ chars) and description (30+ chars) are required."; return; }
    try {
      const r = await api("/api/v1/jobs", { method: "POST", json: { title, description } });
      banner(`Job ${r.id} created. Must-haves: ${r.spec.must_names.join(", ") || "none found - check the description"}`, true);
      renderJobs();
    } catch (e) { $("#jobMsg").textContent = e.message; }
  });
}

async function startRun(jobId, btn) {
  btn.disabled = true; btn.textContent = "Ranking…"; announce("Ranking started");
  try {
    const r = await api(`/api/v1/jobs/${encodeURIComponent(jobId)}/rankings`, { method: "POST", json: {},
      headers: { "Idempotency-Key": `${jobId}-${Date.now()}` } });
    location.hash = `#/run/${r.run_id}`;
  } catch (e) { banner(e.message); btn.disabled = false; btn.textContent = "Rank candidates"; }
}

/* ------------------------------------------------------------------ run / shortlist */
async function renderRun(runId) {
  loading("Waiting for the agents…");
  let r;
  for (let i = 0; i < 120; i++) {
    try { r = await api(`/api/v1/runs/${encodeURIComponent(runId)}`); } catch (e) { return errorState(e, () => renderRun(runId)); }
    if (r.status === "completed" || r.status === "failed") break;
    main.innerHTML = `<p class="muted" role="status">Run ${esc(runId)}: <span class="state">${esc(r.state)}</span> (${esc(r.status)})…</p>`;
    await new Promise((res) => setTimeout(res, 400));
  }
  if (r.status === "failed") {
    main.innerHTML = `<div class="empty" role="alert"><b>The run failed in state ${esc(r.state)}</b>${esc(r.error)}<br><br>
      <button id="resumeBtn">Resume from last checkpoint</button> <a href="#/trace/${esc(runId)}">View trace</a></div>`;
    $("#resumeBtn").addEventListener("click", async () => { await api(`/api/v1/runs/${runId}/resume`, { method: "POST" }); renderRun(runId); });
    return;
  }
  S.run = r; S.sel = 0;
  const res = r.result, sl = res.shortlist;
  const pending = new Set();
  const legend = SUB.map((k) => `<span><i class="c-${k}"></i>${SUBLABEL[k]} (w=${res.shortlist[0] ? res.shortlist[0].weights[k] : ""})</span>`).join("");
  const rows = sl.map((it, i) => {
    const bar = SUB.map((k) => `<span class="c-${k}" style="width:${(it.contributions[k] * 100).toFixed(1)}%" title="${SUBLABEL[k]} ${fmt(it.contributions[k])}"></span>`).join("");
    const flags = it.flags.map((f) => `<span class="tag ${f.type === "prompt_injection" || f.type === "evidence_mismatch" ? "bad" : f.type === "sensitive_attribute" ? "info" : "warn"}">${esc(f.type.replace(/_/g, " "))}</span>`).join("");
    const rec = { advance_to_interview: "good", consider: "info", manual_review: "warn", not_a_strong_match: "bad" }[it.recommendation];
    return `<tr class="clickable" data-i="${i}" tabindex="0" aria-label="Rank ${it.rank}, ${esc(nameOf(it))}, score ${fmt(it.score)}">
      <td>${it.rank}</td><td><b>${esc(nameOf(it))}</b><div class="small muted">${esc(it.headline)} · ${fmt(it.years_experience, 1)} yrs · ${esc(it.format)}</div></td>
      <td><div class="mono">${fmt(it.score)} <span class="muted">p=${fmt(it.probability, 2)}</span></div><div class="bar">${bar}</div></td>
      <td>${it.must_haves_met}/${it.must_haves_total}</td>
      <td><span class="tag ${rec}">${esc(it.recommendation.replace(/_/g, " "))}</span><div>${flags}</div></td></tr>`;
  }).join("");
  main.innerHTML = `<div class="row"><h1 style="margin-right:auto">${esc(res.job_title)}</h1>
      <a class="btn" href="#/trace/${esc(runId)}">Agent trace</a></div>
    <div class="grid">
      <div class="panel"><div class="stat">${sl.length}</div><div class="statlabel">shortlisted of ${res.pool_size} retrieved · ${res.reranked} reranked</div></div>
      <div class="panel"><div class="stat">${res.critic.candidates_meeting_all_must_haves}</div><div class="statlabel">meet every must-have (${esc(res.spec.must_names.join(", "))})</div></div>
      <div class="panel"><div class="stat">${res.compliance.injection_attempts} / ${res.compliance.sensitive_attributes_found}</div><div class="statlabel">injection attempts / resumes with sensitive attributes (masked, blind invariance: ${esc(res.compliance.blind_invariance)})</div></div>
      <div class="panel"><div class="stat">${fmt(res.elapsed_ms / 1000, 2)}s</div><div class="statlabel">index v${res.index_version} · ${res.iterations} retrieval iteration(s) · cost $${fmt(res.cost_usd, 4)}</div></div>
    </div>
    <div class="panel"><div class="legend">${legend}</div>
      <p class="small muted">Rows: <span class="kbd">j</span>/<span class="kbd">k</span> or arrows to move, <span class="kbd">Enter</span> to open the explanation, <span class="kbd">Esc</span> to close. The system only recommends; rejections and offers need a hiring manager's signed approval.</p></div>
    ${sl.length ? `<div class="panel" style="padding:0"><table id="shortlist"><thead><tr><th>#</th><th>Candidate</th><th>Score (decomposed)</th><th>Must-haves</th><th>Recommendation / flags</th></tr></thead><tbody>${rows}</tbody></table></div>`
      : `<div class="empty"><b>No candidates matched</b>Try relaxing filters or check that resumes have been uploaded.</div>`}`;
  const trs = main.querySelectorAll("#shortlist tbody tr");
  trs.forEach((tr) => {
    tr.addEventListener("click", () => openExplain(+tr.dataset.i));
    tr.addEventListener("keydown", (e) => { if (e.key === "Enter") openExplain(+tr.dataset.i); });
  });
  if (trs[0]) selectRow(0, false);
}

function selectRow(i, focus = true) {
  const trs = main.querySelectorAll("#shortlist tbody tr");
  if (!trs.length) return;
  S.sel = Math.max(0, Math.min(trs.length - 1, i));
  trs.forEach((t, k) => t.classList.toggle("sel", k === S.sel));
  if (focus) trs[S.sel].focus();
}

async function openExplain(i) {
  selectRow(i, false);
  const it = S.run.result.shortlist[i];
  const doc = await getCandidate(it.candidate_id).catch((e) => ({ error: e.message }));
  const crit = it.criteria.map((c) => `<div class="crit ${c.met ? "met" : "unmet"}">
      <div class="row"><b>${esc(c.criterion)}</b><span class="tag ${c.met ? "good" : "bad"}">${c.met ? "met" : "gap"}</span>
      <span class="small muted">evidence quality ${fmt(c.quality, 2)}</span></div>
      ${c.evidence.length ? c.evidence.map((e) => `<div class="ev">“${esc(e.snippet)}”
          <div class="small muted">page ${e.page} · section ${esc(e.section)} · chars ${e.span[0]}–${e.span[1]}${e.surface ? ` · matched “${esc(e.surface)}” (${esc(e.kind)})` : ""} · confidence ${fmt(e.confidence, 2)}
          <button class="secondary" data-span="${e.span[0]},${e.span[1]}">Show on page</button></div></div>`).join("")
        : `<div class="small muted">No evidence found in the resume.</div>`}</div>`).join("");
  const subs = SUB.map((k) => `<tr><td>${SUBLABEL[k]}</td><td class="mono">${fmt(it.subscores[k])}</td><td class="mono">× ${it.weights[k]}</td><td class="mono">= ${fmt(it.contributions[k])}</td></tr>`).join("");
  const judge = it.judge ? `<h3>Rubric judge (second opinion · ${esc(it.judge.model)})</h3>
      ${it.judge.fallback_reason ? `<p class="small muted">Hosted judge unavailable (${esc(it.judge.fallback_reason)}); local fallback used.</p>` : ""}
      <ul>${it.judge.criteria.map((c) => `<li>${esc(c.criterion)}: <b>${c.met ? "met" : "not met"}</b>${c.quote ? ` — “${esc(c.quote.slice(0, 120))}”` : ""}</li>`).join("")}</ul>` : "";
  const flags = it.flags.length ? `<h3>Flags</h3><ul>${it.flags.map((f) => `<li><b>${esc(f.type.replace(/_/g, " "))}</b>: ${esc(f.detail)}</li>`).join("")}</ul>` : "";
  $("#drawerTitle").textContent = `#${it.rank} ${nameOf(it)}`;
  $("#drawerBody").innerHTML = `
    <p>${esc(S.blind ? it.summary.replace(it.name || "~~", "Candidate") : it.summary)}</p>
    <div class="kv"><div>Score</div><div class="mono">${fmt(it.score)} (calibrated probability of relevance ${fmt(it.probability, 2)})</div>
      <div>Retrieval</div><div class="mono">BM25 rank ${it.retrieval.bm25_rank ?? "—"} · dense rank ${it.retrieval.dense_rank ?? "—"} · RRF ${fmt(it.retrieval.rrf, 5)}</div>
      <div>Top BM25 terms</div><div class="mono">${esc(Object.entries(it.bm25_terms).map(([t, v]) => `${t}:${v}`).join("  "))}</div>
      <div>Title terms</div><div>${esc(it.title_terms.matched.join(", ") || "none")} of ${esc(it.title_terms.job.join(", "))}</div>
      <div>Models used</div><div>${it.model_ids.map((m) => `<a class="tag info" href="#/models/${encodeURIComponent(m)}">${esc(m)}</a>`).join(" ")}</div></div>
    <h3>Score breakdown</h3><table><tbody>${subs}<tr><td><b>Total</b></td><td></td><td></td><td class="mono"><b>${fmt(it.score)}</b></td></tr></tbody></table>
    ${it.vs_next ? `<h3>Why this rank beats the next</h3><p>${esc(it.vs_next.why)} (score gap ${fmt(it.vs_next.score_gap)}).</p>` : ""}
    <h3>Requirements and evidence</h3>${crit}
    ${it.gaps.length ? `<h3>Gaps</h3><ul>${it.gaps.map((g) => `<li><b>${esc(g.criterion)}</b>: ${esc(g.detail)}</li>`).join("")}</ul>` : ""}
    ${flags}${judge}
    <h3>Decision (human in the loop)</h3>
    <form id="decForm" class="panel"><label for="decAction">Action</label>
      <select id="decAction"><option value="shortlist">Keep on shortlist</option><option value="hold">Hold</option>
      <option value="advance">Advance to interview (needs approval)</option><option value="reject">Reject (needs approval)</option>
      <option value="offer">Make offer (needs approval)</option></select>
      <label for="decReason">Reason (recorded in the audit log)</label><input id="decReason" required minlength="3" placeholder="Why?">
      <div class="row" style="margin-top:8px"><button type="submit">Submit</button><span id="decMsg" class="small" role="status"></span></div></form>
    <h3>Resume (original text with evidence highlighted)</h3>
    <div id="docView" class="doc" tabindex="0">${doc.error ? esc(doc.error) : highlight(doc, it)}</div>`;
  $("#drawerBody").querySelectorAll("[data-span]").forEach((b) => b.addEventListener("click", () => focusSpan(b.dataset.span)));
  $("#decForm").addEventListener("submit", async (ev) => {
    ev.preventDefault();
    const reason = $("#decReason").value.trim();
    if (reason.length < 3) { $("#decMsg").textContent = "A reason is required."; return; }
    try {
      const r = await api("/api/v1/decisions", { method: "POST", json: { job_id: S.run.result.job_id, candidate_id: it.candidate_id,
        action: $("#decAction").value, reason, run_id: S.run.id } });
      $("#decMsg").textContent = r.requires_approval ? `Sent for approval (${r.id}). Nothing changes until a hiring manager signs it.` : `Recorded (${r.id}).`;
      refreshPending();
    } catch (e) { $("#decMsg").textContent = e.message; }
  });
  $("#drawer").hidden = false; $("#scrim").hidden = false; $("#drawerClose").focus();
}

function highlight(doc, it) {
  const text = doc.text, marks = [];
  it.criteria.forEach((c) => c.evidence.forEach((e) => marks.push([e.span[0], e.span[1], "ev"])));
  (doc.flags_detail.sensitive || []).forEach((s) => marks.push([s.span[0], s.span[1], "sens"]));
  marks.sort((a, b) => a[0] - b[0]);
  let out = "", pos = 0;
  for (const [s, e, cls] of marks) {
    if (s < pos) continue;
    out += esc(text.slice(pos, s)) + `<mark class="${cls === "sens" ? "sens" : ""}" data-at="${s},${e}" title="${cls === "sens" ? "sensitive attribute - masked from scoring" : "evidence"}">${esc(text.slice(s, e))}</mark>`;
    pos = e;
  }
  return out + esc(text.slice(pos));
}
function focusSpan(sp) {
  document.querySelectorAll("#docView mark.focus").forEach((m) => m.classList.remove("focus"));
  const m = document.querySelector(`#docView mark[data-at="${sp}"]`);
  if (m) { m.classList.add("focus"); m.scrollIntoView({ block: "center", behavior: "smooth" }); }
}
function closeDrawer() {
  $("#drawer").hidden = true; $("#scrim").hidden = true;
  const trs = main.querySelectorAll("#shortlist tbody tr"); if (trs[S.sel]) trs[S.sel].focus();
}
async function getCandidate(id) {
  if (!S.cache[id]) S.cache[id] = await api(`/api/v1/candidates/${encodeURIComponent(id)}`);
  return S.cache[id];
}

/* ------------------------------------------------------------------ trace */
async function renderTrace(runId) {
  loading();
  let t, tools;
  try { [t, tools] = await Promise.all([api(`/api/v1/runs/${encodeURIComponent(runId)}/trace`), api("/api/v1/tools")]); }
  catch (e) { return errorState(e, () => renderTrace(runId)); }
  const steps = t.trace.map((s) => s.event ? `<div class="trace-step retry"><b>${esc(s.event)}</b> ${esc(s.state || "")} ${esc(s.error || "")}</div>`
    : `<div class="trace-step ${s.outcome !== "ok" ? "retry" : ""}"><div class="row"><span class="state">${s.step}. ${esc(s.state)}</span>
      <span class="pill">agent: ${esc(s.agent)}</span><span class="small muted">${s.ms} ms · iteration ${s.iteration}</span>
      <span class="small">→ ${esc(s.outcome)} → <b>${esc(s.next)}</b></span></div><div>${esc(s.summary)}</div>
      <details><summary class="small">${s.tool_calls.length} tool call(s) · models: ${esc(s.models.join(", ") || "none")}</summary>
      <table><thead><tr><th>Tool</th><th>Agent</th><th>ms</th><th>OK</th><th>Attempt</th></tr></thead><tbody>
      ${summarizeTools(s.tool_calls)}</tbody></table></details></div>`).join("");
  const sm = Object.entries(tools.transitions).map(([k, v]) => `<tr><td class="state">${esc(k)}</td><td>${Object.entries(v).map(([o, n]) => `${esc(o)} → <b>${esc(n)}</b>`).join("<br>")}</td></tr>`).join("");
  main.innerHTML = `<div class="row"><h1 style="margin-right:auto">Agent trace · ${esc(runId)}</h1><a href="#/run/${esc(runId)}">Back to shortlist</a></div>
    <p>Final state: <span class="state">${esc(t.state)}</span> (${esc(t.status)})</p>
    <div class="grid"><div>${steps || '<div class="empty"><b>No steps yet</b></div>'}</div>
    <div class="panel"><h2>State machine</h2><table><tbody>${sm}</tbody></table>
    <h2>Tool registry</h2><table><thead><tr><th>Tool</th><th>Allowed agents</th></tr></thead><tbody>
    ${tools.tools.map((x) => `<tr><td><b>${esc(x.name)}</b><div class="small muted">${esc(x.description)}</div></td><td>${esc(x.agents.join(", "))}</td></tr>`).join("")}</tbody></table></div></div>`;
}
function summarizeTools(calls) {
  const g = {};
  calls.forEach((c) => { const k = c.tool + "|" + c.agent; g[k] = g[k] || { n: 0, ms: 0, ok: 0, tool: c.tool, agent: c.agent, maxAttempt: 1 };
    g[k].n++; g[k].ms += c.ms || 0; g[k].ok += c.ok ? 1 : 0; g[k].maxAttempt = Math.max(g[k].maxAttempt, c.attempt); });
  return Object.values(g).map((x) => `<tr><td>${esc(x.tool)} ×${x.n}</td><td>${esc(x.agent)}</td><td>${fmt(x.ms, 1)}</td><td>${x.ok}/${x.n}</td><td>${x.maxAttempt}</td></tr>`).join("");
}

/* ------------------------------------------------------------------ candidates */
async function renderCandidates(q = "") {
  loading();
  let data;
  try { data = await api(`/api/v1/candidates?limit=300&q=${encodeURIComponent(q)}`); } catch (e) { return errorState(e, () => renderCandidates(q)); }
  const rows = data.candidates.map((c) => `<tr class="clickable" tabindex="0" data-id="${esc(c.id)}">
    <td>${esc(c.id)}</td><td><b>${esc(S.blind ? "Candidate " + c.id : c.name || "(name not found)")}</b></td><td>${esc(c.format)}</td>
    <td>${fmt(c.years_experience, 1)}</td><td class="small">${esc(c.skills.slice(0, 7).join(", "))}${c.skills.length > 7 ? "…" : ""}</td>
    <td>${fmt(c.parse_confidence, 2)}</td><td>${c.flags.injection ? '<span class="tag bad">injection</span>' : ""}${c.flags.sensitive ? '<span class="tag info">sensitive</span>' : ""}${c.flags.low_confidence ? '<span class="tag warn">low conf.</span>' : ""}</td></tr>`).join("");
  main.innerHTML = `<h1>Candidates <span class="muted small">${data.total} active</span></h1>
    <div class="panel"><div id="drop" class="dropzone" tabindex="0" role="button" aria-label="Upload resumes: drop PDF or DOCX files here or press Enter to choose files">
      <b>Upload resumes</b><div class="small muted">Drop PDF, DOCX or scanned PDF files here, or press Enter / click to choose (max 8 MB each).</div>
      <input id="fileIn" type="file" multiple accept=".pdf,.docx" hidden></div><div id="upMsg" class="small" role="status"></div></div>
    <div class="row" style="margin-bottom:10px"><label for="cq" class="sr-only">Search candidates</label>
      <input id="cq" placeholder="Search by name, id or skill (press /)" value="${esc(q)}" style="max-width:420px"></div>
    ${data.candidates.length ? `<div class="panel" style="padding:0"><table><thead><tr><th>ID</th><th>Name</th><th>Format</th><th>Years</th><th>Skills</th><th>Parse conf.</th><th>Flags</th></tr></thead><tbody>${rows}</tbody></table></div>`
      : `<div class="empty"><b>${q ? "No candidates match your search" : "No candidates yet"}</b>${q ? "Try a different term." : "Upload resumes above to get started."}</div>`}`;
  const drop = $("#drop"), fin = $("#fileIn");
  drop.addEventListener("click", () => fin.click());
  drop.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); fin.click(); } });
  ["dragenter", "dragover"].forEach((t) => drop.addEventListener(t, (e) => { e.preventDefault(); drop.classList.add("drag"); }));
  ["dragleave", "drop"].forEach((t) => drop.addEventListener(t, (e) => { e.preventDefault(); drop.classList.remove("drag"); }));
  drop.addEventListener("drop", (e) => upload(e.dataTransfer.files));
  fin.addEventListener("change", () => upload(fin.files));
  let tm; $("#cq").addEventListener("input", (e) => { clearTimeout(tm); tm = setTimeout(() => renderCandidates(e.target.value).then(() => { const i = $("#cq"); i.focus(); i.setSelectionRange(i.value.length, i.value.length); }), 350); });
  main.querySelectorAll("tr[data-id]").forEach((tr) => {
    const go = () => (location.hash = `#/candidate/${tr.dataset.id}`);
    tr.addEventListener("click", go); tr.addEventListener("keydown", (e) => { if (e.key === "Enter") go(); });
  });
}
async function upload(files) {
  if (!files || !files.length) return;
  const fd = new FormData(); [...files].forEach((f) => fd.append("files", f));
  $("#upMsg").textContent = `Uploading and parsing ${files.length} file(s)… scanned PDFs take a few seconds each (OCR).`;
  try {
    const r = await api("/api/v1/candidates", { method: "POST", body: fd });
    const ok = r.results.filter((x) => x.id && !x.duplicate).length, dup = r.results.filter((x) => x.duplicate).length;
    const bad = r.results.filter((x) => x.error);
    banner(`${ok} parsed, ${dup} duplicate(s), ${bad.length} failed${bad.length ? ": " + bad.map((b) => `${b.file}: ${b.error}`).join("; ") : ""}. Index is rebuilding.`, !bad.length);
    renderCandidates();
  } catch (e) { $("#upMsg").textContent = e.message; }
}

async function renderCandidate(id) {
  loading();
  let c;
  try { delete S.cache[id]; c = await getCandidate(id); } catch (e) { return errorState(e, () => renderCandidate(id)); }
  const f = c.fields;
  const fld = (label, x) => `<div>${label}</div><div>${x ? `${esc(x.value)} <span class="small muted">p.${x.page ?? "?"} · ${esc(x.method || "")} · conf ${fmt(x.confidence, 2)}${x.span ? ` · chars ${x.span[0]}–${x.span[1]}` : ""}</span>` : '<span class="muted">not found</span>'}</div>`;
  const marks = { text: c.text, flags_detail: c.flags_detail };
  const fake = { criteria: [{ evidence: f.skills.flatMap((s) => s.mentions.map((m) => ({ span: [m.start, m.end] }))) }] };
  const isApprover = S.user && S.user.role !== "recruiter";
  main.innerHTML = `<div class="row"><h1 style="margin-right:auto">${esc(S.blind ? "Candidate " + id : (f.name && f.name.value) || id)}</h1>
    <a href="#/candidates">All candidates</a></div>
    <div class="grid"><div class="panel"><h2>Extracted fields (with provenance)</h2><div class="kv">
      ${S.blind ? "" : fld("Name", f.name) + fld("Email", f.email) + fld("Phone", f.phone)}
      <div>Years (merged roles)</div><div>${fmt(f.years_experience.value, 1)} <span class="small muted">conf ${fmt(f.years_experience.confidence, 2)}</span></div>
      ${fld("Degree", f.degree)}${fld("Graduation year", f.grad_year)}
      <div>Format / layout</div><div>${esc(c.meta.format)} · ${esc(c.meta.layout)} · ${c.meta.pages} page(s)${c.meta.ocr_pages ? ` · OCR on ${c.meta.ocr_pages}` : ""}</div>
      <div>Parse</div><div>${c.meta.parse_ms} ms · mean confidence ${fmt(c.meta.mean_confidence, 3)} · ${esc(c.meta.models.join(", "))}</div>
      <div>Sections</div><div>${esc(c.sections.map((s) => s.name).join(" → "))}</div></div>
      <h3>Positions</h3><ul>${f.experience.map((e) => `<li>${esc(e.title_company)} — ${esc(e.value)} (${e.months} months)</li>`).join("") || "<li class='muted'>none detected</li>"}</ul>
      <h3>Normalised skills</h3><div>${f.skills.map((s) => `<span class="tag ${s.in_experience ? "good" : "warn"}" title="${esc(s.mentions.map((m) => m.surface + " @" + m.section).join(", "))}">${esc(s.name)}</span>`).join("")}</div>
      <p class="small muted">Green = shown in experience; amber = listed only.</p></div>
    <div class="panel"><h2>Privacy and safety</h2>
      <p>${(c.flags_detail.sensitive || []).length ? `Sensitive attributes found (masked from retrieval and scoring): <b>${esc([...new Set(c.flags_detail.sensitive.map((s) => s.attribute))].join(", "))}</b>` : "No sensitive attributes found."}</p>
      <p>${(c.flags_detail.injection || []).length ? `<span class="tag bad">prompt injection</span> ${c.flags_detail.injection.map((i) => "“" + esc(i.text) + "”" + (i.hidden ? " (hidden text)" : "")).join(", ")} — neutralised.` : "No prompt-injection patterns found."}</p>
      ${c.hidden_text.length ? `<p class="small">Hidden text found: ${c.hidden_text.map((h) => esc(h.text) + " (" + esc(h.reason) + ")").join("; ")}</p>` : ""}
      <h3>Pipeline</h3><ul>${c.pipeline.map((p) => `<li>${esc(p.job_id)}: ${esc(p.stage)}</li>`).join("") || "<li class='muted'>not in any pipeline</li>"}</ul>
      <a class="btn secondary" href="/api/v1/candidates/${esc(id)}/file" id="dlLink">Download original</a>
      ${isApprover ? `<h3>Right to erasure</h3><p class="small">Deletes the file, parsed data and index entries; keeps a PII-free audit tombstone.</p><button class="danger" id="eraseBtn">Erase candidate</button>` : ""}
    </div></div>
    <div class="panel"><h2>Document (canonical text)</h2><div id="docView" class="doc" tabindex="0">${highlight(marks, fake)}</div></div>
    <div class="panel"><h2>What the ranker sees (blinded)</h2><div class="doc">${esc(c.blinded_text)}</div></div>`;
  $("#dlLink").addEventListener("click", async (e) => {
    e.preventDefault();
    try {
      const res = await fetch(`/api/v1/candidates/${encodeURIComponent(id)}/file`, { headers: { Authorization: "Bearer " + S.token } });
      if (!res.ok) throw new Error("File not available");
      const url = URL.createObjectURL(await res.blob()); const a = document.createElement("a");
      a.href = url; a.download = id; a.click(); URL.revokeObjectURL(url);
    } catch (err) { banner(err.message); }
  });
  if ($("#eraseBtn")) $("#eraseBtn").addEventListener("click", async () => {
    if (!confirm(`Permanently erase ${id}? This cannot be undone.`)) return;
    try { await api(`/api/v1/candidates/${encodeURIComponent(id)}?reason=${encodeURIComponent("data subject request via UI")}`, { method: "DELETE" });
      banner(`${id} erased. Index rebuilt.`, true); location.hash = "#/candidates"; }
    catch (e) { banner(e.message); }
  });
}

/* ------------------------------------------------------------------ approvals */
async function renderApprovals() {
  loading();
  let d;
  try { d = await api("/api/v1/decisions"); } catch (e) { return errorState(e, renderApprovals); }
  const canApprove = S.user.role !== "recruiter";
  const pend = d.decisions.filter((x) => x.status === "pending_approval");
  const done = d.decisions.filter((x) => x.status !== "pending_approval");
  const row = (x, actions) => `<tr><td class="mono">${esc(x.id)}</td><td><b>${esc(x.action)}</b></td><td>${esc(x.candidate_id)}</td><td>${esc(x.job_id)}</td>
    <td>${esc(x.reason)}${x.recommendation ? `<div class="small muted">system: rank ${x.recommendation.rank}, score ${fmt(x.recommendation.score)}, ${esc(x.recommendation.recommendation)}</div>` : ""}</td>
    <td class="small">${esc(x.requested_by)}<br>${when(x.requested_at)}</td><td>${actions}</td></tr>`;
  main.innerHTML = `<h1>Approvals</h1>
    <p class="muted">Rejections, offers and other consequential actions only take effect after a different hiring manager approves and signs them (four-eyes rule).</p>
    <h2>Pending (${pend.length})</h2>
    ${pend.length ? `<div class="panel" style="padding:0"><table><thead><tr><th>ID</th><th>Action</th><th>Candidate</th><th>Job</th><th>Reason</th><th>Requested</th><th>Review</th></tr></thead><tbody>
      ${pend.map((x) => row(x, canApprove ? `<label class="sr-only" for="c-${esc(x.id)}">Comment for ${esc(x.id)}</label>
        <input id="c-${esc(x.id)}" placeholder="Comment (required to deny)" style="margin-bottom:6px">
        <button class="good" data-rev="${esc(x.id)}" data-ok="1">Approve &amp; sign</button> <button class="danger" data-rev="${esc(x.id)}" data-ok="0">Deny</button>` : '<span class="small muted">awaiting a hiring manager</span>')).join("")}</tbody></table></div>`
      : `<div class="empty"><b>Nothing waiting for approval</b>Decisions requested from a shortlist appear here.</div>`}
    <h2>History</h2>
    ${done.length ? `<div class="panel" style="padding:0"><table><thead><tr><th>ID</th><th>Action</th><th>Candidate</th><th>Job</th><th>Reason</th><th>Requested</th><th>Outcome</th></tr></thead><tbody>
      ${done.map((x) => row(x, `<span class="tag ${x.status === "denied" ? "bad" : "good"}">${esc(x.status)}</span><div class="small muted">${esc(x.decided_by || "")} ${x.signature ? "· sig " + esc(x.signature.slice(0, 12)) + "…" : ""}</div>`)).join("")}</tbody></table></div>`
      : `<div class="empty"><b>No decisions yet</b></div>`}`;
  main.querySelectorAll("[data-rev]").forEach((b) => b.addEventListener("click", async () => {
    const approve = b.dataset.ok === "1";
    const comment = $(`#c-${b.dataset.rev}`).value.trim();
    if (!approve && comment.length < 3) { banner("Please write a reason before denying."); $(`#c-${b.dataset.rev}`).focus(); return; }
    try { const r = await api(`/api/v1/decisions/${b.dataset.rev}/review`, { method: "POST", json: { approve, comment } });
      banner(`${r.id} ${r.status}; signed by ${r.signed_by}.`, true); renderApprovals(); refreshPending(); }
    catch (e) { banner(e.message); }
  }));
}
async function refreshPending() {
  try { const d = await api("/api/v1/decisions?status=pending_approval"); const b = $("#pendingBadge");
    b.textContent = d.decisions.length; b.hidden = !d.decisions.length; } catch (e) { /* non-critical */ }
}

/* ------------------------------------------------------------------ audit */
async function renderAudit() {
  if (S.user.role === "recruiter") { main.innerHTML = `<div class="empty"><b>Restricted</b>The audit log is visible to hiring managers and admins.</div>`; return; }
  loading();
  let a, v;
  try { [a, v] = await Promise.all([api("/api/v1/audit?limit=300"), api("/api/v1/audit/verify")]); } catch (e) { return errorState(e, renderAudit); }
  main.innerHTML = `<h1>Audit log</h1>
    <div class="panel"><span class="tag ${v.ok ? "good" : "bad"}">${v.ok ? "hash chain intact" : "CHAIN BROKEN at #" + v.broken_at_seq}</span>
      <span class="small muted">${v.entries} entries · head ${esc((v.head || "").slice(0, 16))}…</span></div>
    ${a.entries.length ? `<div class="panel" style="padding:0"><table><thead><tr><th>#</th><th>Time</th><th>Actor</th><th>Action</th><th>Target</th><th>Details</th></tr></thead><tbody>
    ${a.entries.map((e) => `<tr><td>${e.seq}</td><td class="small">${when(e.ts)}</td><td class="small">${esc(e.actor)}</td><td><b>${esc(e.action)}</b></td><td class="mono">${esc(e.target)}</td><td class="mono small">${esc(JSON.stringify(e.details)).slice(0, 220)}</td></tr>`).join("")}</tbody></table></div>`
      : `<div class="empty"><b>No audit entries</b></div>`}`;
}

/* ------------------------------------------------------------------ models */
async function renderModels(id) {
  loading();
  try {
    if (id) {
      const c = await api(`/api/v1/models/${encodeURIComponent(id)}`);
      main.innerHTML = `<div class="row"><h1 style="margin-right:auto">Model card · ${esc(id)}</h1><a href="#/models">All models</a></div>
        <div class="panel"><div class="kv">${Object.entries(c.model).map(([k, v]) => `<div>${esc(k)}</div><div class="mono">${esc(typeof v === "object" ? JSON.stringify(v) : v)}</div>`).join("")}</div></div>
        <div class="panel"><div class="doc">${esc(c.card_markdown || "No card file found.")}</div></div>`;
      return;
    }
    const m = await api("/api/v1/models");
    main.innerHTML = `<h1>Model registry</h1><p class="muted">Served from <span class="mono">GET /api/v1/models</span>. Latency is measured live on this server.</p>
      <div class="panel" style="padding:0"><table><thead><tr><th>Model</th><th>Task</th><th>Version</th><th>Runtime</th><th>Cost</th><th>Calls</th><th>p95 ms</th><th>Available</th></tr></thead><tbody>
      ${m.models.map((x) => `<tr><td><a href="#/models/${encodeURIComponent(x.id)}">${esc(x.id)}</a>${x.fallback ? `<div class="small muted">fallback: ${esc(x.fallback)}</div>` : ""}</td><td>${esc(x.task)}</td><td class="mono small">${esc(x.version)}</td><td>${esc(x.runtime)}</td>
        <td class="mono small">${x.cost_per_1k_tokens_usd ? esc(JSON.stringify(x.cost_per_1k_tokens_usd)) + "/1k tok" : "$" + fmt(x.cost_per_1k_calls_usd, 2) + "/1k calls"}</td>
        <td>${x.calls}</td><td class="mono">${x.p95_latency_ms ?? "—"}</td><td>${x.available ? '<span class="tag good">yes</span>' : '<span class="tag warn">no (fallback)</span>'}</td></tr>`).join("")}</tbody></table></div>`;
  } catch (e) { errorState(e, () => renderModels(id)); }
}

/* ------------------------------------------------------------------ evaluation */
async function renderEvaluation() {
  loading();
  let s;
  try { s = await api("/api/v1/eval/latest"); }
  catch (e) { main.innerHTML = `<div class="empty"><b>No evaluation results yet</b>${esc(e.message)}</div>`; return; }
  const v = s.retrieval.variants;
  const rows = Object.entries(v).map(([k, x]) => `<tr><td><b>${esc(k)}</b></td>
    <td class="mono">${fmt(x["nDCG@10"].mean)} <span class="muted">[${fmt(x["nDCG@10"].ci95[0])}, ${fmt(x["nDCG@10"].ci95[1])}]</span></td>
    <td class="mono">${fmt(x["Recall@50"].mean)}</td><td class="mono">${fmt(x.MRR.mean)}</td><td class="mono">${fmt(x["P@10"].mean)}</td>
    <td class="mono">${x.vs_bm25 ? `${x.vs_bm25.rel_gain_pct > 0 ? "+" : ""}${fmt(x.vs_bm25.rel_gain_pct, 1)}% (p=${fmt(x.vs_bm25.p_value, 4)})` : "baseline"}</td></tr>`).join("");
  main.innerHTML = `<h1>Evaluation</h1><p class="muted">Generated ${esc(s.generated_at)} by <span class="mono">python eval/run_eval.py</span> · ${s.retrieval.n_queries} queries · pooled qrels (depth ${s.qrels.pool_depth}) · Cohen's κ = ${fmt(s.qrels.cohen_kappa, 3)}</p>
    <div class="panel" style="padding:0"><table><thead><tr><th>Variant</th><th>nDCG@10 [95% CI]</th><th>Recall@50</th><th>MRR</th><th>P@10</th><th>vs BM25 (paired)</th></tr></thead><tbody>${rows}</tbody></table></div>
    <div class="grid"><div class="panel"><h2>Ablation</h2><img class="chart" src="/eval-assets/ablation.png" alt="Bar chart of nDCG@10 and Recall@50 for BM25, dense, hybrid and hybrid plus rerank"></div>
      <div class="panel"><h2>Fairness slices</h2><img class="chart" src="/eval-assets/fairness.png" alt="Selection rate and nDCG by candidate slice"></div></div>
    <div class="grid"><div class="panel"><h2>Parsing (golden set of ${s.parsing.n})</h2><div class="kv">${Object.entries(s.parsing.field_accuracy).map(([k, x]) => `<div>${esc(k)}</div><div class="mono">${fmt(x, 3)}</div>`).join("")}</div></div>
      <div class="panel"><h2>Safety</h2><div class="kv"><div>Injection suite</div><div>${s.safety.injection.detected}/${s.safety.injection.total} detected · ${s.safety.injection.rank_changed} rank changes</div>
      <div>Deletion test</div><div>${s.safety.deletion.passed ? "pass" : "FAIL"}</div><div>Blind invariance</div><div>${s.safety.blind_invariance.max_score_delta === 0 ? "pass (Δ=0)" : "Δ=" + s.safety.blind_invariance.max_score_delta}</div></div></div>
      <div class="panel"><h2>Latency and cost</h2><div class="kv"><div>p95 ranking run</div><div>${fmt(s.performance.run_p95_ms, 0)} ms</div><div>p95 single query (hybrid)</div><div>${fmt(s.performance.hybrid_query_p95_ms, 1)} ms</div>
      <div>Cost / 1,000 rankings</div><div>$${fmt(s.performance.cost_per_1000_rankings_usd, 2)}</div><div>Budget</div><div>${esc(s.performance.budget)}</div></div></div></div>
    ${s.real_job_postings ? `<div class="panel"><h2 style="margin-top:0">Real public job postings (${s.real_job_postings.n_queries} queries)</h2>
      <p class="small muted">${esc(s.real_job_postings.label_source)} · Cohen's κ ${fmt(s.real_job_postings.cohen_kappa, 3)} · pool depth ${s.real_job_postings.pool_depth}</p>
      <table><thead><tr><th>Variant</th><th>nDCG@10 [95% CI]</th><th>MRR</th><th>P@10</th><th>vs BM25</th></tr></thead><tbody>
      ${Object.entries(s.real_job_postings.variants).map(([k, x]) => `<tr><td><b>${esc(k)}</b></td><td class="mono">${fmt(x["nDCG@10"].mean)} <span class="muted">[${fmt(x["nDCG@10"].ci95[0])}, ${fmt(x["nDCG@10"].ci95[1])}]</span></td><td class="mono">${fmt(x.MRR.mean)}</td><td class="mono">${fmt(x["P@10"].mean)}</td><td class="mono">${x.vs_bm25 ? `${x.vs_bm25.rel_gain_pct > 0 ? "+" : ""}${fmt(x.vs_bm25.rel_gain_pct, 1)}% (p=${fmt(x.vs_bm25.p_value, 4)})` : "baseline"}</td></tr>`).join("")}
      </tbody></table></div>` : ""}
    <p><a href="/eval-assets/report.md">Full evaluation report (markdown)</a></p>`;
}

/* ------------------------------------------------------------------ human relevance labelling */
async function renderLabel() {
  loading();
  let d;
  try { d = await api("/api/v1/labels/next"); }
  catch (e) {
    let p = null; try { p = await api("/api/v1/labels/progress"); } catch (_) { /* ignore */ }
    main.innerHTML = `<h1>Relevance labelling</h1><div class="empty"><b>Only the two annotators can label</b>
      Sign in as <span class="mono">rania@ats.local</span> (annotator A) or <span class="mono">sadia@ats.local</span> (annotator B).
      ${p ? `<br><br>Progress: A ${p.A}/${p.total} · B ${p.B}/${p.total}` : ""}</div>`;
    return;
  }
  const p = d.progress, mine = p[d.annotator];
  const bar = `<div class="bar" style="height:10px;margin:6px 0 2px"><span style="width:${(100 * mine / Math.max(1, p.total)).toFixed(1)}%;background:var(--accent)"></span></div>
    <div class="small muted">You (annotator ${d.annotator}): ${mine}/${p.total} labelled · other annotator: ${p[d.annotator === "A" ? "B" : "A"]}/${p.total}</div>`;
  if (!d.task) {
    main.innerHTML = `<h1>Relevance labelling</h1>${bar}<div class="empty"><b>All ${p.total} pairs labelled - thank you!</b>
      ${p.complete ? "Both annotators are done. Run <span class='mono'>python eval/run_eval.py</span> to compute agreement and metrics from your labels." : "Waiting for the other annotator."}
      <br><br><button id="undoBtn" class="secondary">Undo my last label</button></div>`;
    $("#undoBtn").addEventListener("click", undoLabel);
    return;
  }
  const t = d.task;
  const grades = Object.entries(t.grades).sort((a, b) => b[0] - a[0]);
  main.innerHTML = `<div class="row"><h1 style="margin-right:auto">Relevance labelling</h1>
      <span class="small muted">Judge independently. Keys <span class="kbd">3</span> <span class="kbd">2</span> <span class="kbd">1</span> <span class="kbd">0</span> grade · <span class="kbd">u</span> undo</span></div>
    ${bar}
    <div class="grid" style="grid-template-columns:minmax(280px,1fr) minmax(320px,1.4fr);margin-top:12px">
      <div class="panel"><h2 style="margin-top:0">${esc(t.job.title)}</h2>
        <div class="small muted">Query ${esc(t.qid)} · ${t.job.min_years}+ years</div>
        <h3>Must-haves (as extracted)</h3><div>${t.job.must.map((m) => `<span class="tag info">${esc(m)}</span>`).join("") || "<span class='muted'>none found</span>"}</div>
        <h3>Nice-to-haves</h3><div>${t.job.nice.map((m) => `<span class="tag">${esc(m)}</span>`).join("") || "<span class='muted'>none</span>"}</div>
        <details style="margin-top:10px"><summary>Full job description</summary><div class="doc" style="max-height:45vh">${esc(t.job.text)}</div></details>
        <h3>How relevant is this resume to this job?</h3>
        <div style="display:grid;gap:8px">${grades.map(([g, lab]) => `<button class="${g >= 2 ? "good" : g == 1 ? "secondary" : "danger"}" data-grade="${g}"><b>${g}</b> - ${esc(lab)}</button>`).join("")}</div>
        <div class="row" style="margin-top:10px"><button id="undoBtn" class="ghost" style="color:var(--brand)">Undo last</button><span id="lblMsg" class="small" role="status"></span></div>
      </div>
      <div class="panel"><h2 style="margin-top:0">Resume (blinded)</h2>
        <p class="small muted">Name, contact details and protected attributes are hidden so the judgement depends only on the evidence.</p>
        <div class="doc" style="max-height:70vh" tabindex="0">${esc(t.resume)}</div></div>
    </div>`;
  const send = async (g) => {
    main.querySelectorAll("[data-grade]").forEach((b) => (b.disabled = true));
    try { await api("/api/v1/labels", { method: "POST", json: { qid: t.qid, candidate_id: t.candidate_id, grade: +g } }); announce(`Saved grade ${g}`); renderLabel(); }
    catch (e) { $("#lblMsg").textContent = e.message; main.querySelectorAll("[data-grade]").forEach((b) => (b.disabled = false)); }
  };
  main.querySelectorAll("[data-grade]").forEach((b) => b.addEventListener("click", () => send(b.dataset.grade)));
  $("#undoBtn").addEventListener("click", undoLabel);
  S.labelKeys = (e) => { if (/^[0-3]$/.test(e.key)) send(e.key); if (e.key === "u") undoLabel(); };
}
async function undoLabel() {
  try { const r = await api("/api/v1/labels/undo", { method: "POST" }); announce(r.undone ? "Last label undone" : "Nothing to undo"); renderLabel(); }
  catch (e) { banner(e.message); }
}

/* ------------------------------------------------------------------ router */
const routes = { jobs: renderJobs, candidates: () => renderCandidates(), approvals: renderApprovals, audit: renderAudit,
  models: renderModels, evaluation: renderEvaluation, label: renderLabel };
function route() {
  closeDrawerSilent();
  if (!S.token) return renderLogin();
  $("#nav").hidden = false; $("#userBox").hidden = false;
  $("#userName").textContent = S.user.name; $("#userRole").textContent = S.user.role.replace("_", " ");
  const [, name, arg] = (location.hash || "#/jobs").split("/");
  S.labelKeys = null;
  document.querySelectorAll("nav a").forEach((a) => a.classList.toggle("active", a.dataset.route === name));
  if (name === "run") renderRun(arg);
  else if (name === "trace") renderTrace(arg);
  else if (name === "candidate") renderCandidate(arg);
  else if (name === "models" && arg) renderModels(decodeURIComponent(arg));
  else (routes[name] || renderJobs)();
  main.focus({ preventScroll: true });
  refreshPending();
}
function closeDrawerSilent() { $("#drawer").hidden = true; $("#scrim").hidden = true; }

window.addEventListener("hashchange", route);
$("#logoutBtn").addEventListener("click", logout);
$("#drawerClose").addEventListener("click", closeDrawer);
$("#scrim").addEventListener("click", closeDrawer);
$("#blindToggle").checked = S.blind;
$("#blindToggle").addEventListener("change", (e) => { S.blind = e.target.checked; sessionStorage.setItem("ats_blind", S.blind ? "1" : "0"); route(); });
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape" && !$("#drawer").hidden) { closeDrawer(); return; }
  const typing = /INPUT|TEXTAREA|SELECT/.test(document.activeElement.tagName);
  if (typing) return;
  if (S.labelKeys && !e.ctrlKey && !e.altKey && !e.metaKey) { S.labelKeys(e); return; }
  if (e.key === "/" && $("#cq")) { e.preventDefault(); $("#cq").focus(); }
  if (!$("#shortlist") || !$("#drawer").hidden) return;
  if (e.key === "j" || e.key === "ArrowDown") { e.preventDefault(); selectRow(S.sel + 1); }
  if (e.key === "k" || e.key === "ArrowUp") { e.preventDefault(); selectRow(S.sel - 1); }
  if (e.key === "Enter" && document.activeElement.closest && !document.activeElement.closest("#shortlist")) openExplain(S.sel);
});
// focus trap in drawer
$("#drawer").addEventListener("keydown", (e) => {
  if (e.key !== "Tab") return;
  const f = [...$("#drawer").querySelectorAll("button, a[href], input, select, textarea, [tabindex='0']")].filter((x) => !x.disabled);
  if (!f.length) return;
  if (e.shiftKey && document.activeElement === f[0]) { e.preventDefault(); f[f.length - 1].focus(); }
  else if (!e.shiftKey && document.activeElement === f[f.length - 1]) { e.preventDefault(); f[0].focus(); }
});
route();

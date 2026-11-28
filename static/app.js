// Editorial Studio: a small single-page app with two screens.
//   #/new          -> topic form + live 4-agent pipeline progress
//   #/article/<id> -> article workspace (preview/edit, brief, SEO, critic, telemetry, export)

const view = document.getElementById("view");

const STAGES = [
  { agent: "researcher", label: "Researching", hint: "Intent, keywords & facts" },
  { agent: "outliner", label: "Outlining", hint: "Structure, meta & FAQ" },
  { agent: "writer", label: "Drafting", hint: "Long-form article" },
  { agent: "critic", label: "Reviewing", hint: "Score & feedback" },
];

const RUBRIC_MAX = {
  keyword_placement: 20,
  readability: 20,
  factual_consistency: 30,
  structure_and_formatting: 15,
  zero_fluff: 15,
};

const SUMMARY_LABELS = { english: "English", roman_urdu: "Roman Urdu", bilingual: "Bilingual (English + Roman Urdu)" };

// The current generation run lives outside the view, so leaving the "New"
// screen and coming back still shows its progress.
let run = null;
// The article open in the workspace, plus editor state.
let current = null;
let editor = { mode: "preview", dirty: false, tab: "article" };

// ---------- small helpers ----------

function esc(value) {
  return String(value ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
}

function renderMarkdown(markdown) {
  // Sanitised because the text comes from an LLM that may have read web pages.
  return DOMPurify.sanitize(marked.parse(markdown || "", { gfm: true }));
}

function fmtMs(ms) {
  return ms >= 1000 ? `${(ms / 1000).toFixed(1)}s` : `${ms}ms`;
}

function fmtNum(n) {
  return Number(n || 0).toLocaleString();
}

function fmtDate(iso) {
  return new Date(iso).toLocaleString(undefined, { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" });
}

function scoreClass(score) {
  if (score == null) return "bg-zinc-100 text-zinc-500";
  if (score >= 80) return "bg-emerald-50 text-emerald-700 ring-1 ring-emerald-200";
  if (score >= 60) return "bg-amber-50 text-amber-700 ring-1 ring-amber-200";
  return "bg-rose-50 text-rose-700 ring-1 ring-rose-200";
}

function statusClass(status) {
  return {
    draft: "bg-zinc-100 text-zinc-600",
    approved: "bg-sky-50 text-sky-700",
    published: "bg-emerald-50 text-emerald-700",
  }[status] || "bg-zinc-100 text-zinc-600";
}

function toast(message, kind = "error") {
  const el = document.getElementById("toast");
  el.innerHTML = `<span>${esc(message)}</span><span aria-hidden="true" class="text-base leading-none opacity-70">×</span>`;
  el.setAttribute("aria-label", `${message}. Click to close`);
  el.className = `fixed bottom-5 right-5 max-w-sm flex items-center gap-3 rounded-lg px-4 py-3 text-sm text-left shadow-lg cursor-pointer transition ${
    kind === "error" ? "bg-rose-600 text-white hover:bg-rose-700" : "bg-zinc-900 text-white hover:bg-zinc-700"
  }`;
  clearTimeout(toast.timer);
  toast.timer = setTimeout(hideToast, 4000);
}

function hideToast() {
  clearTimeout(toast.timer);
  document.getElementById("toast").classList.add("hidden");
}

function errorDetail(body, fallback) {
  // FastAPI sends a string for our errors and a list for validation errors.
  if (!body || body.detail == null) return fallback;
  if (typeof body.detail === "string") return body.detail;
  if (Array.isArray(body.detail)) {
    return body.detail.map((d) => `${d.loc.slice(1).join(".")}: ${d.msg}`).join("; ");
  }
  return JSON.stringify(body.detail);
}

async function api(path, options = {}) {
  const res = await fetch(path, { headers: { "Content-Type": "application/json" }, ...options });
  const body = await res.json().catch(() => null);
  if (!res.ok) throw new Error(errorDetail(body, `${res.status} ${res.statusText}`));
  return body;
}

// ---------- sidebar ----------

async function loadArticleList() {
  const list = document.getElementById("article-list");
  try {
    const articles = await api("/api/articles");
    if (!articles.length) {
      list.innerHTML = `<p class="px-2 py-3 text-sm text-zinc-400">No articles yet.</p>`;
      return;
    }
    list.innerHTML = articles.map((a) => `
      <a href="#/article/${a.id}" data-id="${a.id}"
         class="article-link block rounded-lg px-3 py-2.5 hover:bg-zinc-100 transition">
        <div class="text-sm font-medium leading-snug line-clamp-2">${esc(a.meta_title || a.topic)}</div>
        <div class="mt-1.5 flex items-center gap-1.5 text-[11px]">
          <span class="rounded px-1.5 py-0.5 font-medium ${statusClass(a.status)}">${esc(a.status)}</span>
          <span class="rounded px-1.5 py-0.5 font-medium ${scoreClass(a.quality_score)}">${a.quality_score ?? "–"}</span>
          <span class="text-zinc-400 ml-auto">${fmtDate(a.created_at)}</span>
        </div>
      </a>`).join("");
    highlightActive();
  } catch (error) {
    list.innerHTML = `<p class="px-2 py-3 text-sm text-rose-600">Could not load articles: ${esc(error.message)}</p>`;
  }
}

function highlightActive() {
  const id = current && location.hash.startsWith("#/article/") ? current.id : null;
  document.querySelectorAll(".article-link").forEach((link) => {
    link.classList.toggle("bg-zinc-100", link.dataset.id === id);
  });
}

// ---------- router ----------

function route() {
  const match = location.hash.match(/^#\/article\/([0-9a-f-]{36})$/);
  if (match) {
    renderArticle(match[1]);
  } else {
    current = null;
    renderNew();
    highlightActive();
  }
}

// ---------- screen 1: new article + live pipeline ----------

function renderNew() {
  const busy = run && run.status === "running";
  view.innerHTML = `
    <div class="max-w-4xl mx-auto px-8 py-10">
      <h1 class="text-2xl font-semibold tracking-tight">New article</h1>
      <p class="text-sm text-zinc-500 mt-1">Four agents research, outline, write and review your article. Scores under 80 get one automatic revision.</p>

      <form id="generate-form" class="mt-8 grid grid-cols-2 gap-5 rounded-xl border border-zinc-200 bg-white p-6">
        <label class="col-span-2 block">
          <span class="text-sm font-medium">Topic <span class="text-rose-500">*</span></span>
          <input name="topic" required minlength="3" maxlength="200" placeholder="e.g. How solar net metering works in Pakistan"
                 class="mt-1.5 w-full rounded-lg border border-zinc-300 px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-zinc-900/10 focus:border-zinc-400">
        </label>
        <label class="block">
          <span class="text-sm font-medium">Target keyword</span>
          <input name="target_keyword" maxlength="100" placeholder="Optional: the researcher picks one if empty"
                 class="mt-1.5 w-full rounded-lg border border-zinc-300 px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-zinc-900/10 focus:border-zinc-400">
        </label>
        <label class="block">
          <span class="text-sm font-medium">Summary language</span>
          <select name="summary_mode" class="mt-1.5 w-full rounded-lg border border-zinc-300 px-3 py-2 text-sm bg-white">
            <option value="english">English</option>
            <option value="roman_urdu">Roman Urdu</option>
            <option value="bilingual">Bilingual (English + Roman Urdu)</option>
          </select>
        </label>
        <label class="block">
          <span class="text-sm font-medium">Target audience</span>
          <input name="target_audience" maxlength="200" value="General readers"
                 class="mt-1.5 w-full rounded-lg border border-zinc-300 px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-zinc-900/10 focus:border-zinc-400">
        </label>
        <label class="block">
          <span class="text-sm font-medium">Tone</span>
          <input name="tone" maxlength="100" value="Clear, friendly and authoritative"
                 class="mt-1.5 w-full rounded-lg border border-zinc-300 px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-zinc-900/10 focus:border-zinc-400">
        </label>
        <label class="col-span-2 block">
          <span class="text-sm font-medium">Reference URLs</span>
          <span class="text-xs text-zinc-400 ml-1">optional, up to 3, one per line</span>
          <textarea name="reference_urls" rows="3" placeholder="https://example.com/source-article"
                    class="mt-1.5 w-full rounded-lg border border-zinc-300 px-3 py-2 text-sm font-mono focus:outline-none focus:ring-2 focus:ring-zinc-900/10 focus:border-zinc-400"></textarea>
        </label>
        <div class="col-span-2 flex justify-end">
          <button type="submit" ${busy ? "disabled" : ""}
                  class="rounded-lg bg-zinc-900 text-white text-sm font-medium px-5 py-2.5 hover:bg-zinc-700 disabled:opacity-40 disabled:cursor-not-allowed transition">
            ${busy ? "Pipeline running…" : "Generate article"}
          </button>
        </div>
      </form>

      <section id="progress" class="mt-8"></section>
    </div>`;

  document.getElementById("generate-form").addEventListener("submit", onGenerateSubmit);
  renderProgress();
}

function onGenerateSubmit(event) {
  event.preventDefault();
  if (run && run.status === "running") return;
  const form = new FormData(event.target);
  const urls = String(form.get("reference_urls") || "")
    .split("\n").map((u) => u.trim()).filter(Boolean);
  if (urls.length > 3) {
    toast("Please add at most 3 reference URLs.");
    return;
  }
  startGeneration({
    topic: form.get("topic").trim(),
    target_keyword: form.get("target_keyword").trim() || null,
    target_audience: form.get("target_audience").trim() || "General readers",
    tone: form.get("tone").trim() || "Clear, friendly and authoritative",
    summary_mode: form.get("summary_mode"),
    reference_urls: urls,
  });
}

function newRun(topic) {
  const steps = {};
  STAGES.forEach((s) => { steps[s.agent] = { status: "waiting", pass: 1, results: [] }; });
  return { status: "running", topic, articleId: null, steps, log: [], result: null, error: null, startedAt: Date.now() };
}

async function startGeneration(payload) {
  run = newRun(payload.topic);
  renderNew();
  try {
    const res = await fetch("/api/generate", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    if (!res.ok) {
      const body = await res.json().catch(() => null);
      throw new Error(errorDetail(body, `${res.status} ${res.statusText}`));
    }
    await readEventStream(res, handleEvent);
    if (run.status === "running") {
      run.status = "error";
      run.error = "The connection closed before the pipeline finished.";
    }
  } catch (error) {
    run.status = "error";
    run.error = error.message;
  }
  if (document.getElementById("progress")) renderNew();
  loadArticleList();
}

async function readEventStream(response, onEvent) {
  // Server-Sent Events over a POST request: read chunks and split on blank lines.
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  while (true) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    let boundary;
    while ((boundary = buffer.indexOf("\n\n")) >= 0) {
      const chunk = buffer.slice(0, boundary);
      buffer = buffer.slice(boundary + 2);
      const dataLine = chunk.split("\n").find((line) => line.startsWith("data: "));
      if (dataLine) onEvent(JSON.parse(dataLine.slice(6)));
    }
  }
}

function handleEvent(event) {
  const label = (agent) => STAGES.find((s) => s.agent === agent)?.label || agent;
  switch (event.type) {
    case "created":
      run.articleId = event.article_id;
      loadArticleList();
      break;
    case "agent_started": {
      const step = run.steps[event.agent];
      step.status = "running";
      step.pass = event.pass;
      run.log.push({ text: `${label(event.agent)}${event.pass > 1 ? " (revision pass)" : ""} started` });
      break;
    }
    case "tool":
      run.log.push({ text: event.message, muted: true });
      break;
    case "agent_finished": {
      const step = run.steps[event.agent];
      step.status = event.will_revise ? "revising" : "done";
      step.results.push(event);
      let extra = "";
      if (event.agent === "researcher") extra = ` · intent: ${event.search_intent}`;
      if (event.agent === "outliner") extra = ` · ${event.sections} sections`;
      if (event.agent === "writer") extra = ` · ${fmtNum(event.word_count)} words`;
      if (event.agent === "critic") {
        extra = ` · score ${event.quality_score}/100`;
        if (event.will_revise) extra += " → revision triggered";
        if (event.kept_original) extra += " → lower than the original, original draft kept";
      }
      run.log.push({ text: `${label(event.agent)} finished in ${fmtMs(event.latency_ms)}${extra}` });
      break;
    }
    case "complete":
      run.status = "complete";
      run.result = event;
      run.log.push({ text: `Pipeline complete in ${fmtMs(event.total_ms)}` });
      break;
    case "error":
      run.status = "error";
      run.error = event.message;
      break;
  }
  renderProgress();
}

function renderProgress() {
  const box = document.getElementById("progress");
  if (!box || !run) return;

  const stepCards = STAGES.map((stage, index) => {
    const step = run.steps[stage.agent];
    const last = step.results[step.results.length - 1];
    const failedHere = run.status === "error" && step.status === "running";
    const icon = {
      waiting: `<span class="h-6 w-6 rounded-full border-2 border-zinc-200 grid place-items-center text-[11px] text-zinc-400">${index + 1}</span>`,
      running: failedHere
        ? `<span class="h-6 w-6 rounded-full bg-rose-500 text-white grid place-items-center text-xs">!</span>`
        : `<span class="h-6 w-6 rounded-full border-2 border-zinc-900 border-t-transparent spin"></span>`,
      done: `<span class="h-6 w-6 rounded-full bg-emerald-500 text-white grid place-items-center text-xs">✓</span>`,
      revising: `<span class="h-6 w-6 rounded-full bg-amber-500 text-white grid place-items-center text-xs">↻</span>`,
    }[step.status];
    const detail = last
      ? `${fmtMs(last.latency_ms)} · ${fmtNum(last.input_tokens + last.output_tokens)} tokens`
      : stage.hint;
    const badge = step.pass > 1 ? `<span class="ml-1 text-[10px] font-semibold text-amber-600">PASS 2</span>` : "";
    const ring = step.status === "running" && !failedHere ? "border-zinc-900" : "border-zinc-200";
    return `
      <div class="rounded-xl border ${ring} bg-white p-4">
        <div class="flex items-center gap-2.5">${icon}<span class="text-sm font-semibold">${stage.label}</span>${badge}</div>
        <div class="mt-2 text-xs text-zinc-500">${esc(detail)}</div>
        ${stage.agent === "critic" && last ? `<div class="mt-2 inline-block rounded-md px-2 py-0.5 text-xs font-semibold ${scoreClass(last.quality_score)}">${last.quality_score}/100</div>` : ""}
      </div>`;
  }).join("");

  let footer = "";
  if (run.status === "complete") {
    footer = `
      <div class="mt-5 flex items-center justify-between rounded-xl border border-emerald-200 bg-emerald-50 px-5 py-4">
        <div class="text-sm text-emerald-800">
          Done. Final quality score <strong>${run.result.quality_score}/100</strong>
          ${run.result.revisions ? " after 1 revision" : ""}.
        </div>
        <a href="#/article/${run.articleId}" class="rounded-lg bg-zinc-900 text-white text-sm font-medium px-4 py-2 hover:bg-zinc-700">Open article →</a>
      </div>`;
  } else if (run.status === "error") {
    footer = `
      <div class="mt-5 rounded-xl border border-rose-200 bg-rose-50 px-5 py-4 text-sm text-rose-800">
        <strong>Pipeline stopped:</strong> ${esc(run.error)}
        ${run.articleId ? `<div class="mt-1"><a class="underline" href="#/article/${run.articleId}">Open the partial draft</a></div>` : ""}
      </div>`;
  }

  box.innerHTML = `
    <div class="flex items-baseline justify-between">
      <h2 class="text-sm font-semibold text-zinc-700">Pipeline · <span class="font-normal text-zinc-500">${esc(run.topic)}</span></h2>
    </div>
    <div class="mt-3 grid grid-cols-4 gap-3">${stepCards}</div>
    ${footer}
    <ol class="mt-5 space-y-1.5 text-xs font-mono">
      ${run.log.map((entry) => `<li class="${entry.muted ? "text-zinc-400" : "text-zinc-600"}">› ${esc(entry.text)}</li>`).join("")}
    </ol>`;
}

// ---------- screen 2: article workspace ----------

async function renderArticle(id) {
  if (!current || current.id !== id) {
    editor = { mode: "preview", dirty: false, tab: "article" };
    view.innerHTML = `<div class="p-10 text-sm text-zinc-500">Loading article…</div>`;
  }
  try {
    current = await api(`/api/articles/${id}`);
  } catch (error) {
    view.innerHTML = `<div class="p-10 text-sm text-rose-600">Could not load article: ${esc(error.message)}</div>`;
    return;
  }
  drawArticle();
  highlightActive();
}

function drawArticle() {
  const a = current;
  const outline = a.outline_json || {};
  const canExport = a.status === "approved" || a.status === "published";
  const tabs = [
    ["article", "Article"], ["research", "Research brief"], ["seo", "SEO"], ["critic", "Critic"], ["telemetry", "Telemetry"],
  ];

  view.innerHTML = `
    <div class="max-w-5xl mx-auto px-8 py-8">
      <div class="text-xs text-zinc-500">${esc(a.topic)}</div>
      <h1 class="mt-1 text-2xl font-semibold tracking-tight">${esc(outline.h1 || a.meta_title || a.topic)}</h1>
      <div class="mt-3 flex flex-wrap items-center gap-2 text-xs">
        <span class="rounded-md px-2 py-1 font-semibold ${scoreClass(a.quality_score)}">Score ${a.quality_score ?? "–"}/100</span>
        ${a.search_intent ? `<span class="rounded-md bg-zinc-100 px-2 py-1 text-zinc-600">${esc(a.search_intent)}</span>` : ""}
        <span class="rounded-md bg-zinc-100 px-2 py-1 text-zinc-600">Keyword: ${esc(a.target_keyword)}</span>
        <span class="text-zinc-400 ml-1">${fmtDate(a.created_at)}</span>
      </div>

      <div class="mt-5 flex flex-wrap items-center justify-between gap-3 border-y border-zinc-200 py-3">
        <div class="inline-flex rounded-lg bg-zinc-100 p-1 text-sm" role="group" aria-label="Status">
          ${["draft", "approved", "published"].map((s) => `
            <button data-status="${s}" class="status-btn rounded-md px-3 py-1 capitalize ${a.status === s ? "bg-white shadow-sm font-medium" : "text-zinc-500 hover:text-zinc-800"}">${s}</button>`).join("")}
        </div>
        <div class="flex items-center gap-2 text-sm">
          <span class="text-xs text-zinc-400 mr-1">${canExport ? "Export" : "Approve to export"}</span>
          ${["md", "html", "json"].map((fmt) => `
            <button data-export="${fmt}" ${canExport ? "" : "disabled"}
              class="export-btn rounded-lg border border-zinc-300 bg-white px-3 py-1.5 font-medium hover:bg-zinc-50 disabled:opacity-40 disabled:cursor-not-allowed">.${fmt}</button>`).join("")}
        </div>
      </div>

      <div class="mt-5 flex gap-6 border-b border-zinc-200 text-sm">
        ${tabs.map(([key, label]) => `
          <button data-tab="${key}" class="tab-btn -mb-px border-b-2 pb-2.5 ${editor.tab === key ? "border-zinc-900 font-medium" : "border-transparent text-zinc-500 hover:text-zinc-800"}">${label}</button>`).join("")}
      </div>

      <div id="tab-body" class="mt-6"></div>
    </div>`;

  view.querySelectorAll(".status-btn").forEach((btn) => btn.addEventListener("click", () => changeStatus(btn.dataset.status)));
  view.querySelectorAll(".export-btn").forEach((btn) => btn.addEventListener("click", () => exportArticle(btn.dataset.export)));
  view.querySelectorAll(".tab-btn").forEach((btn) => btn.addEventListener("click", () => {
    if (editor.dirty && !confirm("You have unsaved edits. Leave the editor anyway?")) return;
    if (editor.tab === "article" && editor.dirty) { editor.dirty = false; editor.draftText = undefined; }
    editor.tab = btn.dataset.tab;
    drawArticle();
  }));

  const body = document.getElementById("tab-body");
  ({ article: drawArticleTab, research: drawResearchTab, seo: drawSeoTab, critic: drawCriticTab, telemetry: drawTelemetryTab })[editor.tab](body);
}

function drawArticleTab(body) {
  const a = current;
  if (!a.content_markdown) {
    body.innerHTML = `<p class="text-sm text-zinc-500">No draft yet. The pipeline may have stopped before the writer finished.</p>`;
    return;
  }
  const words = a.content_markdown.split(/\s+/).filter(Boolean).length;
  body.innerHTML = `
    <div class="flex items-center justify-between">
      <div class="inline-flex rounded-lg bg-zinc-100 p-1 text-sm">
        <button data-mode="preview" class="mode-btn rounded-md px-3 py-1 ${editor.mode === "preview" ? "bg-white shadow-sm font-medium" : "text-zinc-500"}">Preview</button>
        <button data-mode="edit" class="mode-btn rounded-md px-3 py-1 ${editor.mode === "edit" ? "bg-white shadow-sm font-medium" : "text-zinc-500"}">Edit Markdown</button>
      </div>
      <div class="flex items-center gap-3 text-xs text-zinc-500">
        <span id="word-count">${fmtNum(words)} words</span>
        ${editor.mode === "edit" ? `<button id="save-btn" ${editor.dirty ? "" : "disabled"} class="rounded-lg bg-zinc-900 text-white text-sm font-medium px-4 py-1.5 hover:bg-zinc-700 disabled:opacity-40">Save</button>` : ""}
      </div>
    </div>
    <div class="mt-4">
      ${editor.mode === "edit"
        ? `<textarea id="md-editor" class="w-full min-h-[70vh] rounded-xl border border-zinc-300 bg-white p-5 font-mono text-sm leading-relaxed focus:outline-none focus:ring-2 focus:ring-zinc-900/10">${esc(editor.draftText ?? a.content_markdown)}</textarea>`
        : `<article class="prose-article rounded-xl border border-zinc-200 bg-white px-10 py-10">${renderMarkdown(a.content_markdown)}</article>`}
    </div>
    ${a.bilingual_summary ? `
      <div class="mt-6 rounded-xl border border-zinc-200 bg-white p-6">
        <div class="text-xs font-semibold uppercase tracking-wider text-zinc-400">Summary · ${esc(SUMMARY_LABELS[a.summary_mode] || "English")}</div>
        <div class="prose-article mt-3 text-[15px]">${renderMarkdown(a.bilingual_summary)}</div>
      </div>` : ""}`;

  body.querySelectorAll(".mode-btn").forEach((btn) => btn.addEventListener("click", () => {
    if (btn.dataset.mode === "preview" && editor.dirty && !confirm("Discard unsaved edits?")) return;
    if (btn.dataset.mode === "preview") { editor.dirty = false; editor.draftText = undefined; }
    editor.mode = btn.dataset.mode;
    drawArticle();
  }));

  const textarea = document.getElementById("md-editor");
  if (textarea) {
    textarea.addEventListener("input", () => {
      editor.dirty = textarea.value !== a.content_markdown;
      editor.draftText = textarea.value;
      document.getElementById("save-btn").disabled = !editor.dirty;
      document.getElementById("word-count").textContent = `${fmtNum(textarea.value.split(/\s+/).filter(Boolean).length)} words`;
    });
    document.getElementById("save-btn").addEventListener("click", saveContent);
  }
}

async function saveContent() {
  const text = document.getElementById("md-editor").value;
  if (!text.trim()) { toast("The article can't be empty."); return; }
  try {
    const updated = await api(`/api/articles/${current.id}`, { method: "PATCH", body: JSON.stringify({ content_markdown: text }) });
    current = { ...current, ...updated };
    editor.dirty = false;
    editor.draftText = undefined;
    editor.mode = "preview";
    toast("Article saved", "ok");
    drawArticle();
  } catch (error) {
    toast(`Save failed: ${error.message}`);
  }
}

async function changeStatus(status) {
  if (status === current.status) return;
  try {
    const updated = await api(`/api/articles/${current.id}/status`, { method: "PATCH", body: JSON.stringify({ status }) });
    current = { ...current, ...updated };
    toast(`Status set to ${status}`, "ok");
    drawArticle();
    loadArticleList();
  } catch (error) {
    toast(`Could not change status: ${error.message}`);
  }
}

function listBlock(title, items) {
  if (!items || !items.length) return "";
  return `
    <div>
      <h3 class="text-xs font-semibold uppercase tracking-wider text-zinc-400">${title}</h3>
      <ul class="mt-2 space-y-1.5 text-sm text-zinc-700 list-disc pl-5">${items.map((i) => `<li>${esc(i)}</li>`).join("")}</ul>
    </div>`;
}

function card(inner) {
  return `<div class="rounded-xl border border-zinc-200 bg-white p-6">${inner}</div>`;
}

function drawResearchTab(body) {
  const brief = current.research_brief_json;
  if (!brief) { body.innerHTML = `<p class="text-sm text-zinc-500">No research brief saved.</p>`; return; }
  const chips = (items) => items.map((k) => `<span class="rounded-md bg-zinc-100 px-2 py-1 text-xs text-zinc-700">${esc(k)}</span>`).join(" ");
  body.innerHTML = `
    <div class="grid gap-5">
      ${card(`
        <div class="grid grid-cols-3 gap-6">
          <div><h3 class="text-xs font-semibold uppercase tracking-wider text-zinc-400">Search intent</h3><div class="mt-2 text-sm font-semibold">${esc(brief.search_intent)}</div></div>
          <div class="col-span-2"><h3 class="text-xs font-semibold uppercase tracking-wider text-zinc-400">Why</h3><p class="mt-2 text-sm text-zinc-700">${esc(brief.intent_reasoning)}</p></div>
        </div>
        <div class="mt-5"><h3 class="text-xs font-semibold uppercase tracking-wider text-zinc-400">Primary keyword</h3><div class="mt-2">${chips([brief.primary_keyword])}</div></div>
        <div class="mt-4"><h3 class="text-xs font-semibold uppercase tracking-wider text-zinc-400">Secondary keywords</h3><div class="mt-2 flex flex-wrap gap-1.5">${chips(brief.secondary_keywords || [])}</div></div>`)}
      ${card(`
        <h3 class="text-xs font-semibold uppercase tracking-wider text-zinc-400">Key facts</h3>
        <table class="mt-3 w-full text-sm">
          <tbody>${(brief.key_facts || []).map((f) => `
            <tr class="border-t border-zinc-100 align-top"><td class="py-2 pr-4 text-zinc-700">${esc(f.fact)}</td><td class="py-2 text-xs text-zinc-400 w-56 break-all">${esc(f.source)}</td></tr>`).join("")}
          </tbody>
        </table>`)}
      ${card(`<div class="grid grid-cols-2 gap-6">
        ${listBlock("Key angles", brief.key_angles)}
        ${listBlock("Audience pain points", brief.audience_pain_points)}
        ${listBlock("Content gaps", brief.content_gaps)}
        ${listBlock("Claims to avoid", brief.claims_to_avoid)}
      </div>`)}
      ${brief.sources && brief.sources.length ? card(`
        <h3 class="text-xs font-semibold uppercase tracking-wider text-zinc-400">Reference URLs</h3>
        <ul class="mt-2 space-y-1.5 text-sm">${brief.sources.map((s) => `
          <li><span class="${s.ok ? "text-emerald-600" : "text-rose-600"}">${s.ok ? "✓" : "✗"}</span>
          <span class="break-all">${esc(s.url)}</span> <span class="text-xs text-zinc-400">${esc(s.ok ? s.title : s.error)}</span></li>`).join("")}</ul>`) : ""}
    </div>`;
}

function lengthBadge(length, limit) {
  // The brief says "under" the limit, so the limit itself is too long.
  const ok = length < limit;
  return `<span class="text-xs ${ok ? "text-emerald-600" : "text-rose-600"}">${length} chars (under ${limit})</span>`;
}

function drawSeoTab(body) {
  const a = current;
  const o = a.outline_json;
  if (!o) { body.innerHTML = `<p class="text-sm text-zinc-500">No SEO outline saved.</p>`; return; }
  body.innerHTML = `
    <div class="grid gap-5">
      ${card(`
        <div class="flex items-center justify-between"><h3 class="text-xs font-semibold uppercase tracking-wider text-zinc-400">Meta title</h3>${lengthBadge((a.meta_title || "").length, 60)}</div>
        <p class="mt-1.5 text-sm font-medium">${esc(a.meta_title)}</p>
        <div class="mt-4 flex items-center justify-between"><h3 class="text-xs font-semibold uppercase tracking-wider text-zinc-400">Meta description</h3>${lengthBadge((a.meta_description || "").length, 155)}</div>
        <p class="mt-1.5 text-sm text-zinc-700">${esc(a.meta_description)}</p>
        <div class="mt-4"><h3 class="text-xs font-semibold uppercase tracking-wider text-zinc-400">URL slug</h3><p class="mt-1.5 text-sm font-mono text-zinc-700">/${esc(o.url_slug)}</p></div>
        <div class="mt-5 rounded-lg border border-zinc-200 p-4">
          <div class="text-xs text-zinc-400">Search result preview</div>
          <div class="mt-1 text-[#1a0dab] text-lg leading-snug">${esc(a.meta_title)}</div>
          <div class="text-xs text-emerald-700">example.com/${esc(o.url_slug)}</div>
          <div class="text-sm text-zinc-600 mt-0.5">${esc(a.meta_description)}</div>
        </div>`)}
      ${card(`
        <h3 class="text-xs font-semibold uppercase tracking-wider text-zinc-400">Outline</h3>
        <div class="mt-3 text-sm">
          <div class="font-semibold"><span class="text-zinc-400 font-mono text-xs mr-2">H1</span>${esc(o.h1)}</div>
          ${(o.sections || []).map((s) => `
            <div class="mt-3 pl-4">
              <div class="font-medium"><span class="text-zinc-400 font-mono text-xs mr-2">H2</span>${esc(s.h2)}</div>
              ${(s.h3s || []).map((h) => `<div class="pl-6 mt-1 text-zinc-700"><span class="text-zinc-400 font-mono text-xs mr-2">H3</span>${esc(h)}</div>`).join("")}
              <ul class="pl-6 mt-1 text-xs text-zinc-500 list-disc ml-4">${(s.key_points || []).map((p) => `<li>${esc(p)}</li>`).join("")}</ul>
            </div>`).join("")}
        </div>`)}
      ${card(`
        <h3 class="text-xs font-semibold uppercase tracking-wider text-zinc-400">FAQ schema questions</h3>
        <ol class="mt-2 space-y-1.5 text-sm list-decimal pl-5">${(o.faq || []).map((f) => `<li>${esc(f.question)}</li>`).join("")}</ol>`)}
    </div>`;
}

function drawCriticTab(body) {
  const reviews = (current.agent_runs || []).filter((r) => r.critic_feedback_json);
  if (!reviews.length) { body.innerHTML = `<p class="text-sm text-zinc-500">No critic review saved.</p>`; return; }
  body.innerHTML = `<div class="grid gap-5">${reviews.map((r) => {
    const fb = r.critic_feedback_json;
    const m = fb.metrics || {};
    const bars = Object.entries(RUBRIC_MAX).map(([key, max]) => {
      const value = fb.scores?.[key] ?? 0;
      const pct = Math.round((value / max) * 100);
      return `
        <div>
          <div class="flex justify-between text-xs"><span class="capitalize text-zinc-600">${key.replaceAll("_", " ")}</span><span class="font-medium">${value}/${max}</span></div>
          <div class="mt-1 h-1.5 rounded-full bg-zinc-100"><div class="h-1.5 rounded-full ${pct >= 80 ? "bg-emerald-500" : pct >= 60 ? "bg-amber-500" : "bg-rose-500"}" style="width:${pct}%"></div></div>
        </div>`;
    }).join("");
    const check = (ok) => ok ? `<span class="text-emerald-600">✓</span>` : `<span class="text-rose-600">✗</span>`;
    return card(`
      <div class="flex items-center justify-between">
        <h3 class="text-sm font-semibold">Review pass ${fb.pass || 1}</h3>
        <div class="flex items-center gap-2">
          ${fb.revision_triggered
            ? `<span class="text-xs text-amber-700">Below 80 → revision triggered</span>`
            : fb.kept_original
              ? `<span class="text-xs text-amber-700">Rewrite scored lower → original draft kept</span>`
              : `<span class="text-xs text-zinc-400">Final review</span>`}
          <span class="rounded-md px-2 py-1 text-sm font-semibold ${scoreClass(fb.quality_score)}">${fb.quality_score}/100</span>
        </div>
      </div>
      <div class="mt-5 grid grid-cols-2 gap-x-8 gap-y-3">${bars}</div>
      <div class="mt-6 grid grid-cols-2 gap-6">
        ${listBlock("Issues", fb.issues)}
        ${listBlock("Revision instructions", fb.revision_instructions)}
        ${listBlock("Unsupported claims", fb.unsupported_claims)}
        ${listBlock("Strengths", fb.strengths)}
      </div>
      <div class="mt-6 rounded-lg bg-zinc-50 p-4">
        <div class="text-xs font-semibold uppercase tracking-wider text-zinc-400">Measured by code</div>
        <div class="mt-2 grid grid-cols-4 gap-3 text-sm">
          <div><div class="text-xs text-zinc-500">Words</div><div class="font-medium">${fmtNum(m.word_count)}</div></div>
          <div><div class="text-xs text-zinc-500">Flesch ease</div><div class="font-medium">${m.flesch_reading_ease ?? "–"}</div></div>
          <div><div class="text-xs text-zinc-500">Avg sentence</div><div class="font-medium">${m.avg_sentence_length ?? "–"} words</div></div>
          <div><div class="text-xs text-zinc-500">Keyword density</div><div class="font-medium">${m.keyword_density_percent ?? "–"}%</div></div>
        </div>
        <div class="mt-3 flex flex-wrap gap-x-5 gap-y-1 text-xs text-zinc-600">
          <span>${check(m.keyword_in_h1)} Keyword in H1</span>
          <span>${check(m.keyword_in_first_100_words)} First 100 words</span>
          <span>${check(m.keyword_in_an_h2)} In an H2</span>
          <span>${check(m.keyword_in_meta_title)} Meta title</span>
          <span>${check(m.keyword_in_meta_description)} Meta description</span>
          <span>${(m.cliches_found || []).length ? `<span class="text-rose-600">Clichés: ${esc(m.cliches_found.join(", "))}</span>` : `${check(true)} No clichés`}</span>
        </div>
      </div>`);
  }).join("")}</div>`;
}

function drawTelemetryTab(body) {
  const runs = current.agent_runs || [];
  if (!runs.length) { body.innerHTML = `<p class="text-sm text-zinc-500">No agent runs logged.</p>`; return; }
  const totalMs = runs.reduce((sum, r) => sum + r.latency_ms, 0);
  const totalIn = runs.reduce((sum, r) => sum + r.input_tokens, 0);
  const totalOut = runs.reduce((sum, r) => sum + r.output_tokens, 0);
  const maxMs = Math.max(...runs.map((r) => r.latency_ms), 1);
  body.innerHTML = card(`
    <table class="w-full text-sm">
      <thead><tr class="text-left text-xs uppercase tracking-wider text-zinc-400">
        <th class="pb-2 font-semibold">Agent</th><th class="pb-2 font-semibold text-right">Input tokens</th>
        <th class="pb-2 font-semibold text-right">Output tokens</th><th class="pb-2 font-semibold text-right">Latency</th><th class="pb-2 pl-6 w-1/3"></th>
      </tr></thead>
      <tbody>
        ${runs.map((r) => `
          <tr class="border-t border-zinc-100">
            <td class="py-2.5 font-medium">${esc(r.agent_name)}</td>
            <td class="py-2.5 text-right tabular-nums">${fmtNum(r.input_tokens)}</td>
            <td class="py-2.5 text-right tabular-nums">${fmtNum(r.output_tokens)}</td>
            <td class="py-2.5 text-right tabular-nums">${fmtMs(r.latency_ms)}</td>
            <td class="py-2.5 pl-6"><div class="h-2 rounded-full bg-zinc-800" style="width:${Math.max(2, (r.latency_ms / maxMs) * 100)}%"></div></td>
          </tr>`).join("")}
        <tr class="border-t-2 border-zinc-200 font-semibold">
          <td class="py-2.5">Total</td><td class="py-2.5 text-right tabular-nums">${fmtNum(totalIn)}</td>
          <td class="py-2.5 text-right tabular-nums">${fmtNum(totalOut)}</td><td class="py-2.5 text-right tabular-nums">${fmtMs(totalMs)}</td><td></td>
        </tr>
      </tbody>
    </table>`);
}

// ---------- export ----------

function download(filename, content, mime) {
  const url = URL.createObjectURL(new Blob([content], { type: mime }));
  const link = Object.assign(document.createElement("a"), { href: url, download: filename });
  link.click();
  URL.revokeObjectURL(url);
}

function exportArticle(format) {
  if (editor.dirty) { toast("Save your edits before exporting."); return; }
  const a = current;
  const o = a.outline_json || {};
  const slug = o.url_slug || a.topic.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/(^-|-$)/g, "");
  const html = renderMarkdown(a.content_markdown);

  if (format === "md") {
    download(`${slug}.md`, a.content_markdown, "text/markdown");
  } else if (format === "html") {
    const page = `<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>${esc(a.meta_title)}</title>
<meta name="description" content="${esc(a.meta_description)}">
</head>
<body>
<article>
${html}
</article>
</body>
</html>
`;
    download(`${slug}.html`, page, "text/html");
  } else {
    const payload = {
      id: a.id,
      title: o.h1 || a.meta_title,
      slug,
      status: a.status,
      topic: a.topic,
      target_keyword: a.target_keyword,
      secondary_keywords: a.research_brief_json?.secondary_keywords || [],
      search_intent: a.search_intent,
      meta_title: a.meta_title,
      meta_description: a.meta_description,
      outline: o.sections || [],
      faq: (o.faq || []).map((f) => f.question),
      content_markdown: a.content_markdown,
      content_html: html,
      summary: a.bilingual_summary,
      summary_mode: a.summary_mode,
      quality_score: a.quality_score,
      created_at: a.created_at,
    };
    download(`${slug}.json`, JSON.stringify(payload, null, 2), "application/json");
  }
}

// ---------- start ----------

window.addEventListener("hashchange", route);
document.getElementById("toast").addEventListener("click", hideToast);
window.addEventListener("beforeunload", (event) => {
  if (editor.dirty || (run && run.status === "running")) event.preventDefault();
});
loadArticleList();
route();

"use strict";
// Everything from the model or the web is inserted as text nodes, never as HTML.

const $ = (id) => document.getElementById(id);
const EXAMPLES = [
  "Is NVIDIA still a buy if data-centre spending slows?",
  "Compare Coca-Cola and PepsiCo for dividend income",
  "What could go wrong for Tata Motors in the next year?",
];
const HISTORY_KEY = "desk.history", HISTORY_MAX = 15;

function el(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (k === "class") node.className = v;
    else if (k.startsWith("on")) node.addEventListener(k.slice(2), v);
    else if (v !== null && v !== undefined) node.setAttribute(k, v);
  }
  node.append(...children.flat().filter((c) => c !== null && c !== undefined && c !== false));
  return node;
}

// ── storage and settings ────────────────────────────────────────────────────
const store = {
  get(area, key) { try { return area.getItem(key); } catch { return null; } },
  set(area, key, value) { try { value ? area.setItem(key, value) : area.removeItem(key); return true; } catch { return false; } },
};
const getKey = () => store.get(sessionStorage, "desk.key") || store.get(localStorage, "desk.key") || "";
let server = { default_model: "gpt-5.4-mini", server_key: false };
const getModel = () => store.get(localStorage, "desk.model") || server.default_model;
const headers = (key = getKey()) => ({ "Content-Type": "application/json", ...(key ? { "X-OpenAI-Key": key } : {}) });

async function errorText(res) {
  const body = await res.json().catch(() => ({}));
  if (typeof body.detail === "string") return body.detail;
  if (res.status === 422) return "Check the question and the model name, then try again.";
  return `The server had a problem (${res.status}). Try again.`;
}

function showModel() { $("modelNote").textContent = `Uses ${getModel()}`; }

function openSettings() {
  $("key").value = getKey();
  $("remember").checked = Boolean(store.get(localStorage, "desk.key"));
  $("model").value = getModel();
  $("settings").returnValue = "";
  $("settings").showModal();
}

$("settings").addEventListener("close", () => {
  if ($("settings").returnValue !== "save") return;
  const key = $("key").value.trim(), keep = $("remember").checked;
  store.set(sessionStorage, "desk.key", keep ? "" : key);
  store.set(localStorage, "desk.key", keep ? key : "");
  store.set(localStorage, "desk.model", $("model").value.trim());
  $("formError").hidden = true;
  showModel();
});
$("forget").addEventListener("click", () => {
  store.set(sessionStorage, "desk.key", ""); store.set(localStorage, "desk.key", "");
  $("key").value = ""; $("remember").checked = false;
});
$("loadModels").addEventListener("click", async () => {
  const status = $("modelStatus");
  status.textContent = "Loading…";
  try {
    const res = await fetch("/api/models", { method: "POST", headers: headers($("key").value.trim()) });
    if (!res.ok) { status.textContent = await errorText(res); return; }
    const { models } = await res.json();
    $("modelList").replaceChildren(...models.map((m) => el("option", { value: m })));
    $("model").value = "";
    $("model").focus();
    status.textContent = `${models.length} models found. Pick one from the list. Not all of them support web search.`;
  } catch { status.textContent = "Could not reach the server."; }
});

// ── formatting ──────────────────────────────────────────────────────────────
const has = (n) => typeof n === "number" && Number.isFinite(n);
function money(n, currency, compact = false) {
  if (!has(n)) return "Not found";
  const opts = compact ? { notation: "compact", maximumFractionDigits: 2 } : { minimumFractionDigits: 2, maximumFractionDigits: 2 };
  try { return new Intl.NumberFormat("en-US", { style: "currency", currency: currency || "USD", ...opts }).format(n); }
  catch { return `${new Intl.NumberFormat("en-US", opts).format(n)} ${currency || ""}`.trim(); }
}
const safeUrl = (u) => (/^https?:\/\//i.test(u || "") ? u : null);
const link = (url, text, cls) => safeUrl(url) ? el("a", { href: url, target: "_blank", rel: "noopener noreferrer", class: cls || "" }, text) : text;
const title = (s) => s.charAt(0) + s.slice(1).toLowerCase().replaceAll("_", " ");

// Small Markdown renderer: headings, lists, tables, bold, italics, [n] citations and links.
function inline(text, sources) {
  const out = [];
  const re = /\*\*(.+?)\*\*|\*([^*\s][^*]*)\*|`([^`]+)`|\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)|\[(\d+(?:\s*,\s*\d+)*)\]/g;
  let last = 0, m;
  while ((m = re.exec(text))) {
    out.push(text.slice(last, m.index));
    last = re.lastIndex;
    if (m[1]) out.push(el("strong", {}, inline(m[1], sources)));
    else if (m[2]) out.push(el("em", {}, m[2]));
    else if (m[3]) out.push(el("code", {}, m[3]));
    else if (m[4]) out.push(link(m[5], m[4]));
    else for (const n of m[6].split(",").map((x) => Number(x))) {
      const s = sources.find((x) => x.n === n);
      if (s && safeUrl(s.url)) out.push(el("a", { href: s.url, target: "_blank", rel: "noopener noreferrer", class: "cite", title: s.title }, `[${n}]`));
      else if (s) out.push(el("span", { class: "cite", title: s.title }, `[${n}]`));
    }
  }
  out.push(text.slice(last));
  return out;
}

function markdown(src, sources) {
  const root = el("div", { class: "prose" });
  const lines = src.replace(/\r/g, "").split("\n");
  const cells = (l) => l.trim().replace(/^\||\|$/g, "").split("|").map((c) => c.trim());
  for (let i = 0; i < lines.length;) {
    const line = lines[i];
    const h = line.match(/^(#{1,6})\s+(.*)/), item = /^\s*(?:[-*•]|\d+[.)])\s+/;
    if (!line.trim() || /^\s*-{3,}\s*$/.test(line)) i++;
    else if (h) { root.append(el(h[1].length <= 2 ? "h2" : "h3", {}, inline(h[2], sources))); i++; }
    else if (line.includes("|") && /^[\s|:-]*-[\s|:-]*$/.test(lines[i + 1] || "")) {
      const body = el("tbody"), head = cells(line);
      for (i += 2; i < lines.length && lines[i].includes("|"); i++) body.append(el("tr", {}, cells(lines[i]).map((c) => el("td", {}, inline(c, sources)))));
      root.append(el("div", { class: "tablewrap" }, el("table", {}, el("thead", {}, el("tr", {}, head.map((c) => el("th", {}, inline(c, sources))))), body)));
    } else if (item.test(line)) {
      const list = el(/^\s*\d/.test(line) ? "ol" : "ul");
      for (; i < lines.length && item.test(lines[i]); i++) list.append(el("li", {}, inline(lines[i].replace(item, ""), sources)));
      root.append(list);
    } else {
      const para = [line];
      for (i++; i < lines.length && lines[i].trim() && !/^#{1,6}\s/.test(lines[i]) && !item.test(lines[i]) && !lines[i].includes("|"); i++) para.push(lines[i]);
      root.append(el("p", {}, inline(para.join(" "), sources)));
    }
  }
  return root;
}

// ── run state: built only from server events, so saved runs replay the same way ─
let run = null, controller = null;
const newRun = (question) => ({ question, at: Date.now(), model: getModel(), stage: "supervisor", plan: null, tasks: [], reviews: [], report: null, sources: [], checks: [], usage: null, seconds: null, error: null, finished: false });

function apply(run, e) {
  if (e.type === "stage") run.stage = e.stage;
  else if (e.type === "plan") { run.plan = { in_scope: e.in_scope, reason: e.reason, companies: e.companies, approach: e.approach }; run.tasks.push(...e.tasks); run.stage = "research"; }
  else if (e.type === "task") Object.assign(run.tasks.find((t) => t.id === e.id) || {}, e, { type: undefined });
  else if (e.type === "review") { run.reviews.push({ assessment: e.assessment, more: e.tasks.length }); run.checks = e.checks; run.tasks.push(...e.tasks); if (e.tasks.length) run.stage = "research"; }
  else if (e.type === "report") { run.report = e.report; run.sources = e.sources; run.checks = e.checks; }
  else if (e.type === "done") { run.usage = e.usage; run.seconds = e.seconds; run.finished = true; }
  else if (e.type === "error") { run.error = e.error; run.finished = true; }
}

// ── team panel ──────────────────────────────────────────────────────────────
const MARK = { done: "✓", failed: "!", active: "", waiting: "" };
const STATUS_TEXT = { done: "Done", failed: "Failed", active: "Working", waiting: "Waiting" };
const mark = (status) => el("span", { class: "mark", role: "img", "aria-label": STATUS_TEXT[status] }, MARK[status]);

function lead(name, status, text) {
  return el("div", { class: `lead ${status}` }, mark(status), el("div", {}, el("b", {}, name), text && el("p", {}, text)));
}

function worker(t, open) {
  const status = t.status || (run.finished ? "failed" : "waiting");
  const d = t.data;
  const note = t.error || (status === "done" ? `${t.sources.length} source${t.sources.length === 1 ? "" : "s"}` : status === "active" ? "Searching the web" : STATUS_TEXT[status]);
  const body = [el("p", {}, t.objective)];
  if (d && t.kind === "research") {
    body.push(el("p", {}, d.answer));
    if (d.metrics.length) body.push(el("div", { class: "tablewrap" }, el("table", {}, el("tbody", {}, d.metrics.map((m) => el("tr", {}, el("td", {}, m.label), el("td", {}, m.value), el("td", {}, m.period || "")))))));
    if (d.key_points.length) body.push(el("ul", {}, d.key_points.map((k) => el("li", {}, k))));
    if (d.not_found.length) body.push(el("p", {}, `Not found: ${d.not_found.join("; ")}`));
  }
  if (t.queries?.length) body.push(el("p", {}, `Searched for: ${t.queries.join("; ")}`));
  for (const s of t.sources || []) body.push(el("div", {}, link(s.url, s.title)));
  const node = el("details", { class: status, "data-id": t.id }, el("summary", {}, mark(status), el("span", {}, t.role, el("small", {}, note))), el("div", { class: "detail" }, body));
  node.open = open;
  return node;
}

function renderTeam() {
  const open = new Set([...$("team").querySelectorAll("details[open]")].map((d) => d.dataset.id));
  const live = (stage) => (!run.finished && run.stage === stage ? "active" : null);
  const nodes = [lead("Supervisor", run.plan ? "done" : run.finished ? "failed" : "active", run.plan ? run.plan.approach : run.finished ? "Did not finish" : "Reading the question and building a team")];
  const group = (round) => {
    const tasks = run.tasks.filter((t) => t.round === round);
    if (tasks.length) nodes.push(el("div", { class: "workers" }, tasks.map((t) => worker(t, open.has(t.id)))));
  };
  group(1);
  if (run.plan?.in_scope) {
    const [first, second] = run.reviews;
    nodes.push(lead("Reviewer", first ? "done" : live("reviewer") || "waiting", first?.assessment || "Checks the research for gaps"));
    group(2);
    if (first?.more) nodes.push(lead("Reviewer", second ? "done" : live("reviewer") || "waiting", second?.assessment || "Checks again"));
    nodes.push(lead("Writer", run.report ? "done" : live("writer") || "waiting", run.report ? "Brief written" : "Writes the brief from the research"));
  }
  $("team").replaceChildren(...nodes);
}

// ── brief ───────────────────────────────────────────────────────────────────
function companyBlock(c, i) {
  const q = run.tasks.find((t) => t.id === `q${i + 1}`), d = q?.data;
  const v = run.report?.verdicts.find((x) => x.ticker === c.ticker);
  const cur = d?.currency || c.currency;
  const stats = [];
  if (d) {
    stats.push(el("div", {}, el("dt", {}, "Market value"), el("dd", {}, money(d.market_cap, cur, true))));
    stats.push(el("div", {}, el("dt", {}, "P/E, last 12 months"), el("dd", {}, has(d.pe_ttm) ? d.pe_ttm.toFixed(1) : "Not found")));
    if (has(d.price) && has(d.week52_low) && has(d.week52_high) && d.week52_high > d.week52_low) {
      const pct = Math.min(100, Math.max(0, ((d.price - d.week52_low) / (d.week52_high - d.week52_low)) * 100));
      const dot = el("span", { class: "dot" });
      dot.style.left = `${pct}%`;
      const label = `Price is ${Math.round(pct)}% of the way from the 52-week low to the high`;
      stats.push(el("div", { class: "range" }, el("dt", {}, "52-week range"), el("dd", { title: label }, el("div", { class: "track", role: "img", "aria-label": label }, dot),
        el("div", { class: "ends" }, el("span", {}, money(d.week52_low, cur)), el("span", {}, money(d.week52_high, cur))))));
    }
  }
  const up = has(d?.change_pct) && d.change_pct >= 0;
  return el("section", { class: "company" },
    el("header", {}, el("h3", {}, c.name), el("span", { class: "muted" }, [c.ticker, c.exchange].filter(Boolean).join(" · ")),
      has(d?.price) && el("span", { class: "price" }, money(d.price, cur)),
      has(d?.change_pct) && el("span", { class: up ? "up" : "down" }, `${up ? "▲ +" : "▼ "}${d.change_pct.toFixed(2)}%`),
      d?.as_of && el("span", { class: "muted" }, `as of ${d.as_of}`)),
    v && el("div", { class: "verdict" }, el("span", { class: `pill ${v.recommendation}` }, title(v.recommendation)), el("span", { class: "muted" }, `${title(v.confidence)} confidence`), el("p", {}, inline(v.rationale, run.sources))),
    stats.length ? el("dl", { class: "stats" }, stats) : null);
}

function renderBrief() {
  const out = [];
  if (run.error) out.push(el("p", { class: "notice", role: "alert" }, run.error));
  if (run.plan && !run.plan.in_scope) {
    out.push(el("h3", { class: "headline" }, "This desk only covers listed stocks"), el("p", {}, run.plan.reason));
  } else {
    if (run.report) out.push(el("h3", { class: "headline" }, inline(run.report.headline, run.sources)));
    if (run.plan) out.push(el("div", {}, run.plan.companies.map(companyBlock)));
    if (run.report) {
      const { bull_case: bull, bear_case: bear } = run.report;
      const side = (name, items) => el("div", {}, el("h3", {}, name), el("ul", {}, items.map((x) => el("li", {}, inline(x, run.sources)))));
      out.push(el("div", { class: "cases" }, side("What could go right", bull), side("What could go wrong", bear)));
      out.push(markdown(run.report.report_markdown, run.sources));
    } else if (!run.finished) {
      const done = run.tasks.filter((t) => t.status === "done" || t.status === "failed").length;
      const text = !run.plan ? "Building the team…" : run.stage === "writer" ? "Writing the brief…" : run.stage === "reviewer" ? "Checking for gaps…" : `Researching: ${done} of ${run.tasks.length} finished.`;
      out.push(el("p", { class: "waiting", role: "status" }, `${text} A full run usually takes a few minutes.`));
    }
    if (run.report) {
      const label = { ok: "Passed", warn: "Caution", fail: "Failed" };
      out.push(el("section", { class: "end" }, el("h3", {}, "Automatic checks"), el("ul", { class: "checks" }, run.checks.map((c) => el("li", { class: c.level }, el("b", {}, label[c.level]), el("span", {}, c.text))))));
      if (run.sources.length) out.push(el("section", { class: "end" }, el("h3", {}, "Sources"), el("ol", { class: "sources" }, run.sources.map((s) => el("li", {}, link(s.url, s.title))))));
    }
  }
  if (run.usage) {
    const n = (x) => x.toLocaleString("en-US");
    out.push(el("p", { class: "muted" }, `${run.model} · ${Math.round(run.seconds)} seconds · ${n(run.usage.searches)} searches · ${n(run.usage.input_tokens + run.usage.output_tokens)} tokens`));
  }
  $("brief").replaceChildren(...out);
}

function render() {
  $("ask").hidden = Boolean(run);
  $("run").hidden = !run;
  if (!run) return;
  $("runQuestion").textContent = run.question;
  $("stop").hidden = run.finished;
  $("again").hidden = !run.finished;
  $("download").hidden = !run.report;
  renderTeam();
  renderBrief();
}

// ── running ─────────────────────────────────────────────────────────────────
async function start(question) {
  const fail = (text) => { $("formError").textContent = text; $("formError").hidden = false; };
  $("formError").hidden = true;
  if (question.length < 3) return fail("Type a question first.");
  if (!getKey() && !server.server_key) { fail("Add your OpenAI API key to start."); openSettings(); return; }

  const mine = (run = newRun(question));
  controller = new AbortController();
  render();
  window.scrollTo(0, 0);
  try {
    const res = await fetch("/api/research", { method: "POST", headers: headers(), body: JSON.stringify({ question, model: mine.model }), signal: controller.signal });
    if (!res.ok) throw Object.assign(new Error(await errorText(res)), { shown: true });
    const reader = res.body.pipeThrough(new TextDecoderStream()).getReader();
    for (let buffer = ""; ;) {
      const { value, done } = await reader.read();
      if (done) break;
      const lines = (buffer + value).split("\n");
      buffer = lines.pop();
      for (const l of lines) if (l.trim()) apply(mine, JSON.parse(l));
      if (run === mine) render();
    }
    if (!mine.finished) mine.error = "The connection closed before the research finished. Try again.";
  } catch (e) {
    mine.error = e.name === "AbortError" ? "Stopped. Work already in progress may still be billed by OpenAI." : e.shown ? e.message : "The connection was lost. Check your internet and try again.";
  }
  mine.finished = true;
  if (mine.report) save(mine);
  if (run === mine) render();
}

// ── history and download ────────────────────────────────────────────────────
function history() { try { return JSON.parse(store.get(localStorage, HISTORY_KEY)) || []; } catch { return []; } }
function setHistory(items) {
  // Drop the oldest until it fits the browser's storage limit.
  for (let list = items.slice(0, HISTORY_MAX); ; list = list.slice(0, -1)) if (store.set(localStorage, HISTORY_KEY, list.length ? JSON.stringify(list) : "") || !list.length) return;
}
const save = (r) => setHistory([r, ...history()]);

function showHistory() {
  const items = history();
  $("historyList").replaceChildren(...(items.length ? items.map((r) => el("li", {},
    el("button", { type: "button", onclick: () => { controller?.abort(); run = r; $("history").close(); render(); } }, r.question, el("small", {}, new Date(r.at).toLocaleString())),
    el("button", { type: "button", "aria-label": `Delete ${r.question}`, onclick: () => { setHistory(history().filter((x) => x.at !== r.at)); showHistory(); } }, "Delete"),
  )) : [el("li", {}, "No briefs yet. Finished research appears here.")]));
  if (!$("history").open) $("history").showModal();
}

function download() {
  const r = run.report;
  const list = (items) => items.map((x) => `- ${x}`).join("\n");
  const text = [`# ${run.question}`, `_${new Date(run.at).toLocaleString()} · ${run.model} · For education only, not investment advice._`, `**${r.headline}**`,
    list(r.verdicts.map((v) => `**${v.ticker}: ${title(v.recommendation)}** (${v.confidence.toLowerCase()} confidence). ${v.rationale}`)),
    `## What could go right\n${list(r.bull_case)}`, `## What could go wrong\n${list(r.bear_case)}`, r.report_markdown,
    `## Automatic checks\n${list(run.checks.map((c) => c.text))}`, `## Sources\n${run.sources.map((s) => `${s.n}. ${s.title}${s.url ? `: ${s.url}` : ""}`).join("\n")}`].join("\n\n");
  const url = URL.createObjectURL(new Blob([text], { type: "text/markdown" }));
  el("a", { href: url, download: "research-brief.md" }).click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function home() { controller?.abort(); run = null; render(); $("question").focus(); }

$("form").addEventListener("submit", (e) => { e.preventDefault(); start($("question").value.trim()); });
$("question").addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); $("form").requestSubmit(); } });
$("stop").addEventListener("click", () => controller.abort());
$("again").addEventListener("click", home);
$("home").addEventListener("click", home);
$("download").addEventListener("click", download);
$("openSettings").addEventListener("click", openSettings);
$("openHistory").addEventListener("click", showHistory);
$("examples").append(...EXAMPLES.map((q) => el("li", {}, el("button", { type: "button", onclick: () => { $("question").value = q; $("question").focus(); } }, q))));
showModel();
fetch("/api/health").then((r) => r.json()).then((h) => { server = h; showModel(); }).catch(() => {});

// New Financial MAS – browser UI.
// Streams NDJSON events from /api/analyze and renders the agent pipeline live.
// Security: every server/web-derived string is escaped (esc) before it touches innerHTML,
// and only http(s) links are rendered. Keys live only in this browser's localStorage.
const $ = (s) => document.querySelector(s);

const NODES = [
  ["planner", "🧭", "Plan"], ["market", "💹", "Market", 1], ["fundamentals", "📊", "Fundamentals", 1],
  ["news", "📰", "News", 1], ["risk", "⚠️", "Risk", 1], ["peers", "👥", "Peers", 1], ["verifier", "🔍", "Verify"], ["writer", "📝", "Report"],
];
const STARTERS = [
  "Is NVIDIA a buy for a 3-year horizon?",
  "Analyze Reliance Industries – valuation and risks",
  "What's the latest news sentiment on Tesla?",
  "Is HDFC Bank fairly valued vs its peers?",
  "Toyota Motor: buy, hold or sell?",
];
// List prices in USD per 1M tokens and per 1k web searches. Estimates – edit in Settings.
const DEFAULT_PRICES = {
  "gpt-5-mini": { in: 0.25, out: 2.0 }, "gpt-5": { in: 1.25, out: 10.0 },
  "gpt-4.1-mini": { in: 0.4, out: 1.6 }, "gpt-4.1": { in: 2.0, out: 8.0 }, web_search_per_1k: 10.0,
};

// ── storage ──────────────────────────────────────────────────────────────
const load = (k, d) => { try { return JSON.parse(localStorage.getItem(k)) ?? d; } catch { return d; } };
const store = {
  get settings() { return { key: "", fmpKey: "", model: "gpt-5-mini", depth: "medium", prices: DEFAULT_PRICES, ...load("fmas.settings", {}) }; },
  set settings(v) { localStorage.setItem("fmas.settings", JSON.stringify(v)); },
  get convs() { return load("fmas.convs", []); },
  set convs(v) {
    let list = v.slice(0, 40);
    for (;;) { // drop oldest analyses if the browser quota is hit
      try { localStorage.setItem("fmas.convs", JSON.stringify(list)); return; } catch { if (list.length <= 1) return; list = list.slice(0, -1); }
    }
  },
  get watch() { return load("fmas.watch", []); },
  set watch(v) { localStorage.setItem("fmas.watch", JSON.stringify(v)); },
};
let convs = store.convs, current = null, busy = false;

// ── helpers ──────────────────────────────────────────────────────────────
function md(text) {
  const out = []; let list = false;
  for (const raw of esc(text).split("\n")) {
    const l = raw.trim().replace(/\*\*(.+?)\*\*/g, "<b>$1</b>");
    const item = l.match(/^[-*•]\s+(.*)/);
    if (item) { if (!list) { out.push("<ul>"); list = true; } out.push(`<li>${item[1]}</li>`); continue; }
    if (list) { out.push("</ul>"); list = false; }
    if (/^#{1,4}\s/.test(l)) out.push(`<h2>${l.replace(/^#+\s/, "")}</h2>`);
    else if (l) out.push(`<p>${l}</p>`);
  }
  if (list) out.push("</ul>");
  return out.join("");
}
function reduce(events) {
  const s = { steps: {}, agents: {}, traces: {}, plan: null, verification: null, report: null, done: null, error: null };
  for (const e of events || []) {
    if (e.type === "step") s.steps[e.id] = e;
    else if (e.type === "plan") s.plan = e.plan;
    else if (e.type === "agent") s.agents[e.id] = e;
    else if (e.type === "trace") s.traces[e.id] = e.trace;
    else if (e.type === "verification") s.verification = e;
    else if (e.type === "report") s.report = e.report;
    else if (e.type === "done") s.done = e;
    else if (e.type === "error") s.error = e.error;
  }
  return s;
}
const finished = (s) => !!(s.done || s.error || (s.plan && !s.plan.is_valid_security));
function totals(usage) {
  return Object.values(usage || {}).reduce((a, x) => ({ i: a.i + x.input_tokens, o: a.o + x.output_tokens, w: a.w + (x.web_searches || 0) }), { i: 0, o: 0, w: 0 });
}
const recColor = (r) => ({ BUY: "#2b8a3e", HOLD: "#a66f00", SELL: "#c92a2a" }[r] || "#868e96");

// ── streaming ────────────────────────────────────────────────────────────
async function stream(query, onEvent) {
  const st = store.settings;
  try {
    const res = await fetch("/api/analyze", {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-OpenAI-Key": st.key },
      body: JSON.stringify({ query, model: st.model, search_context_size: st.depth }),
    });
    if (!res.ok) throw new Error(await errMsg(res));
    const reader = res.body.getReader(), dec = new TextDecoder(); let buf = "", ended = false;
    for (;;) {
      const { value, done } = await reader.read(); if (done) break;
      buf += dec.decode(value, { stream: true });
      let nl;
      while ((nl = buf.indexOf("\n")) >= 0) {
        const l = buf.slice(0, nl).trim(); buf = buf.slice(nl + 1);
        if (!l) continue;
        const e = JSON.parse(l); if (e.type === "done" || e.type === "error") ended = true; onEvent(e);
      }
    }
    if (!ended) onEvent({ type: "error", error: "The analysis was cut off before it finished. Try again or use a lower search depth." });
  } catch (err) {
    onEvent({ type: "error", error: err.message || "Network error" });
  }
}
async function errMsg(res) {
  try { const j = await res.json(); return typeof j.detail === "string" ? j.detail : `Invalid request (${res.status}).`; } catch { return `Request failed (${res.status})`; }
}

// ── analysis card ────────────────────────────────────────────────────────
function pipelineHTML(s, compact = false) {
  const chosen = s.plan?.is_valid_security ? s.plan.agents : null;
  return `<div class="pipeline ${compact ? "compact" : ""}">${NODES.map(([id, icon, label, par]) => {
    let st = s.steps[id]?.status || "";
    if (!st && finished(s)) st = "skipped";
    if (!st && par && chosen && !chosen.includes(id)) st = "skipped";
    return `<div class="node ${st}"><div class="dot">${icon}</div>${compact ? "" : esc(label)}${par && !compact ? '<div class="par">parallel</div>' : ""}${compact ? "" : `<div class="det">${esc(s.steps[id]?.detail || "")}</div>`}</div>`;
  }).join("")}</div>`;
}

function kpis(s) {
  const p = s.plan || {}, m = s.agents.market?.data || {}, f = s.agents.fundamentals?.data || {}, r = s.agents.risk?.data || {};
  const cur = m.currency || p.currency || "", dir = m.change_pct > 0 ? "up" : m.change_pct < 0 ? "down" : "";
  const k = [
    ["Price", isNum(m.price) ? `${cur} ${num(m.price)}` : "—", dir], ["Day change", pct(m.change_pct), dir],
    ["Market cap", big(m.market_cap, cur)], ["P/E (TTM)", num(f.pe_ttm, 1)], ["Fwd P/E", num(f.forward_pe, 1)],
    ["Rev growth", pct(f.revenue_growth_yoy_pct)], ["Net margin", isNum(f.net_margin_pct) ? num(f.net_margin_pct) + "%" : "—"],
    ["Debt / Equity", isNum(f.debt_to_equity) ? num(f.debt_to_equity) + "x" : "—"], ["Beta", num(r.beta)],
    ["Volatility 1y", isNum(r.volatility_1y_pct) ? num(r.volatility_1y_pct) + "%" : "—"],
  ];
  return `<div class="kpis">${k.map(([l, v, c]) => `<div class="kpi ${c || ""}"><small>${esc(l)}</small><b>${esc(v)}</b></div>`).join("")}</div>`;
}

function marketDataHTML(turn, s, idx, readOnly) {
  if (!s.report || !s.plan?.ticker) return "";
  if (readOnly && !turn.market?.prices) return "";
  const cur = s.agents.market?.data?.currency || s.plan.currency || "";
  if (!store.settings.fmpKey && !turn.market) {
    return `<div class="widget wide muted"><h4>Price chart, computed risk &amp; statements</h4><div class="hint">Add a free <a href="https://site.financialmodelingprep.com/developer/docs" target="_blank" rel="noopener noreferrer">Financial Modeling Prep</a> key in ⚙️ Settings to see a real price chart, risk computed from actual prices, and quarterly statements.</div></div>`;
  }
  if (!turn.market) return `<div class="widget wide muted"><h4>Price chart</h4><div class="hint">Loading market data…</div></div>`;
  if (turn.market.error) return `<div class="widget wide muted"><h4>Price chart</h4><div class="hint">⚠ ${esc(turn.market.error)} <button data-md="${idx}">Retry</button></div></div>`;
  return W.priceChart(turn.market, turn.chartRange || "1Y", idx) + W.realRisk(turn.market, s.agents.risk?.data) + W.statements(turn.market, cur);
}

function cardHTML(turn, idx, readOnly = false) {
  const s = reduce(turn.events);
  let h = pipelineHTML(s);
  if (s.error) return h + `<div class="bubble err">⚠ ${esc(s.error)}</div>`;
  if (s.plan && !s.plan.is_valid_security) return h + `<div class="reject">I can only analyse a specific listed stock or ETF. ${esc(s.plan.rejection_reason || "")}</div>`;
  const p = s.plan || {}, m = s.agents.market?.data || {}, rep = s.report;
  const cur = m.currency || p.currency || "";
  if (p.company_name) {
    h += `<div class="verdict">${rep ? `<div class="rec ${esc(rep.recommendation)}">${esc(rep.recommendation.replace("_", " "))}</div>` : ""}
      <div class="vmain"><div class="co">${esc(p.company_name)}<small>${esc(p.ticker)} · ${esc(p.exchange)}</small></div>
      <div class="head">${esc(rep ? rep.headline : p.user_focus)}</div></div>
      ${rep && !readOnly ? `<button class="watchbtn" data-watch="${idx}">${isWatched(p.ticker) ? "★ Watching" : "☆ Watch"}</button>` : ""}</div>`;
  }
  if (Object.keys(s.agents).length) h += kpis(s);
  const grid = [W.range52(m, cur), W.confidence(s.verification, rep), W.consensus(s.agents.risk?.data, m.price, cur), W.triggers(rep),
    W.sentiment(s.agents.news?.data), W.catalysts(s.agents.news?.data), W.peers(s.agents.peers?.data, cur), marketDataHTML(turn, s, idx, readOnly)].join("");
  if (grid.trim()) h += `<div class="grid">${grid}</div>`;
  if (rep) {
    const li = (a) => (a || []).map((x) => `<li>${esc(x)}</li>`).join("");
    h += `<div class="cols"><div class="box bull"><h4>▲ Bull case</h4><ul>${li(rep.bull_case)}</ul></div><div class="box bear"><h4>▼ Bear case</h4><ul>${li(rep.bear_case)}</ul></div></div>`;
    h += `<div class="report">${md(rep.report_markdown)}</div>`;
  }
  if (s.done) {
    const u = totals(s.done.usage), st = store.settings;
    const c = W.cost(s.done.usage, turn.model || st.model, st.prices);
    const nSrc = Object.values(s.agents).reduce((a, x) => a + (x.sources?.length || 0), 0);
    h += `<div class="meta"><span>⏱ ${esc(s.done.seconds)}s</span><span>🔎 ${u.w} searches</span><span>🧮 ${u.i.toLocaleString()} / ${u.o.toLocaleString()} tokens</span><span>💲 ≈ $${c.total.toFixed(4)}</span>
      <button data-src="${idx}">📚 ${nSrc} sources</button><button data-trace="${idx}">🧩 Trace</button><button data-cost="${idx}">💲 Cost</button>
      ${readOnly ? "" : `<button data-print="${idx}">🖨 PDF</button><button data-share="${idx}">🔗 Share link</button>`}</div>
      <div class="disclaimer">Generated by AI from live web sources. For education only, not investment advice. Verify figures before acting.</div>`;
    h += followupHTML(turn, idx, readOnly);
  }
  return h;
}

function followupHTML(turn, idx, readOnly) {
  const qa = (turn.followups || []).map((f) => `<div class="fq">❓ ${esc(f.q)}</div><div class="fa">${f.pending ? '<span class="cursor">Thinking</span>' : f.error ? `<span class="err">⚠ ${esc(f.error)}</span>` : md(f.a)}</div>`).join("");
  if (readOnly && !qa) return "";
  return `<div class="followup"><h4>💬 Ask about this analysis</h4>${qa}${readOnly ? "" : `<div class="fin"><input data-fq="${idx}" maxlength="500" placeholder="e.g. Why is the confidence only medium?"><button data-fsend="${idx}">Ask</button></div>`}</div>`;
}

// ── compare mode (#7) ────────────────────────────────────────────────────
function compareHTML(turn, idx) {
  const items = turn.items.map((it) => ({ it, s: reduce(it.events) }));
  const col = (fn) => items.map(({ s }) => `<td>${fn(s)}</td>`).join("");
  const val = (a, k) => (s) => s.agents[a]?.data?.[k];
  const rows = [
    ["Recommendation", (s) => s.report ? `<span class="rec small ${esc(s.report.recommendation)}">${esc(s.report.recommendation.replace("_", " "))}</span>` : s.error ? "⚠" : "…"],
    ["Confidence", (s) => s.report ? `<span class="conf ${esc(s.report.confidence)}">${esc(s.report.confidence)}</span>` : "—"],
    ["Data quality", (s) => s.verification ? `<span class="quality ${esc(s.verification.quality)}">${esc(s.verification.score)}</span>` : "—"],
    ["Price", (s) => { const m = s.agents.market?.data || {}; return isNum(m.price) ? `${esc(m.currency || "")} ${num(m.price)}` : "—"; }],
    ["Day change", (s) => pct(val("market", "change_pct")(s))],
    ["Market cap", (s) => big(val("market", "market_cap")(s))],
    ["P/E (TTM)", (s) => num(val("fundamentals", "pe_ttm")(s), 1)],
    ["Rev growth", (s) => pct(val("fundamentals", "revenue_growth_yoy_pct")(s))],
    ["Net margin", (s) => { const v = val("fundamentals", "net_margin_pct")(s); return isNum(v) ? num(v) + "%" : "—"; }],
    ["Debt / Equity", (s) => num(val("fundamentals", "debt_to_equity")(s))],
    ["Beta", (s) => num(val("risk", "beta")(s))],
    ["Volatility 1y", (s) => { const v = val("risk", "volatility_1y_pct")(s); return isNum(v) ? num(v) + "%" : "—"; }],
    ["Analyst target", (s) => num(val("risk", "analyst_target_price")(s))],
    ["News sentiment", (s) => esc(s.agents.news?.data?.overall_sentiment || "—")],
  ];
  const head = items.map(({ it, s }) => `<th>${esc(s.plan?.company_name || it.query)}<small>${esc(s.plan?.ticker || "")}</small>${pipelineHTML(s, true)}</th>`).join("");
  let h = `<div class="widget wide"><h4>⚖️ Side-by-side comparison</h4><div class="cmpwrap"><table class="cmp"><tr><th></th>${head}</tr>${rows.map(([l, f]) => `<tr><td>${esc(l)}</td>${col(f)}</tr>`).join("")}</table></div></div>`;
  h += items.map(({ it }, j) => `<details class="sub"><summary>Full analysis: ${esc(it.query)}</summary>${cardHTML(it, `${idx}.${j}`, true)}</details>`).join("");
  return h;
}

// ── conversation UI ──────────────────────────────────────────────────────
function turnHTML(t, i) {
  const user = t.type === "compare" ? `Compare: ${t.items.map((x) => x.query).join("  vs  ")}` : t.query;
  return `<div class="msg user"><div class="bubble">${esc(user)}</div></div><div class="msg assistant" id="turn${i}">${t.type === "compare" ? compareHTML(t, i) : cardHTML(t, i, current?.shared)}</div>`;
}
function render() {
  const msgs = $("#messages"); msgs.innerHTML = "";
  $("#empty").hidden = !!current?.turns.length;
  $("#convTitle").textContent = current?.title || "New analysis";
  $("#sharedBar").hidden = !current?.shared;
  (current?.turns || []).forEach((t, i) => msgs.insertAdjacentHTML("beforeend", turnHTML(t, i)));
  msgs.scrollTop = msgs.scrollHeight;
  renderList(); renderWatch();
}
function updateTurn(i, scroll = true) {
  const el = $(`#turn${i}`); if (!el) return;
  const open = [...el.querySelectorAll("details")].map((d) => d.open);
  el.innerHTML = current.turns[i].type === "compare" ? compareHTML(current.turns[i], i) : cardHTML(current.turns[i], i, current.shared);
  el.querySelectorAll("details").forEach((d, k) => { if (open[k]) d.open = true; });
  if (scroll) { const msgs = $("#messages"); msgs.scrollTop = msgs.scrollHeight; }
}
function renderList() {
  const q = $("#convSearch").value.toLowerCase(), ul = $("#convList"); ul.innerHTML = "";
  for (const c of convs.filter((c) => c.title.toLowerCase().includes(q))) {
    const last = c.turns.at(-1), rec = last?.type === "compare" ? "VS" : reduce(last?.events).report?.recommendation;
    const color = recColor(rec);
    const li = document.createElement("li"); if (c.id === current?.id) li.className = "active";
    li.innerHTML = `<span>${esc(c.title)}</span>${rec ? `<span class="tag" style="background:${color}22;color:${color}">${esc(rec.replace("INSUFFICIENT_DATA", "N/A"))}</span>` : ""}<b class="del" title="Delete">✕</b>`;
    li.onclick = (e) => {
      if (e.target.classList.contains("del")) { convs = convs.filter((x) => x.id !== c.id); store.convs = convs; if (current?.id === c.id) current = null; render(); return; }
      if (!busy) { current = c; render(); }
    };
    ul.appendChild(li);
  }
}
function save() { if (current.shared) return; convs = [current, ...convs.filter((c) => c.id !== current.id)]; store.convs = convs; }
function setBusy(b) { busy = b; $("#send").disabled = b; $("#compareBtn").disabled = b; }

// ── run an analysis ──────────────────────────────────────────────────────
async function analyze(query) {
  query = query.trim(); if (!query || busy) return;
  const st = store.settings;
  if (!st.key) { openSettings(); return; }
  if (!current || current.shared) current = { id: crypto.randomUUID(), title: query.slice(0, 60), turns: [] };
  const turn = { query, model: st.model, events: [], followups: [] }, i = current.turns.push(turn) - 1;
  setBusy(true); $("#input").value = ""; render();
  await stream(query, (e) => { turn.events.push(e); updateTurn(i); });
  const s = reduce(turn.events);
  if (s.plan?.company_name && current.turns.length === 1) current.title = `${s.plan.company_name} (${s.plan.ticker})`;
  recordWatch(s);
  save(); setBusy(false); render();
  loadMarket(i);
}

async function compare(queries) {
  const st = store.settings;
  if (!st.key) { openSettings(); return; }
  queries = queries.map((q) => q.trim()).filter(Boolean).slice(0, 3);
  if (queries.length < 2 || busy) return;
  current = { id: crypto.randomUUID(), title: `Compare: ${queries.join(" vs ")}`.slice(0, 60), turns: [] };
  const turn = { type: "compare", model: st.model, items: queries.map((q) => ({ query: q, model: st.model, events: [], followups: [] })) };
  const i = current.turns.push(turn) - 1;
  setBusy(true); render();
  let pending = 0;
  const tick = () => { if (!pending) { pending = requestAnimationFrame(() => { pending = 0; updateTurn(i, false); }); } };
  await Promise.all(turn.items.map((it) => stream(it.query, (e) => { it.events.push(e); tick(); })));
  const names = turn.items.map((it) => reduce(it.events).plan?.ticker).filter(Boolean);
  if (names.length) current.title = `Compare: ${names.join(" vs ")}`;
  turn.items.forEach((it) => recordWatch(reduce(it.events)));
  save(); setBusy(false); render();
}

// ── market data (#11–13) ─────────────────────────────────────────────────
async function loadMarket(i) {
  const turn = current?.turns[i], st = store.settings; if (!turn || turn.type === "compare") return;
  const s = reduce(turn.events);
  if (!s.report || !s.plan?.ticker || !st.fmpKey) return;
  turn.market = null; updateTurn(i, false);
  try {
    const res = await fetch("/api/marketdata", { method: "POST", headers: { "Content-Type": "application/json", "X-Data-Key": st.fmpKey },
      body: JSON.stringify({ symbol: s.plan.ticker, currency: s.agents.market?.data?.currency || s.plan.currency }) });
    turn.market = res.ok ? await res.json() : { error: await errMsg(res) };
  } catch { turn.market = { error: "Network error" }; }
  save(); updateTurn(i, false);
}

// ── follow-up chat (#9) ──────────────────────────────────────────────────
async function askFollowup(i, q) {
  const turn = current.turns[i]; q = (q || "").trim(); if (!q || !turn) return;
  const st = store.settings; if (!st.key) { openSettings(); return; }
  const s = reduce(turn.events);
  const context = { plan: s.plan, data: Object.fromEntries(Object.entries(s.agents).map(([k, v]) => [k, v.data])), verification: s.verification, report: s.report, computed_risk: turn.market?.metrics };
  const history = (turn.followups || []).filter((f) => f.a).slice(-5).map((f) => ({ q: f.q, a: f.a }));
  const f = { q, pending: true }; (turn.followups ||= []).push(f); updateTurn(i);
  try {
    const res = await fetch("/api/followup", { method: "POST", headers: { "Content-Type": "application/json", "X-OpenAI-Key": st.key },
      body: JSON.stringify({ question: q, context, history, model: st.model }) });
    if (!res.ok) throw new Error(await errMsg(res));
    f.a = (await res.json()).answer;
  } catch (e) { f.error = e.message; }
  delete f.pending; save(); updateTurn(i); $(`[data-fq="${i}"]`)?.focus();
}

// ── watchlist (#8) ───────────────────────────────────────────────────────
const isWatched = (t) => !!t && store.watch.some((w) => w.ticker === t);
function toggleWatch(i) {
  const s = reduce(current.turns[i].events), t = s.plan?.ticker; if (!t) return;
  let w = store.watch;
  if (w.some((x) => x.ticker === t)) w = w.filter((x) => x.ticker !== t);
  else w.unshift({ ticker: t, name: s.plan.company_name, history: [] });
  store.watch = w; recordWatch(s); updateTurn(i, false); renderWatch();
}
function recordWatch(s) {
  const t = s.plan?.ticker, w = store.watch, item = w.find((x) => x.ticker === t);
  if (!item || !s.report) return;
  const last = item.history.at(-1), entry = { rec: s.report.recommendation, conf: s.report.confidence, price: s.agents.market?.data?.price ?? null, at: new Date().toISOString() };
  if (!last || last.at.slice(0, 16) !== entry.at.slice(0, 16)) item.history = [...item.history, entry].slice(-10);
  store.watch = w;
}
function renderWatch() {
  const ul = $("#watchList"), w = store.watch;
  $("#watchLabel").hidden = !w.length;
  ul.innerHTML = w.map((x, k) => {
    const last = x.history.at(-1), prev = x.history.at(-2);
    const change = last && prev && prev.rec !== last.rec ? `<small class="chg">${esc(prev.rec)} → ${esc(last.rec)}</small>` : "";
    const c = recColor(last?.rec);
    return `<li data-wk="${k}" title="Open latest analysis"><span>${esc(x.name || x.ticker)} <small>${esc(x.ticker)}</small>${change}</span>${last ? `<span class="tag" style="background:${c}22;color:${c}">${esc(last.rec.replace("INSUFFICIENT_DATA", "N/A"))}</span>` : ""}<b class="rerun" data-rerun="${k}" title="Re-run analysis">↻</b></li>`;
  }).join("");
}
$("#watchList").onclick = (e) => {
  const w = store.watch;
  const rr = e.target.closest("[data-rerun]");
  if (rr) { const x = w[+rr.dataset.rerun]; if (!busy) { current = null; analyze(`Re-analyse ${x.name} (${x.ticker}): buy, hold or sell?`); } return; }
  const li = e.target.closest("[data-wk]"); if (!li || busy) return;
  const t = w[+li.dataset.wk].ticker;
  const conv = convs.find((c) => c.turns.some((tu) => tu.type !== "compare" && reduce(tu.events).plan?.ticker === t));
  if (conv) { current = conv; render(); }
};

// ── side panels: sources, trace (#14), cost (#10) ────────────────────────
function turnAt(key) { const [a, b] = String(key).split(".").map(Number); const t = current.turns[a]; return b == null ? t : t.items[b]; }
function openPanel(title, html) { $("#panelTitle").textContent = title; $("#panelBody").innerHTML = html; $("#panel").hidden = false; }
function showSources(key) {
  const s = reduce(turnAt(key).events);
  openPanel("Sources", Object.entries(s.agents).map(([id, a]) => `<div class="srcgrp">${esc(id)}</div>` + ((a.sources || []).map((x) => {
    const u = safeUrl(x.url); if (!u) return "";
    let host = ""; try { host = new URL(u).hostname; } catch {}
    return `<a href="${esc(u)}" target="_blank" rel="noopener noreferrer" title="${esc(x.title)}">${esc(x.title)}<small>${esc(host)}</small></a>`;
  }).join("") || '<div class="hint">No sources cited.</div>')).join(""));
}
function showTrace(key) {
  const s = reduce(turnAt(key).events), usage = s.done?.usage || {};
  const raw = { planner: s.plan, verifier: s.verification, writer: s.report };
  openPanel("Agent trace", NODES.filter(([id]) => s.steps[id]).map(([id, icon, label]) => {
    const t = s.traces[id] || {}, u = usage[id], st = s.steps[id];
    const data = raw[id] ?? s.agents[id]?.data;
    return `<div class="trace ${esc(st.status)}"><div class="th">${icon} <b>${esc(label)}</b><span>${isNum(t.ms) ? (t.ms / 1000).toFixed(1) + "s" : ""}</span></div>
      <div class="hint">${esc(st.detail)}${u ? ` · ${u.input_tokens.toLocaleString()} in / ${u.output_tokens.toLocaleString()} out · ${u.web_searches} searches` : ""}</div>
      ${t.brief ? `<div class="tb"><b>Brief:</b> ${esc(t.brief)}</div>` : ""}
      ${t.queries?.length ? `<div class="tb"><b>Searches:</b><ul>${t.queries.map((q) => `<li>${esc(q)}</li>`).join("")}</ul></div>` : ""}
      ${data ? `<details><summary>Raw output (JSON)</summary><pre>${esc(JSON.stringify(data, null, 2))}</pre></details>` : ""}</div>`;
  }).join(""));
}
function showCost(key) {
  const t = turnAt(key), s = reduce(t.events), st = store.settings, model = t.model || st.model;
  const c = W.cost(s.done?.usage, model, st.prices);
  let all = 0;
  for (const cv of convs) for (const tu of cv.turns) for (const it of tu.type === "compare" ? tu.items : [tu]) {
    const d = reduce(it.events).done; if (d) all += W.cost(d.usage, it.model || st.model, st.prices).total;
  }
  openPanel("Cost estimate", `<div class="hint">Model <b>${esc(model)}</b> · prices from Settings (USD per 1M tokens, per 1k searches). Estimates only.</div>
    <table><tr><th>Node</th><th>In</th><th>Out</th><th>Searches</th><th>$</th></tr>
    ${c.rows.map((r) => `<tr><td>${esc(r.node)}</td><td>${r.input_tokens.toLocaleString()}</td><td>${r.output_tokens.toLocaleString()}</td><td>${r.web_searches || 0}</td><td>${r.cost.toFixed(4)}</td></tr>`).join("")}
    <tr><th>This run</th><td></td><td></td><td></td><th>${c.total.toFixed(4)}</th></tr></table>
    <div class="kpi"><small>All saved analyses in this browser</small><b>$${all.toFixed(4)}</b></div>`);
}

// ── share link & PDF (#16) ───────────────────────────────────────────────
const b64url = (bytes) => btoa(String.fromCharCode(...bytes)).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
const unb64url = (s) => Uint8Array.from(atob(s.replace(/-/g, "+").replace(/_/g, "/")), (c) => c.charCodeAt(0));
async function gz(str, dir) {
  const cs = dir === "c" ? new CompressionStream("gzip") : new DecompressionStream("gzip");
  const input = dir === "c" ? new TextEncoder().encode(str) : str;
  const out = new Uint8Array(await new Response(new Blob([input]).stream().pipeThrough(cs)).arrayBuffer());
  return dir === "c" ? out : new TextDecoder().decode(out);
}
async function shareLink(i) {
  const t = current.turns[i];
  const slim = { query: t.query, model: t.model, events: t.events.filter((e) => e.type !== "step" || e.status !== "active"), followups: (t.followups || []).filter((f) => f.a) };
  const data = b64url(await gz(JSON.stringify({ title: current.title, turn: slim }), "c"));
  const url = `${location.origin}/#share=${data}`;
  try { await navigator.clipboard.writeText(url); toast(url.length > 30000 ? "Link copied (it's long – some apps may cut it)." : "Share link copied to clipboard."); }
  catch { prompt("Copy this link:", url); }
}
async function openShared() {
  const m = location.hash.match(/^#share=([\w-]+)$/); if (!m) return;
  try {
    const d = JSON.parse(await gz(unb64url(m[1]), "d"));
    if (!d?.turn || !Array.isArray(d.turn.events)) throw 0;
    current = { id: "shared", title: String(d.title || "Shared analysis").slice(0, 80), turns: [d.turn], shared: true };
    render();
  } catch { toast("That share link is invalid or damaged."); }
}
$("#saveShared").onclick = () => { if (!current?.shared) return; current = { ...current, id: crypto.randomUUID(), shared: false }; save(); history.replaceState(null, "", "/"); render(); };
function printTurn(i) {
  document.body.classList.add("printing"); $(`#turn${i}`).classList.add("print-target");
  $(`#turn${i}`).querySelectorAll("details").forEach((d) => (d.open = true));
  window.print();
  document.body.classList.remove("printing"); $(`#turn${i}`).classList.remove("print-target");
}
function toast(msg) { const t = $("#toast"); t.textContent = msg; t.hidden = false; clearTimeout(t._h); t._h = setTimeout(() => (t.hidden = true), 3500); }

// ── message area events ──────────────────────────────────────────────────
$("#messages").addEventListener("click", (e) => {
  const b = e.target.closest("button,[data-range]"); if (!b) return;
  const d = b.dataset;
  if (d.src) showSources(d.src);
  else if (d.trace) showTrace(d.trace);
  else if (d.cost) showCost(d.cost);
  else if (d.print) printTurn(+d.print);
  else if (d.share) shareLink(+d.share);
  else if (d.watch) toggleWatch(+d.watch);
  else if (d.md) loadMarket(+d.md);
  else if (d.fsend) { const inp = $(`[data-fq="${d.fsend}"]`); askFollowup(+d.fsend, inp.value); }
  else if (d.range) { current.turns[+d.turn].chartRange = d.range; save(); updateTurn(+d.turn, false); }
});
$("#messages").addEventListener("keydown", (e) => { if (e.key === "Enter" && e.target.dataset.fq) { e.preventDefault(); askFollowup(+e.target.dataset.fq, e.target.value); } });
$("#closePanel").onclick = () => ($("#panel").hidden = true);

function exportMd() {
  if (!current) return;
  const parts = [`# ${current.title}\n`];
  for (const t of current.turns) for (const it of t.type === "compare" ? t.items : [t]) {
    const s = reduce(it.events);
    parts.push(`> ${it.query}\n`);
    if (s.report) parts.push(`**${s.report.recommendation}** · Confidence ${s.report.confidence}\n\n${s.report.report_markdown}\n`);
    if (s.report?.verdict_triggers?.length) parts.push("### What would change the verdict\n" + s.report.verdict_triggers.map((x) => `- ${x}`).join("\n") + "\n");
    for (const f of it.followups || []) if (f.a) parts.push(`**Q:** ${f.q}\n\n${f.a}\n`);
    const src = Object.values(s.agents).flatMap((a) => a.sources || []);
    if (src.length) parts.push("### Sources\n" + src.map((x) => `- [${x.title}](${x.url})`).join("\n") + "\n");
  }
  parts.push("_For education only. Not investment advice._\n");
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([parts.join("\n")], { type: "text/markdown" }));
  a.download = `${current.title.replace(/[^\w]+/g, "_")}.md`; a.click();
}

// ── settings & wiring ────────────────────────────────────────────────────
function refreshSettingsUI() {
  const st = store.settings;
  $("#modelBadge").textContent = `${st.model} · web search${st.fmpKey ? " · FMP" : ""}`;
  $("#keyBar").hidden = !!st.key;
}
function openSettings(e) {
  e?.preventDefault?.(); const st = store.settings;
  $("#apiKey").value = st.key; $("#fmpKey").value = st.fmpKey; $("#model").value = st.model; $("#depth").value = st.depth;
  $("#prices").value = JSON.stringify(st.prices, null, 1); $("#settings").showModal();
}
$("#openSettings").onclick = $("#keyBarLink").onclick = openSettings;
$("#saveSettings").onclick = () => {
  let prices = DEFAULT_PRICES;
  try { prices = JSON.parse($("#prices").value); } catch { toast("Prices JSON is invalid – kept the defaults."); }
  store.settings = { key: $("#apiKey").value.trim(), fmpKey: $("#fmpKey").value.trim(), model: $("#model").value, depth: $("#depth").value, prices };
  $("#settings").close(); refreshSettingsUI(); render();
};
$("#resetPrices").onclick = () => ($("#prices").value = JSON.stringify(DEFAULT_PRICES, null, 1));
$("#clearKey").onclick = () => { store.settings = { ...store.settings, key: "", fmpKey: "" }; $("#apiKey").value = ""; $("#fmpKey").value = ""; refreshSettingsUI(); };
$("#newChat").onclick = () => { if (!busy) { current = null; history.replaceState(null, "", "/"); render(); $("#input").focus(); } };
$("#exportChat").onclick = exportMd;
$("#convSearch").oninput = renderList;
$("#send").onclick = () => analyze($("#input").value);
$("#input").addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); analyze($("#input").value); } });
$("#input").addEventListener("input", (e) => { e.target.style.height = "auto"; e.target.style.height = e.target.scrollHeight + "px"; });
$("#compareBtn").onclick = () => $("#compareDlg").showModal();
$("#closeCompare").onclick = () => $("#compareDlg").close();
$("#runCompare").onclick = () => {
  const qs = [...document.querySelectorAll(".cmpq")].map((x) => x.value);
  if (qs.filter((q) => q.trim()).length < 2) { toast("Enter at least two stocks."); return; }
  $("#compareDlg").close(); compare(qs);
};
$("#starter").innerHTML = STARTERS.map((s) => `<button>${esc(s)}</button>`).join("");
$("#starter").onclick = (e) => { if (e.target.tagName === "BUTTON") analyze(e.target.textContent); };
refreshSettingsUI(); render(); openShared();

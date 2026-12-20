// Widgets: pure functions that turn analysis data into HTML strings.
// Every value from the server or the web goes through esc(); links only if http(s).
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const safeUrl = (u) => (/^https?:\/\//i.test(u || "") ? u : null);
const isNum = (v) => typeof v === "number" && isFinite(v);
const num = (v, d = 2) => (!isNum(v) ? "—" : Number(v).toLocaleString(undefined, { maximumFractionDigits: d }));
const big = (v, cur) => (!isNum(v) ? "—" : `${cur ? cur + " " : ""}${Intl.NumberFormat(undefined, { notation: "compact", maximumFractionDigits: 2 }).format(v)}`);
const pct = (v) => (!isNum(v) ? "—" : `${v > 0 ? "+" : ""}${num(v)}%`);
const clamp = (x, a, b) => Math.max(a, Math.min(b, x));
const widget = (title, body, cls = "") => `<div class="widget ${cls}"><h4>${title}</h4>${body}</div>`;

const W = {
  // #2 – where the price sits inside its 52-week range
  range52(m, cur) {
    const { price, week52_low: lo, week52_high: hi } = m || {};
    if (![price, lo, hi].every(isNum) || hi <= lo) return "";
    const p = clamp(((price - lo) / (hi - lo)) * 100, 0, 100);
    const fromHi = ((price / hi - 1) * 100).toFixed(1), fromLo = ((price / lo - 1) * 100).toFixed(1);
    return widget("52-week range", `<div class="rng"><div class="track"><div class="fill" style="width:${p}%"></div><div class="pin" style="left:${p}%"><span>${esc(cur)} ${num(price)}</span></div></div>
      <div class="ends"><span>${num(lo)}<small> low (+${fromLo}%)</small></span><span>${num(hi)}<small> high (${fromHi}%)</small></span></div></div>`);
  },

  // #6 – verifier score as a gauge, with a tooltip on each check
  confidence(v, rep) {
    if (!v) return "";
    const L = 157, color = { good: "#2b8a3e", fair: "#e67700", poor: "#c92a2a" }[v.quality];
    const checks = v.checks.map((c) => `<div class="check ${esc(c.level)}" title="${esc(c.msg)}">${esc(c.msg)}</div>`).join("");
    return widget("Data confidence", `<div class="gauge"><svg viewBox="0 0 120 70" role="img" aria-label="Data quality ${esc(v.score)} of 100">
      <path d="M10 62 A50 50 0 0 1 110 62" fill="none" stroke="#eee" stroke-width="11" stroke-linecap="round"/>
      <path d="M10 62 A50 50 0 0 1 110 62" fill="none" stroke="${color}" stroke-width="11" stroke-linecap="round" stroke-dasharray="${(L * v.score) / 100} ${L}"/>
      <text x="60" y="56" text-anchor="middle" font-size="20" font-weight="700" fill="#1f2328">${esc(v.score)}</text></svg>
      <div><span class="quality ${esc(v.quality)}">${esc(v.quality)}</span>${rep ? ` <span class="conf ${esc(rep.confidence)}">Confidence ${esc(rep.confidence)}</span>` : ""}
      <details><summary>Why?</summary>${checks}</details></div></div>`);
  },

  // #1 – analyst ratings split and target-price range with the current price marked
  consensus(r, price, cur) {
    if (!r) return "";
    const b = r.analyst_buy, h = r.analyst_hold, s = r.analyst_sell;
    let html = "";
    if ([b, h, s].some(isNum)) {
      const t = (b || 0) + (h || 0) + (s || 0) || 1, w = (x) => (((x || 0) / t) * 100).toFixed(1);
      html += `<div class="stack"><div class="b" style="width:${w(b)}%">${b || ""}</div><div class="h" style="width:${w(h)}%">${h || ""}</div><div class="s" style="width:${w(s)}%">${s || ""}</div></div>
        <div class="legend"><i class="b"></i>Buy <i class="h"></i>Hold <i class="s"></i>Sell · ${t} analysts</div>`;
    } else if (r.analyst_consensus) html += `<div class="hint">${esc(r.analyst_consensus)}</div>`;
    const lo = r.target_low, avg = r.analyst_target_price, hi = r.target_high;
    if ([lo, hi].every(isNum) && hi > lo) {
      const span = Math.max(hi, price || hi) - Math.min(lo, price || lo), base = Math.min(lo, price || lo);
      const at = (x) => clamp(((x - base) / span) * 100, 0, 100);
      html += `<div class="tgt"><div class="band" style="left:${at(lo)}%;width:${at(hi) - at(lo)}%"></div>
        ${isNum(avg) ? `<div class="mk avg" style="left:${at(avg)}%" title="Average target ${num(avg)}"></div>` : ""}
        ${isNum(price) ? `<div class="mk now" style="left:${at(price)}%" title="Current price ${num(price)}"></div>` : ""}</div>
        <div class="ends"><span>Low ${num(lo)}</span><span>${isNum(avg) ? `Avg ${num(avg)}` : ""}${isNum(avg) && isNum(price) ? ` (${pct((avg / price - 1) * 100)} upside)` : ""}</span><span>High ${num(hi)}</span></div>`;
    } else if (isNum(avg)) html += `<div class="hint">Average target ${esc(cur)} ${num(avg)}${isNum(price) ? ` (${pct((avg / price - 1) * 100)})` : ""}</div>`;
    return html ? widget("Analyst consensus", html) : "";
  },

  // #15 – what would change the verdict
  triggers(rep) {
    if (!rep?.verdict_triggers?.length) return "";
    return widget("What would change the verdict", `<ul>${rep.verdict_triggers.map((t) => `<li>${esc(t)}</li>`).join("")}</ul>`, "triggers");
  },

  // #3 – valuation vs peers
  peers(p, cur) {
    if (!p?.rows?.length) return "";
    const rows = p.rows.map((r) => `<tr class="${r.is_subject ? "subj" : ""}"><td>${esc(r.name)} <small>${esc(r.ticker)}</small></td><td>${big(r.market_cap)}</td><td>${num(r.pe_ttm, 1)}</td><td>${isNum(r.net_margin_pct) ? num(r.net_margin_pct, 1) + "%" : "—"}</td><td>${pct(r.revenue_growth_yoy_pct)}</td></tr>`).join("");
    return widget("Valuation vs peers", `<table><tr><th>Company</th><th>Mkt cap</th><th>P/E</th><th>Net margin</th><th>Rev growth</th></tr>${rows}</table><div class="hint">${esc(p.commentary)}</div>`, "wide");
  },

  // #4 – news sentiment over the last 30 days
  sentiment(n) {
    if (!n?.items?.length) return "";
    const end = Date.now(), start = end - 30 * 864e5;
    const dots = [];
    for (const it of n.items) {
      const t = Date.parse(it.date || "");
      const cls = { positive: "pos", negative: "neg" }[(it.sentiment || "").toLowerCase()] || "neu";
      const tip = `${it.date || ""} ${it.headline} – ${it.why_it_matters}`;
      const u = safeUrl(it.url);
      if (isNaN(t)) continue; // undated items still appear in the headline list below
      const left = clamp(((t - start) / (end - start)) * 100, 0, 100);
      const tag = u ? `a href="${esc(u)}" target="_blank" rel="noopener noreferrer"` : "span";
      dots.push(`<${tag} class="sdot ${cls}" style="left:${left}%" title="${esc(tip)}"></${tag.split(" ")[0]}>`);
    }
    return widget(`News sentiment · <span class="sent ${esc(n.overall_sentiment)}">${esc(n.overall_sentiment)}</span>`,
      `<div class="tl">${dots.join("")}</div><div class="ends"><span>30 days ago</span><span>today</span></div>
       <div class="legend"><i class="pos"></i>positive <i class="neg"></i>negative <i class="neu"></i>neutral · click a dot to open the article</div>
       <details><summary>Headlines</summary>${n.items.map((i) => `<div class="check">${esc(i.date || "")} – <b>${esc(i.headline)}</b>: ${esc(i.why_it_matters)}</div>`).join("")}</details>`);
  },

  // #5 – catalyst calendar
  catalysts(n) {
    const list = (n?.upcoming_catalysts || []).filter((c) => c && c.event);
    if (!list.length) return "";
    const icon = { earnings: "📊", dividend: "💵", product: "🚀", regulatory: "⚖️", macro: "🌐" };
    const soon = Date.now() + 14 * 864e5;
    list.sort((a, b) => String(a.date || "9999").localeCompare(String(b.date || "9999")));
    return widget("Catalyst calendar", list.map((c) => {
      const t = Date.parse(c.date || ""), near = !isNaN(t) && t <= soon;
      return `<div class="cal ${near ? "near" : ""}"><span class="cd">${esc(c.date || "TBA")}</span><span>${icon[(c.kind || "").toLowerCase()] || "📌"} ${esc(c.event)}</span></div>`;
    }).join(""));
  },

  // #11 – price chart with volume, 1M / 6M / 1Y
  priceChart(md, range, turnIdx) {
    const days = { "1M": 22, "6M": 130, "1Y": 260 }[range] || 260;
    const p = (md?.prices || []).slice(-days);
    if (p.length < 2) return "";
    const W_ = 600, H = 170, VH = 36, closes = p.map((x) => x.close), vols = p.map((x) => x.volume);
    const lo = Math.min(...closes), hi = Math.max(...closes), vmax = Math.max(...vols) || 1;
    const x = (i) => (i / (p.length - 1)) * W_, y = (c) => H - ((c - lo) / (hi - lo || 1)) * (H - 10) - 5;
    const path = closes.map((c, i) => `${i ? "L" : "M"}${x(i).toFixed(1)} ${y(c).toFixed(1)}`).join("");
    const up = closes.at(-1) >= closes[0], col = up ? "#2b8a3e" : "#c92a2a";
    const bw = Math.max(1, W_ / p.length - 1);
    const bars = vols.map((v, i) => `<rect x="${(x(i) - bw / 2).toFixed(1)}" y="${(H + VH - (v / vmax) * VH).toFixed(1)}" width="${bw.toFixed(1)}" height="${((v / vmax) * VH).toFixed(1)}" fill="#adb5bd"/>`).join("");
    const btn = (r) => `<button class="rbtn ${r === range ? "on" : ""}" data-range="${r}" data-turn="${turnIdx}">${r}</button>`;
    return widget(`Price · ${esc(md.symbol)} <span class="rbtns">${["1M", "6M", "1Y"].map(btn).join("")}</span>`,
      `<svg class="chart" viewBox="0 0 ${W_} ${H + VH + 4}" preserveAspectRatio="none" role="img" aria-label="Price chart">
        <path d="${path} L${W_} ${H} L0 ${H}Z" fill="${col}" opacity=".08"/><path d="${path}" fill="none" stroke="${col}" stroke-width="2" vector-effect="non-scaling-stroke"/>${bars}</svg>
       <div class="ends"><span>${esc(p[0].date)} · ${num(p[0].close)}</span><span>range ${num(lo)} – ${num(hi)} · ${pct((closes.at(-1) / closes[0] - 1) * 100)}</span><span>${esc(p.at(-1).date)} · ${num(closes.at(-1))}</span></div>`, "wide");
  },

  // #12 – risk computed from real prices vs what the Risk agent reported
  realRisk(md, r) {
    const m = md?.metrics; if (!m || !Object.keys(m).length) return "";
    const rows = [["Beta" + (md.benchmark ? ` vs ${md.benchmark}` : ""), r?.beta, m.beta, ""], ["Volatility 1y", r?.volatility_1y_pct, m.volatility_1y_pct, "%"], ["Max drawdown 1y", r?.max_drawdown_1y_pct, m.max_drawdown_1y_pct, "%"]];
    const flag = (a, b) => (isNum(a) && isNum(b) && Math.abs(a - b) / Math.max(Math.abs(b), 1e-9) > 0.25 ? ` <span class="flag" title="Web-reported value differs from the computed one by more than 25%">⚠ differs</span>` : isNum(a) && isNum(b) ? ` <span class="okf">✓</span>` : "");
    return widget("Risk: computed vs reported", `<table><tr><th>Metric</th><th>Reported (web)</th><th>Computed (${esc(m.days)} days)</th></tr>
      ${rows.map(([l, a, b, u]) => `<tr><td>${esc(l)}</td><td>${isNum(a) ? num(a) + u : "—"}</td><td>${isNum(b) ? num(b) + u : "—"}${flag(a, b)}</td></tr>`).join("")}
      <tr><td>1-year return</td><td>—</td><td>${pct(m.return_1y_pct)}</td></tr></table>`);
  },

  // #13 – quarterly revenue and net income
  statements(md, cur) {
    const s = (md?.statements || []).filter((x) => isNum(x.revenue));
    if (!s.length) return "";
    const max = Math.max(...s.map((x) => Math.max(x.revenue, Math.abs(x.net_income || 0)))) || 1;
    const bars = s.map((x) => `<div class="q"><div class="bars"><div class="rev" style="height:${(x.revenue / max) * 100}%" title="Revenue ${big(x.revenue, cur)}"></div><div class="ni ${x.net_income < 0 ? "neg" : ""}" style="height:${(Math.abs(x.net_income || 0) / max) * 100}%" title="Net income ${big(x.net_income, cur)}"></div></div><small>${esc(x.period || x.date)}</small></div>`).join("");
    return widget("Quarterly revenue & net income", `<div class="qs">${bars}</div><div class="legend"><i class="rev"></i>Revenue <i class="ni"></i>Net income · latest ${big(s.at(-1).revenue, cur)} / ${big(s.at(-1).net_income, cur)}</div>`);
  },

  // #10 – cost estimate from token usage
  cost(usage, model, prices) {
    const p = prices[model] || { in: 0, out: 0 }, ws = prices.web_search_per_1k || 0;
    let total = 0; const rows = [];
    for (const [node, u] of Object.entries(usage || {})) {
      const c = (u.input_tokens * p.in + u.output_tokens * p.out) / 1e6 + ((u.web_searches || 0) * ws) / 1000;
      total += c; rows.push({ node, ...u, cost: c });
    }
    return { total, rows };
  },
};
window.W = W; window.esc = esc; window.safeUrl = safeUrl; window.fmt = { num, big, pct, isNum };

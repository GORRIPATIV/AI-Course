"use strict";
// Text from the AI or the web is always added as text, never as HTML.
function el(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) if (v) node.setAttribute(k, v);
  node.append(...children.flat().filter((c) => c !== null && c !== undefined && c !== false));
  return node;
}

// ── numbers ─────────────────────────────────────────────────────────────────
const NONE = "Not found";
const has = (n) => typeof n === "number" && Number.isFinite(n);
function money(n, currency, compact) {
  if (!has(n)) return NONE;
  const opts = compact ? { notation: "compact", maximumFractionDigits: 2 } : { minimumFractionDigits: 2, maximumFractionDigits: 2 };
  try { return new Intl.NumberFormat("en-US", { style: "currency", currency: currency || "USD", ...opts }).format(n); }
  catch { return `${new Intl.NumberFormat("en-US", opts).format(n)} ${currency || ""}`; }
}
const percent = (n) => (has(n) ? `${n.toFixed(1)}%` : NONE);
function change(n) {
  if (!has(n)) return NONE;
  return el("span", { class: n < 0 ? "down" : "up" }, `${n < 0 ? "▼ " : "▲ +"}${n.toFixed(2)}%`);
}
const link = (url, text) => (/^https?:\/\//i.test(url || "") ? el("a", { href: url, target: "_blank", rel: "noopener noreferrer" }, text) : text);

const FIGURES = [
  ["Company value", (s) => money(s.market_cap, s.currency, true)],
  ["Price to earnings", (s) => (has(s.pe_ratio) ? s.pe_ratio.toFixed(1) : NONE)],
  ["Dividend yield", (s) => (s.dividend_yield_pct === 0 ? "No dividend" : percent(s.dividend_yield_pct))],
  ["Sales growth, 1 year", (s) => percent(s.revenue_growth_pct)],
  ["Profit margin", (s) => percent(s.profit_margin_pct)],
];

// ── results ─────────────────────────────────────────────────────────────────
function showComparison({ stocks, comparison }) {
  const row = (name, value) => el("tr", {}, el("th", { scope: "row" }, name), stocks.map((s) => el("td", {}, value(s))));
  const list = (items) => el("ul", {}, items.map((x) => el("li", {}, x)));
  const names = Object.fromEntries(stocks.map((s) => [s.ticker, s.name]));
  return [
    el("p", { class: "lead" }, comparison.summary),
    el("ul", { class: "picks" }, comparison.picks.map((p) => el("li", {}, el("span", { class: "muted" }, `Best fit for ${p.goal.toLowerCase()}`), el("b", {}, names[p.ticker] || "Too close to call"), p.reason))),
    el("div", { class: "wrap" }, el("table", {},
      el("thead", {}, el("tr", {}, el("td"), stocks.map((s) => el("th", { scope: "col" }, s.name, el("small", {}, s.ticker))))),
      el("tbody", {},
        row("Price", (s) => money(s.price, s.currency)), row("Latest day", (s) => change(s.change_pct)),
        row("52-week range", (s) => (has(s.week52_low) && has(s.week52_high) ? `${money(s.week52_low, s.currency)} to ${money(s.week52_high, s.currency)}` : NONE)),
        FIGURES.map(([name, value]) => row(name, value)),
        row("Strengths", (s) => list(s.strengths)), row("Risks", (s) => list(s.risks))))),
    ...stocks.filter((s) => s.note).map((s) => el("p", { class: "message" }, `${s.name}: ${s.note}`)),
    sources(stocks.flatMap((s) => s.sources)),
  ];
}

function showDetails({ stocks: [s] }) {
  const out = [el("div", {}, el("h2", {}, s.name), el("p", { class: "muted" }, [s.ticker, s.exchange].filter(Boolean).join(" · ")))];
  out.push(el("div", {}, el("p", { class: "price" }, has(s.price) ? money(s.price, s.currency) : "Price not found"),
    has(s.price) && el("p", {}, has(s.change_pct) && change(s.change_pct), s.as_of && el("span", { class: "muted" }, ` on ${s.as_of}`))));
  if (s.note) out.push(el("p", { class: "message" }, s.note));
  out.push(el("p", { class: "lead" }, s.about));
  if (has(s.price) && has(s.week52_low) && has(s.week52_high) && s.week52_high > s.week52_low) {
    const at = Math.min(100, Math.max(0, ((s.price - s.week52_low) / (s.week52_high - s.week52_low)) * 100));
    const dot = el("span", { class: "dot" });
    dot.style.left = `${at}%`;
    out.push(el("div", {}, el("h3", {}, "Price over the last 52 weeks"),
      el("div", { class: "track", role: "img", "aria-label": `Today's price is ${Math.round(at)}% of the way from the low to the high` }, dot),
      el("div", { class: "ends muted" }, el("span", {}, `Low ${money(s.week52_low, s.currency)}`), el("span", {}, `High ${money(s.week52_high, s.currency)}`))));
  }
  out.push(el("dl", { class: "figures" }, FIGURES.map(([name, value]) => el("div", {}, el("dt", {}, name), el("dd", {}, value(s))))));
  const points = (name, items) => el("div", {}, el("h3", {}, name), el("ul", { class: "points" }, items.map((x) => el("li", {}, x))));
  out.push(el("div", { class: "two" }, points("Strengths", s.strengths), points("Risks", s.risks)));
  if (s.news.length) out.push(points("Recent news", s.news.map((n) => el("span", {}, link(n.url, n.headline), n.date && el("span", { class: "muted" }, ` ${n.date}`)))));
  out.push(sources(s.sources));
  return out;
}

function sources(list) {
  const unique = [...new Map(list.map((s) => [s.site, s])).values()];
  return unique.length ? el("p", { class: "muted" }, "Sources: ", unique.flatMap((s, i) => [i ? ", " : "", link(s.url, s.site)])) : null;
}

// ── searching ───────────────────────────────────────────────────────────────
function connect(panel, show, wait) {
  const form = panel.querySelector("form"), result = panel.querySelector(".result"), button = form.querySelector(".go");
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const names = new FormData(form).getAll("s").map((x) => x.trim()).filter(Boolean);
    if (names.length < form.querySelectorAll("[required]").length) return;
    button.disabled = true;
    result.replaceChildren(el("p", { class: "loading" }, wait));
    try {
      const res = await fetch(`/api/stocks?${new URLSearchParams(names.map((n) => ["s", n]))}`);
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(typeof data.detail === "string" ? data.detail : "The search did not finish. Try again.");
      result.replaceChildren(...show(data).filter(Boolean));
    } catch (e) {
      result.replaceChildren(el("p", { class: "message" }, e instanceof TypeError ? "Could not reach the site. Check your internet and try again." : e.message));
    }
    button.disabled = false;
  });
}
connect(document.getElementById("compare"), showComparison, "Looking up the latest figures. This can take up to a minute.");
connect(document.getElementById("details"), showDetails, "Looking up the latest figures. This can take up to a minute.");

// ── tabs ────────────────────────────────────────────────────────────────────
const tabs = [...document.querySelectorAll("[role=tab]")];
function select(tab) {
  for (const t of tabs) {
    const on = t === tab;
    t.setAttribute("aria-selected", on);
    t.tabIndex = on ? 0 : -1;
    document.getElementById(t.getAttribute("aria-controls")).hidden = !on;
  }
  history.replaceState(null, "", `#${tab.getAttribute("aria-controls")}`);
}
tabs.forEach((t, i) => {
  t.addEventListener("click", () => select(t));
  t.addEventListener("keydown", (e) => {
    if (e.key !== "ArrowRight" && e.key !== "ArrowLeft") return;
    const next = tabs[(i + 1) % tabs.length];
    select(next); next.focus();
  });
});
if (location.hash === "#details") select(tabs[1]);

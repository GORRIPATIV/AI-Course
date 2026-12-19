"""Optional real market data from Financial Modeling Prep (bring-your-own free key).

Web search is good at single facts but unreliable for long number series, so the
price chart, the risk metrics computed from real prices and the quarterly statements
come from a market-data API instead. The LLM pipeline does not depend on this module;
if there is no key, or the call fails, the UI just shows a hint.
"""
from __future__ import annotations

import math
import re

import httpx

FMP = "https://financialmodelingprep.com/stable"
SYMBOL_RE = re.compile(r"^[A-Z0-9.^\-=]{1,20}$")
BENCHMARKS = {"USD": "SPY", "INR": "^NSEI"}


class MarketDataError(Exception):
    pass


def _get(client: httpx.Client, path: str, params: dict) -> list:
    r = client.get(f"{FMP}/{path}", params=params)
    if r.status_code in (401, 403):
        raise MarketDataError("The market data key was rejected, or this symbol is not on your FMP plan.")
    if r.status_code == 429:
        raise MarketDataError("Market data rate limit reached.")
    r.raise_for_status()
    data = r.json()
    if isinstance(data, dict):
        if "Error Message" in data:
            raise MarketDataError("The market data key was rejected, or this symbol is not on your FMP plan.")
        data = data.get("historical", [])
    return data if isinstance(data, list) else []


def history(client: httpx.Client, symbol: str, key: str) -> list[dict]:
    rows = _get(client, "historical-price-eod/full", {"symbol": symbol, "apikey": key})
    out = [{"date": str(x["date"])[:10], "close": float(x["close"]), "volume": float(x.get("volume") or 0)}
           for x in rows if x.get("date") and x.get("close") is not None]
    out.sort(key=lambda x: x["date"])
    return out[-260:]  # about one year of trading days


def statements(client: httpx.Client, symbol: str, key: str) -> list[dict]:
    rows = _get(client, "income-statement", {"symbol": symbol, "period": "quarter", "limit": 8, "apikey": key})
    out = [{"date": str(x.get("date"))[:10], "period": f"{x.get('period', '')} {x.get('fiscalYear') or x.get('calendarYear') or ''}".strip(),
            "revenue": x.get("revenue"), "net_income": x.get("netIncome")} for x in rows]
    return sorted(out, key=lambda x: x["date"])


def risk_metrics(prices: list[dict], bench: list[dict] | None = None) -> dict:
    closes = [p["close"] for p in prices]
    if len(closes) < 30:
        return {}
    rets = [closes[i] / closes[i - 1] - 1 for i in range(1, len(closes))]
    mean = sum(rets) / len(rets)
    sd = math.sqrt(sum((r - mean) ** 2 for r in rets) / (len(rets) - 1))
    peak, mdd = closes[0], 0.0
    for c in closes:
        peak = max(peak, c)
        mdd = max(mdd, (peak - c) / peak)
    out = {
        "volatility_1y_pct": round(sd * math.sqrt(252) * 100, 2),
        "max_drawdown_1y_pct": round(mdd * 100, 2),
        "return_1y_pct": round((closes[-1] / closes[0] - 1) * 100, 2),
        "beta": None,
        "days": len(closes),
    }
    if bench:
        # Align on dates both series traded (different exchange holidays are skipped).
        b = {p["date"]: p["close"] for p in bench}
        pairs = [(p["close"], b[p["date"]]) for p in prices if p["date"] in b]
        if len(pairs) > 30:
            s = [pairs[i][0] / pairs[i - 1][0] - 1 for i in range(1, len(pairs))]
            m = [pairs[i][1] / pairs[i - 1][1] - 1 for i in range(1, len(pairs))]
            ms, mm = sum(s) / len(s), sum(m) / len(m)
            cov = sum((x - ms) * (y - mm) for x, y in zip(s, m)) / (len(s) - 1)
            var = sum((y - mm) ** 2 for y in m) / (len(m) - 1)
            out["beta"] = round(cov / var, 3) if var else None
    return out


def fetch_all(symbol: str, currency: str | None, key: str, client: httpx.Client | None = None) -> dict:
    symbol = symbol.upper().strip()
    if not SYMBOL_RE.match(symbol):
        raise MarketDataError("Invalid symbol.")
    own = client is None
    client = client or httpx.Client(timeout=20)
    try:
        prices = history(client, symbol, key)
        if not prices:
            raise MarketDataError(f"No price history found for {symbol} on FMP.")
        bench_sym = BENCHMARKS.get((currency or "").upper())
        bench = None
        if bench_sym and bench_sym != symbol:
            try:
                bench = history(client, bench_sym, key)
            except (MarketDataError, httpx.HTTPError):
                bench = None  # beta is optional
        try:
            stm = statements(client, symbol, key)
        except (MarketDataError, httpx.HTTPError):
            stm = []  # statements are optional (often not on free plans for non-US stocks)
        return {"symbol": symbol, "benchmark": bench_sym if bench else None, "prices": prices,
                "metrics": risk_metrics(prices, bench), "statements": stm}
    except httpx.HTTPError as e:
        raise MarketDataError(f"Market data request failed ({type(e).__name__}).") from e
    finally:
        if own:
            client.close()

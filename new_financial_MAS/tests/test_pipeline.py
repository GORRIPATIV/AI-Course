"""Offline tests: a fake LLM stands in for OpenAI, so no key or network is needed."""
import json
from datetime import date

import pytest
from fastapi.testclient import TestClient

import api.index as api_mod
from mas.graph import GRAPH
from mas.llm import LLMResult, Usage
from mas.schemas import FollowUp, Fundamentals, MarketData, News, Peers, Plan, Report, Risk

TODAY = date.today().isoformat()


def plan(**kw):
    base = dict(is_valid_security=True, rejection_reason=None, company_name="Apple Inc.", ticker="AAPL",
                exchange="NASDAQ", country="US", currency="USD", benchmark_index="S&P 500",
                investment_horizon=None, user_focus="Is it a buy?",
                agents=["market", "fundamentals", "news", "risk", "peers"],
                agent_briefs=[{"agent": "market", "brief": "quote"}])
    base.update(kw)
    return Plan(**base)


def market(**kw):
    base = dict(as_of=TODAY, price=200.0, currency="USD", change_pct=1.0, day_low=198, day_high=201,
                week52_low=150, week52_high=240, market_cap=3.0e12, shares_outstanding=1.5e10,
                volume=5e7, avg_volume=6e7, summary="Up today.",
                sources=[{"title": "Exchange", "url": "https://example.com/q"}, {"title": "bad", "url": "javascript:alert(1)"}])
    base.update(kw)
    return MarketData(**base)


FUND = Fundamentals(as_of="TTM", pe_ttm=30.0, forward_pe=28, eps_ttm=6.67, price_to_book=40, ev_to_ebitda=22,
                    revenue_ttm=4e11, revenue_growth_yoy_pct=5, earnings_growth_yoy_pct=8, gross_margin_pct=45,
                    operating_margin_pct=30, net_margin_pct=25, roe_pct=150, debt_to_equity=1.5,
                    free_cash_flow=1e11, dividend_yield_pct=0.5, latest_earnings="Beat.", insights=["Strong margins"],
                    sources=[{"title": "IR", "url": "https://example.com/ir"}])
NEWS = News(overall_sentiment="mixed",
            items=[{"date": TODAY, "headline": "H", "url": "https://example.com/h", "sentiment": "positive", "why_it_matters": "w"}],
            upcoming_catalysts=[{"date": "2027-01-30", "event": "Q1 earnings", "kind": "earnings"}], sources=[{"title": "N", "url": "https://example.com/n"}])
RISK = Risk(beta=1.2, volatility_1y_pct=25, max_drawdown_1y_pct=20, analyst_consensus="Buy", analyst_target_price=230,
            target_low=180, target_high=280, analyst_buy=20, analyst_hold=8, analyst_sell=2,
            risk_level="MEDIUM", key_risks=["China"], insights=["ok"], sources=[{"title": "R", "url": "https://example.com/r"}])
REPORT = Report(recommendation="BUY", confidence="HIGH", headline="Buy", summary="s", bull_case=["a"], bear_case=["b"],
                valuation_view="v", risk_view="r", what_to_watch=["w"],
                verdict_triggers=["SELL if margin < 20%"], report_markdown="## Verdict\nBuy")


PEERS = Peers(rows=[{"name": "Apple", "ticker": "AAPL", "is_subject": True, "market_cap": 3e12, "pe_ttm": 30,
                     "net_margin_pct": 25, "revenue_growth_yoy_pct": 5}], commentary="c",
              sources=[{"title": "P", "url": "https://example.com/p"}])


class FakeLLM:
    def __init__(self, plan_obj=None, market_obj=None, fail=()):
        self.plan_obj, self.market_obj, self.fail = plan_obj or plan(), market_obj or market(), set(fail)
        self.calls = []

    def run(self, *, instructions, prompt, schema, web, max_tool_calls=6):
        self.calls.append(schema.__name__)
        if schema.__name__ in self.fail:
            raise RuntimeError("boom")
        obj = {Plan: self.plan_obj, MarketData: self.market_obj, Fundamentals: FUND, News: NEWS, Risk: RISK, Peers: PEERS, Report: REPORT,
               FollowUp: FollowUp(answer="Because margins are strong.")}[schema]
        return LLMResult(obj, [{"title": "cite", "url": "https://example.com/cite"}], Usage(10, 5, 1 if web else 0),
                         ["q1"] if web else [])


def run(llm):
    return GRAPH.invoke({"query": "Should I buy Apple?"}, config={"configurable": {"llm": llm}, "recursion_limit": 12})


def test_full_pipeline_good_data():
    out = run(FakeLLM())
    assert set(out["results"]) == {"market", "fundamentals", "news", "risk", "peers"}
    assert set(out["traces"]) == {"planner", "market", "fundamentals", "news", "risk", "peers", "verifier", "writer"}
    assert out["traces"]["market"]["queries"] == ["q1"]
    assert out["verification"]["quality"] == "good"
    assert out["report"]["recommendation"] == "BUY" and out["report"]["confidence"] == "HIGH"
    urls = [s["url"] for s in out["sources"]["market"]]
    assert "javascript:alert(1)" not in urls and "https://example.com/cite" in urls


def test_planner_picks_subset_of_agents():
    llm = FakeLLM(plan_obj=plan(agents=["news"]))
    out = run(llm)
    assert set(out["results"]) == {"market", "news"}  # market is always added
    assert "Fundamentals" not in llm.calls and "Risk" not in llm.calls and "Peers" not in llm.calls


def test_invalid_request_stops_early():
    llm = FakeLLM(plan_obj=plan(is_valid_security=False, rejection_reason="Not a stock"))
    out = run(llm)
    assert "report" not in out and llm.calls == ["Plan"]


def test_missing_price_forces_insufficient_data():
    out = run(FakeLLM(market_obj=market(price=None)))
    assert out["report"]["recommendation"] == "INSUFFICIENT_DATA"
    assert out["report"]["confidence"] == "LOW"


def test_agent_failure_is_recorded_and_caps_confidence():
    out = run(FakeLLM(fail={"Fundamentals"}))
    assert any(e.startswith("fundamentals:") for e in out["errors"])
    assert out["verification"]["quality"] != "good"
    assert out["report"]["confidence"] in ("MEDIUM", "LOW")


def test_verifier_flags_inconsistent_numbers():
    out = run(FakeLLM(market_obj=market(price=400.0, as_of="2020-01-01")))
    msgs = " ".join(c["msg"] for c in out["verification"]["checks"])
    assert "days old" in msgs and "52-week" in msgs and "P/E" in msgs


# ── API ──────────────────────────────────────────────────────────────────────
@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(api_mod, "LLM", lambda **kw: FakeLLM())
    api_mod._hits.clear()
    return TestClient(api_mod.app)


KEY = {"X-OpenAI-Key": "sk-test" + "a" * 30}


def test_api_requires_key(client, monkeypatch):
    monkeypatch.delenv("ALLOW_SERVER_KEY", raising=False)
    assert client.post("/api/analyze", json={"query": "AAPL"}).status_code == 401
    assert client.post("/api/analyze", json={"query": "AAPL"}, headers={"X-OpenAI-Key": "nope"}).status_code == 400


def test_api_rejects_bad_input(client):
    assert client.post("/api/analyze", json={"query": "x" * 500}, headers=KEY).status_code == 422
    assert client.post("/api/analyze", json={"query": "AAPL", "model": "evil"}, headers=KEY).status_code == 422


def test_api_streams_events(client):
    r = client.post("/api/analyze", json={"query": "Should I buy Apple?"}, headers=KEY)
    events = [json.loads(l) for l in r.text.splitlines()]
    types = {e["type"] for e in events}
    assert {"step", "plan", "agent", "trace", "verification", "report", "done"} <= types
    assert KEY["X-OpenAI-Key"] not in r.text


def test_api_rate_limit(client):
    for _ in range(api_mod.RATE_LIMIT):
        client.post("/api/analyze", json={"query": "AAPL"}, headers=KEY)
    assert client.post("/api/analyze", json={"query": "AAPL"}, headers=KEY).status_code == 429


def test_api_followup(client):
    r = client.post("/api/followup", json={"question": "Why buy?", "context": {"report": {}}}, headers=KEY)
    assert r.status_code == 200 and "margins" in r.json()["answer"]
    assert client.post("/api/followup", json={"question": "Why?", "context": {}}).status_code in (401, 400)


# ── market data ──────────────────────────────────────────────────────────────
import httpx  # noqa: E402

from mas import marketdata as md  # noqa: E402


def fake_fmp(request: httpx.Request) -> httpx.Response:
    sym = request.url.params.get("symbol")
    if request.url.params.get("apikey") == "bad":
        return httpx.Response(401, json={"Error Message": "Invalid API KEY"})
    if "income-statement" in request.url.path:
        return httpx.Response(200, json=[{"date": f"2026-0{i}-30", "period": f"Q{i}", "fiscalYear": "2026",
                                          "revenue": 1e9 * i, "netIncome": 1e8 * i} for i in range(1, 5)])
    k = 2.0 if sym == "AAPL" else 1.0
    rows = [{"date": f"2026-{1 + i // 28:02d}-{1 + i % 28:02d}", "close": 100 + k * ((-1) ** i) * (i % 5), "volume": 1000}
            for i in range(200)]
    return httpx.Response(200, json=list(reversed(rows)))


def test_marketdata_fetch_and_metrics():
    c = httpx.Client(transport=httpx.MockTransport(fake_fmp))
    out = md.fetch_all("aapl", "USD", "goodkey123456", client=c)
    assert out["symbol"] == "AAPL" and out["benchmark"] == "SPY"
    assert out["prices"][0]["date"] < out["prices"][-1]["date"]
    m = out["metrics"]
    assert m["volatility_1y_pct"] > 0 and m["max_drawdown_1y_pct"] >= 0 and m["beta"] is not None
    assert len(out["statements"]) == 4


def test_marketdata_bad_key_and_symbol():
    c = httpx.Client(transport=httpx.MockTransport(fake_fmp))
    with pytest.raises(md.MarketDataError):
        md.fetch_all("AAPL", "USD", "bad", client=c)
    with pytest.raises(md.MarketDataError):
        md.fetch_all("../etc", "USD", "goodkey123456", client=c)


def test_api_marketdata_requires_key(client):
    assert client.post("/api/marketdata", json={"symbol": "AAPL"}).status_code == 401

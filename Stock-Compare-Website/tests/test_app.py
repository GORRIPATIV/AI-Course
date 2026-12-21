"""Offline tests: the AI call is replaced, so no key or network is needed."""
from datetime import date

import httpx
import openai
import pytest
from fastapi.testclient import TestClient

import api.index as api
import stocks
from stocks import Comparison, Stock

PAGES = {"example.com/a": "https://example.com/a"}
calls = []


def make(name="NVDA", **kw):
    return Stock(**{"found": True, "name": name, "ticker": name.upper(), "exchange": "X", "currency": "USD", "about": "a", "price": 100.0,
                    "change_pct": 1, "as_of": date.today().isoformat(), "week52_low": 50, "week52_high": 150, "market_cap": 1e12,
                    "pe_ratio": 30, "dividend_yield_pct": 0, "revenue_growth_pct": 5, "profit_margin_pct": 20, "strengths": ["s"], "risks": ["r"],
                    "news": [{"headline": "h", "date": None, "url": "https://fake.com/x"}],
                    "source_urls": ["https://www.example.com/a/", "https://fake.com/x"], **kw})


def fake_ask(instructions, prompt, schema, search=False):
    calls.append(prompt)
    if schema is Comparison:
        return Comparison(summary="s", picks=[{"goal": "Growth", "ticker": "NVDA", "reason": "r"}, {"goal": "Income", "ticker": "MADEUP", "reason": "r"}]), {}
    return make(prompt, found=prompt != "zzzz"), PAGES


@pytest.fixture
def client(monkeypatch):
    calls.clear(); stocks._cache.clear(); api._visitor.clear(); api._server.clear()
    monkeypatch.setenv("OPENAI_API_KEY", "sk-secret-value")
    monkeypatch.setattr(stocks, "ask", fake_ask)
    return TestClient(api.app)


def get(client, *names, **kw):
    return client.get("/api/stocks", params=[("s", n) for n in names], **kw)


def test_one_stock_makes_one_call(client):
    r = get(client, "nvda")
    assert r.status_code == 200 and len(calls) == 1 and r.json()["comparison"] is None
    assert "s-maxage=900" in r.headers["cache-control"] and "sk-secret" not in r.text


def test_compare_keeps_order_and_drops_invented_tickers(client):
    d = get(client, "nvda", "amd", "intc").json()
    assert [s["ticker"] for s in d["stocks"]] == ["NVDA", "AMD", "INTC"] and len(calls) == 4
    assert [p["ticker"] for p in d["comparison"]["picks"]] == ["NVDA", None]


def test_saved_results_are_reused(client):
    get(client, "nvda"); get(client, "NVDA")
    assert len(calls) == 1


@pytest.mark.parametrize("names,code", [
    ((), 422), (("a", "b", "c", "d"), 422), (("",), 400), (("x" * 41,), 400), (("<script>",), 400), (("nvda", "NVDA"), 400), (("zzzz",), 404)])
def test_bad_names(client, names, code):
    r = get(client, *names)
    assert r.status_code == code and "s-maxage" not in r.headers.get("cache-control", "")


def test_limits(client, monkeypatch):
    monkeypatch.setattr(api, "PER_VISITOR_HOUR", 3)
    assert get(client, "a", "b", "c").status_code == 200
    assert get(client, "d").status_code == 429
    monkeypatch.setattr(api, "PER_SERVER_DAY", 3)
    assert get(client, "d", headers={"x-forwarded-for": "9.9.9.9"}).status_code == 429


def test_other_sites_and_missing_key(client, monkeypatch):
    assert get(client, "a", headers={"sec-fetch-site": "cross-site"}).status_code == 403
    monkeypatch.delenv("OPENAI_API_KEY")
    assert get(client, "a").status_code == 503


def test_bad_key_message_is_safe(client, monkeypatch):
    def fail(*a, **k):
        raise openai.AuthenticationError("bad key sk-secret-value", response=httpx.Response(401, request=httpx.Request("GET", "https://x")), body=None)
    monkeypatch.setattr(stocks, "ask", fail)
    r = get(client, "a")
    assert r.status_code == 502 and "sk-secret" not in r.text


def test_links_must_come_from_the_search():
    s = stocks.tidy(make().model_dump(), PAGES)
    assert s["sources"] == [{"site": "example.com", "url": "https://example.com/a"}] and s["news"][0]["url"] is None


@pytest.mark.parametrize("kw,word", [({}, None), ({"price": None}, "No current"), ({"as_of": "2020-01-01"}, "days old"), ({"as_of": None}, "unknown"), ({"price": 900}, "outside")])
def test_notes(kw, word):
    note = stocks.tidy(make(**kw).model_dump(), PAGES)["note"]
    assert (note is None) if word is None else word in note

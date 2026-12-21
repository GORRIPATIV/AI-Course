"""Offline tests: a fake LLM replaces OpenAI, so no key or network is needed."""
import json
import threading
from datetime import date
from types import SimpleNamespace as NS

import pytest
from fastapi.testclient import TestClient

import api.index as api
from engine.checks import cap_verdict, check_quote, ungrounded_numbers
from engine.graph import GRAPH, _sources
from engine.llm import LLMResult, _search_details
from engine.schemas import Finding, Plan, Quote, Report, Review

KEY = "sk-" + "a" * 40
PAGE = {"url": "https://example.com/a", "title": "Example"}


def company(ticker="NVDA"):
    return {"name": ticker, "ticker": ticker, "exchange": "NASDAQ", "currency": "USD"}


def make_plan(n_tasks=2, tickers=("NVDA",), in_scope=True):
    return Plan(in_scope=in_scope, out_of_scope_reason=None if in_scope else "Not a stock", approach="x",
                companies=[company(t) for t in tickers],
                tasks=[{"role": f"Role {i}", "objective": f"Objective {i}"} for i in range(n_tasks)])


def make_quote(**kw):
    return Quote(**{"price": 100.0, "currency": "USD", "change_pct": 1.0, "as_of": date.today().isoformat(),
                    "week52_low": 50, "week52_high": 150, "market_cap": 3.12e12, "pe_ttm": 40.5,
                    "source_urls": [PAGE["url"]], **kw})


def make_report(text="Trades at 100 [1].", tickers=("NVDA",)):
    return Report(headline="Yes", bull_case=["a"], bear_case=["b"], report_markdown=text,
                  verdicts=[{"ticker": t, "recommendation": "BUY", "confidence": "HIGH", "rationale": "r"} for t in tickers])


FINDING = Finding(answer="a", key_points=["k"], metrics=[], not_found=[], source_urls=[PAGE["url"]])
ENOUGH = Review(enough=True, assessment="Good", new_tasks=[])
GAPS = Review(enough=False, assessment="Missing", new_tasks=[{"role": "Extra", "objective": "More"}] * 5)


class FakeLLM:
    def __init__(self, plan=None, quote=None, review=ENOUGH, report=None, fail=()):
        self.answers = {Plan: plan or make_plan(), Quote: quote or make_quote(), Review: review,
                        Report: report or make_report(), Finding: FINDING}
        self.fail, self.calls, self.lock = fail, [], threading.Lock()

    def run(self, *, instructions, prompt, schema, searches=0):
        with self.lock:
            self.calls.append(schema)
        if schema in self.fail:
            raise RuntimeError("secret detail")
        usage = {"input_tokens": 1, "output_tokens": 1, "searches": 0}
        return LLMResult(self.answers[schema], [PAGE] if searches else [], [], usage)


def run(llm, **conf):
    config = {"configurable": {"llm": llm, **conf}, "recursion_limit": 12}
    return GRAPH.invoke({"question": "Is NVIDIA a buy?"}, config=config)


# ── graph ────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("n", [1, 3, 5])
def test_supervisor_decides_team_size(n):
    llm = FakeLLM(plan=make_plan(n))
    run(llm)
    assert llm.calls.count(Finding) == n and llm.calls.count(Quote) == 1


def test_one_quote_and_verdict_per_company():
    llm = FakeLLM(plan=make_plan(2, ("NVDA", "AMD")), report=make_report(tickers=("NVDA", "AMD", "MADEUP")))
    assert [v["ticker"] for v in run(llm)["report"]["verdicts"]] == ["NVDA", "AMD"]
    assert llm.calls.count(Quote) == 2


def test_reviewer_adds_researchers_but_only_once():
    llm = FakeLLM(review=GAPS)
    state = run(llm)
    assert llm.calls.count(Finding) == 2 + 3  # five extra tasks asked for, capped at three
    assert state["round"] == 2 and llm.calls.count(Review) == 1 and llm.calls.count(Report) == 1


def test_no_second_round_when_out_of_time():
    llm = FakeLLM(review=GAPS)
    run(llm, loop_until=0)
    assert llm.calls.count(Finding) == 2


def test_out_of_scope_stops_early():
    llm = FakeLLM(plan=make_plan(in_scope=False))
    assert "report" not in run(llm) and llm.calls == [Plan]


def test_failed_researchers_do_not_stop_the_run():
    v = run(FakeLLM(fail=(Finding,)))["report"]["verdicts"][0]
    assert (v["recommendation"], v["confidence"]) == ("BUY", "MEDIUM")


def test_failed_quote_forces_insufficient_data():
    v = run(FakeLLM(fail=(Quote,)))["report"]["verdicts"][0]
    assert (v["recommendation"], v["confidence"]) == ("INSUFFICIENT_DATA", "LOW")


def test_reviewer_fails_open():
    assert run(FakeLLM(fail=(Review,)))["report"]


def test_invented_number_is_flagged_and_lowers_confidence():
    state = run(FakeLLM(report=make_report("Revenue rose 87.3% [1].")))
    assert any("87.3" in c["text"] for c in state["checks"])
    assert state["report"]["verdicts"][0]["confidence"] == "MEDIUM"


# ── checks ───────────────────────────────────────────────────────────────────
def test_number_grounding():
    evidence = '{"market_cap": 3120000000000, "pe": 40.52, "rev": "$1,250 million"}'
    assert ungrounded_numbers("Worth 3.12T at 40.5x, 1,250 in sales, 2026, [14], 3 risks", evidence) == []
    assert ungrounded_numbers("Worth 4.5T", evidence) == ["4.5"]


@pytest.mark.parametrize("quote,level", [
    ({}, "ok"), ({"price": None}, "fail"), ({"as_of": "2020-01-01"}, "warn"), ({"as_of": None}, "warn"),
    ({"price": 500}, "warn"), ({"currency": "INR"}, "warn"), ({"week52_low": None}, "warn")])
def test_quote_checks(quote, level):
    levels = {c["level"] for c in check_quote(company(), make_quote(**quote).model_dump())}
    assert level in levels and (level != "ok" or levels == {"ok"})


def test_one_companys_failure_does_not_erase_the_others_verdict():
    v = {"ticker": "AMD", "recommendation": "BUY", "confidence": "HIGH", "rationale": ""}
    assert cap_verdict(v, [{"level": "fail", "ticker": "NVDA", "text": ""}]) == v


def test_invented_links_are_dropped():
    res = LLMResult(None, [PAGE, {"url": "https://real.com/x", "title": "Real"}])
    cited = ["https://fake.com/1", "https://www.real.com/x/?utm=1", "javascript:alert(1)"]
    assert _sources(cited, res) == [res.consulted[1]]


def test_finance_feed_is_a_source_without_a_link():
    call = NS(type="web_search_call", action=NS(query="finance: NVDA", sources=[
        NS(type="api", name="oai-finance"), NS(type="api", name="oai-calculator"), NS(type="url", url="https://www.sec.gov/x")]))
    text = NS(type="message", content=[NS(annotations=[NS(type="url_citation", url="https://sec.gov/x", title="# 10-K")])])
    pages, queries = _search_details([call, text])
    assert [p["title"] for p in pages] == ["OpenAI finance data feed", "10-K"] and queries == ["finance: NVDA"]
    assert _sources(["https://fake.com"], LLMResult(None, pages)) == pages


# ── API ──────────────────────────────────────────────────────────────────────
ASK = {"question": "Is NVIDIA a buy?"}
AUTH = {"X-OpenAI-Key": KEY}


@pytest.fixture
def client(monkeypatch):
    api._hits.clear()
    monkeypatch.delenv("ALLOW_SERVER_KEY", raising=False)
    monkeypatch.setattr(api, "LLM", lambda key, model: FakeLLM())
    return TestClient(api.app)


def test_stream(client):
    r = client.post("/api/research", json=ASK, headers=AUTH)
    events = [json.loads(x) for x in r.text.splitlines()]
    types = [e["type"] for e in events]
    assert types[:2] == ["stage", "plan"] and types[-2:] == ["report", "done"]
    assert events[-1]["usage"]["input_tokens"] == 6  # plan, quote, 2 findings, review, report
    assert KEY not in r.text


def test_errors_are_safe(client, monkeypatch):
    monkeypatch.setattr(api, "LLM", lambda key, model: FakeLLM(fail=(Plan,)))
    r = client.post("/api/research", json=ASK, headers=AUTH)
    assert '"error"' in r.text and "secret detail" not in r.text


def test_key_rules(client, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", KEY)  # present but not enabled: must not be spent
    assert client.post("/api/research", json=ASK).status_code == 401
    assert client.post("/api/research", json=ASK, headers={"X-OpenAI-Key": "nope"}).status_code == 400
    monkeypatch.setenv("ALLOW_SERVER_KEY", "true")
    assert client.post("/api/research", json=ASK).status_code == 200


@pytest.mark.parametrize("body", [{"question": " \n "}, {"question": "x" * 501}, {**ASK, "model": "../evil"}])
def test_bad_input(client, body):
    assert client.post("/api/research", json=body, headers=AUTH).status_code == 422


def test_rate_limit(client):
    codes = [client.post("/api/research", json=ASK, headers=AUTH).status_code for _ in range(api.RATE_LIMIT + 1)]
    assert codes[-1] == 429 and set(codes[:-1]) == {200}

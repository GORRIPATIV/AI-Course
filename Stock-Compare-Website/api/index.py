"""GET /api/stocks?s=NVIDIA          details of one stock
GET /api/stocks?s=NVIDIA&s=AMD    compare two or three

The OpenAI key is a server secret (OPENAI_API_KEY) and is never sent to the browser.
The site is public, so these limit what strangers can spend: only short stock names are
accepted, results are reused for 15 minutes, and there are hourly and daily caps. The caps
are kept per server instance, so also set a monthly budget in your OpenAI account.
"""
from __future__ import annotations

import logging
import os
import re
import sys
import time
from collections import defaultdict, deque
from pathlib import Path

import openai
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import JSONResponse

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import stocks  # noqa: E402

log = logging.getLogger("stocks")
PER_VISITOR_HOUR = 20  # stock lookups, not counting saved results
PER_SERVER_DAY = 300
NAME = re.compile(r"[\w .,&'’:\-]{1,40}")
_visitor: dict[str, deque] = defaultdict(deque)
_server: deque = deque()

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)


def spend(ip: str, lookups: int) -> None:
    now = time.time()
    for hits, window, limit, text in (
        (_visitor[ip], 3600, PER_VISITOR_HOUR, "You have reached the hourly limit. Try again later."),
        (_server, 86400, PER_SERVER_DAY, "The site has reached its daily limit. Try again tomorrow."),
    ):
        while hits and now - hits[0] > window:
            hits.popleft()
        if len(hits) + lookups > limit:
            raise HTTPException(429, text)
    _visitor[ip].extend([now] * lookups)
    _server.extend([now] * lookups)


@app.get("/api/stocks")
def get_stocks(request: Request, s: list[str] = Query(min_length=1, max_length=3)):
    if request.headers.get("sec-fetch-site") == "cross-site":
        raise HTTPException(403, "Use the website to search.")
    names = [" ".join(n.split()) for n in s]
    if not all(NAME.fullmatch(n) for n in names):
        raise HTTPException(400, "Enter a company name or stock symbol, up to 40 characters.")
    if len({n.lower() for n in names}) < len(names):
        raise HTTPException(400, "Choose different stocks to compare.")
    if not os.getenv("OPENAI_API_KEY"):
        raise HTTPException(503, "The site is not set up yet: its OpenAI key is missing.")
    ip = request.headers.get("x-forwarded-for", "").split(",")[0].strip() or "local"
    new = sum(stocks.cached(n) is None for n in names)
    spend(ip, max(new, 1))
    try:
        result = stocks.run(names)
    except openai.AuthenticationError:
        log.error("OpenAI rejected the key")
        raise HTTPException(502, "The site's OpenAI key is not working. The owner needs to update it.")
    except openai.RateLimitError:
        log.error("OpenAI quota or rate limit")
        raise HTTPException(502, "The site has run out of OpenAI credit or is too busy. Try again later.")
    except Exception as e:
        log.error("lookup failed: %s", type(e).__name__)
        raise HTTPException(502, "The search did not finish. Try again.")
    for name, stock in zip(names, result["stocks"]):
        if not stock["found"]:
            raise HTTPException(404, f"No stock found for “{name}”. Check the spelling or use its symbol.")
    if len({x["ticker"] for x in result["stocks"]}) < len(names):
        raise HTTPException(400, "Those names are the same stock. Choose different ones.")
    # Vercel's network keeps the answer, so repeat searches cost nothing.
    return JSONResponse(result, headers={"Cache-Control": "public, max-age=0, s-maxage=900"})


# On Vercel, public/ is served by the CDN. Locally, serve it from here.
if not os.getenv("VERCEL"):
    from fastapi.staticfiles import StaticFiles

    app.mount("/", StaticFiles(directory=ROOT / "public", html=True))

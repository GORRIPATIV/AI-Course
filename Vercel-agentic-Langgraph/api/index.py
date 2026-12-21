"""FastAPI app: a Vercel Python function in production, uvicorn locally.

POST /api/research  streams one JSON event per line while the agents work
POST /api/models    lists the OpenAI models the visitor's key can use
GET  /api/health

Visitors bring their own OpenAI key in the X-OpenAI-Key header. It is used for that
request only: never logged, stored or sent back.
"""
from __future__ import annotations

import json
import logging
import os
import re
import sys
import time
from collections import defaultdict, deque
from pathlib import Path

import openai
from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field, field_validator

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from engine.graph import GRAPH  # noqa: E402
from engine.llm import LLM, safe_error  # noqa: E402

log = logging.getLogger("research")
DEFAULT_MODEL = "gpt-5.4-mini"
MODEL_PATTERN = r"^(gpt-|o\d|chatgpt-)[A-Za-z0-9.\-]{0,60}$"
NOT_CHAT = re.compile(r"audio|realtime|live|image|tts|transcribe|instruct|search|codex|gpt-3|gpt-4(-|$)")
LOOP_BUDGET_SECONDS = 150  # no second round after this, to finish inside Vercel's 300 s
RATE_LIMIT, RATE_WINDOW = 20, 600  # per IP and per server instance: best effort
_hits: dict[str, deque] = defaultdict(deque)

app = FastAPI(title="Research Desk", docs_url=None, redoc_url=None, openapi_url=None)


class ResearchRequest(BaseModel):
    question: str = Field(max_length=500)
    model: str = Field(default=DEFAULT_MODEL, pattern=MODEL_PATTERN)

    @field_validator("question")
    @classmethod
    def clean(cls, v: str) -> str:
        v = re.sub(r"[\x00-\x1f\x7f]+", " ", v).strip()
        if len(v) < 3:
            raise ValueError("Ask a longer question")
        return v


def server_key() -> str | None:
    return os.getenv("OPENAI_API_KEY") if os.getenv("ALLOW_SERVER_KEY", "").lower() == "true" else None


def resolve_key(header: str | None) -> str:
    key = (header or "").strip()
    if key:
        if not re.fullmatch(r"sk-[A-Za-z0-9_\-]{20,300}", key):
            raise HTTPException(400, "That does not look like an OpenAI API key.")
        return key
    if server_key():
        return server_key()
    raise HTTPException(401, "Add your OpenAI API key in Settings.")


def check_rate(request: Request) -> None:
    forwarded = request.headers.get("x-forwarded-for", "").split(",")[0].strip()
    ip = forwarded or (request.client.host if request.client else "?")
    now, hits = time.time(), _hits[ip]
    while hits and now - hits[0] > RATE_WINDOW:
        hits.popleft()
    if len(hits) >= RATE_LIMIT:
        raise HTTPException(429, "Too many requests. Try again in a few minutes.")
    hits.append(now)


@app.get("/api/health")
def health():
    return {"ok": True, "default_model": DEFAULT_MODEL, "server_key": bool(server_key())}


@app.post("/api/models")
def models(request: Request, x_openai_key: str | None = Header(default=None)):
    key = resolve_key(x_openai_key)
    check_rate(request)
    try:
        ids = {m.id for m in openai.OpenAI(api_key=key, timeout=20, max_retries=1).models.list()}
    except Exception as e:
        raise HTTPException(502, safe_error(e))
    return {"models": sorted(i for i in ids if re.match(MODEL_PATTERN, i) and not NOT_CHAT.search(i))}


@app.post("/api/research")
def research(body: ResearchRequest, request: Request, x_openai_key: str | None = Header(default=None)):
    llm = LLM(resolve_key(x_openai_key), body.model)
    check_rate(request)

    def events():
        start = time.monotonic()
        usage = {"input_tokens": 0, "output_tokens": 0, "searches": 0}
        config = {"configurable": {"llm": llm, "loop_until": start + LOOP_BUDGET_SECONDS}, "recursion_limit": 12}
        try:
            for event in GRAPH.stream({"question": body.question}, config=config, stream_mode="custom"):
                for k, v in event.pop("usage", {}).items():
                    usage[k] += v
                yield json.dumps(event) + "\n"
            yield json.dumps({"type": "done", "usage": usage, "seconds": round(time.monotonic() - start, 1)}) + "\n"
        except Exception as e:
            log.warning("research failed: %s", type(e).__name__)  # no key and no question in the log
            yield json.dumps({"type": "error", "error": safe_error(e)}) + "\n"

    return StreamingResponse(events(), media_type="application/x-ndjson",
                             headers={"Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no"})


# On Vercel, public/ is served by the CDN. Locally, serve it from here.
if not os.getenv("VERCEL"):
    from fastapi.staticfiles import StaticFiles

    app.mount("/", StaticFiles(directory=ROOT / "public", html=True), name="ui")

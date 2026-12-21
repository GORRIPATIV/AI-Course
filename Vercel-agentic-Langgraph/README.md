# Research Desk: a LangGraph team that builds itself

Ask a question about one to three stocks. A supervisor invents the research team that question
needs, the researchers search the live web in parallel, a reviewer sends out more work if
something is missing, and a writer produces a sourced brief.

This is a redesign of [`multi-agentic-langgraph`](../multi-agentic-langgraph). There is no Yahoo
Finance library: all data comes from OpenAI's `web_search` tool.

```
START -> supervisor -> researcher x N (in parallel) -> reviewer -> writer -> END
                            ^                             |
                            +------ gaps, round < 2 ------+
```

| Node | LLM | Web search | Job |
|---|---|---|---|
| `supervisor` | yes | yes | Identifies the stocks and writes 2 to 5 research tasks. Rejects questions that are not about stocks. |
| `researcher` | yes | yes | One node, started once per task with LangGraph's `Send`. Each company also gets a live-quote task. |
| `reviewer` | yes | no | Python checks the quotes, then the LLM decides if the research is enough. Can add up to 3 tasks, once. |
| `writer` | yes | no | Writes from the research only. Python then checks its numbers and limits its confidence. |

## What changed from the original

| `multi-agentic-langgraph` | Here |
|---|---|
| Data from `yfinance` | OpenAI web search, with sources |
| Four fixed agents, always in the same order | Agents invented for each question, run in parallel |
| No second look at the data | Reviewer can start a second round |
| BUY/HOLD/SELL found with a regex in the text | Typed output (Pydantic schemas) |
| One ticker | Up to three companies, on any exchange |
| Streamlit page plus a separate API | One website and one API, deployed together |

## Safeguards written in code, not prompts

- No live price means `INSUFFICIENT_DATA`, whatever the model says. Any warning caps confidence at medium.
- Numbers in the brief that are not in the research are listed as a caution.
- Links are kept only if the search tool really returned that page.
- Limits: 5 researchers, 3 extra, 2 rounds, 4 searches each, and no second round after 150 seconds.
- Text from the model or the web is never inserted as HTML.

## Run it locally

From this folder, in Git Bash on Windows:

```bash
python -m venv .venv
source .venv/Scripts/activate        # macOS or Linux: source .venv/bin/activate
python -m pip install -r requirements-dev.txt
python -m pytest                     # offline, no key needed
python -m uvicorn api.index:app --reload
```

Open http://localhost:8000, add your OpenAI key in Settings, and ask a question.

## Deploy to Vercel

```bash
npx vercel login
npx vercel deploy --prod
```

Or import the GitHub repository in Vercel and set **Root Directory** to `Vercel-agentic-Langgraph`.
No environment variables are needed.

Each visitor uses their own OpenAI key. It stays in their browser, is sent with each request, and is
not stored or logged by the server. To pay for visitors yourself, set `ALLOW_SERVER_KEY=true` and
`OPENAI_API_KEY` in Vercel, but only on a protected site: otherwise anyone with the link can spend
your credit.

## Files

| Path | What it is |
|---|---|
| `engine/graph.py` | The graph: nodes, prompts and routing. Start here. |
| `engine/schemas.py` | What each agent must return |
| `engine/llm.py` | The OpenAI call with web search |
| `engine/checks.py` | Checks in plain Python |
| `api/index.py` | FastAPI endpoints |
| `public/` | The website: plain HTML, CSS and JavaScript |
| `tests/` | Offline tests with a fake LLM |

## Limits

- Prices come from web pages, so they can be delayed or wrong. Check the sources.
- The number check finds figures that are missing from the research, not figures used in the wrong place.
- The rate limit is per server instance, so treat it as a courtesy, not as protection.

For education only. Not investment advice.

# Stock Compare

A simple website with two tabs:

- **Compare stocks:** two or three stocks side by side, with the best fit for growth, income, value and lower risk.
- **Stock details:** price, key figures, strengths, risks and recent news for one stock.

Figures come from OpenAI web search. A small LangGraph graph in `stocks.py` looks up the stocks in
parallel, then compares them:

```
START -> lookup (one per stock) -> compare -> END
```

## Run it locally

In Git Bash, from this folder:

```bash
python -m venv .venv
source .venv/Scripts/activate        # macOS or Linux: source .venv/bin/activate
python -m pip install -r requirements-dev.txt
python -m pytest                     # offline, no key needed
cp .env.example .env                 # then put your OpenAI key in .env
python -m uvicorn api.index:app --reload --env-file .env
```

Open http://localhost:8000.

## Deploy to Vercel

```bash
npx vercel env add OPENAI_API_KEY production    # once; paste the key when asked
npx vercel deploy --prod
```

After changing the key, deploy again so the site picks it up.

## Who pays

The site is public and **every new search is billed to the owner's OpenAI account**. To limit that:

- only short stock names are accepted, not free text
- results are reused for 15 minutes
- each visitor gets 20 lookups an hour, and each server 300 a day (set in `api/index.py`)

Vercel can run several servers at once, so these limits are not exact. Set a monthly budget in your
OpenAI account as well.

For education only. Not investment advice.

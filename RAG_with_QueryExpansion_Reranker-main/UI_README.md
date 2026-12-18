# Web UIs for the Query-Expansion + Reranker RAG Pipeline

This folder has two browser apps on top of the command-line pipeline. Both call the
pipeline's own functions instead of copying them, so the scripts and the apps always
behave the same way.

| App | File | Built with | Address |
|---|---|---|---|
| Ingest / Retrieve / Rerank app | `app.py` | Streamlit | http://localhost:8501 |
| Full-pipeline app (matches the class demo) | `flask_app.py` + `templates/` | Flask | http://127.0.0.1:5000 |

---

## 1. The pipeline, quickly

| Stage | Script | What it does |
|---|---|---|
| 1 | `ingest.py` | Loads the PDFs, splits them into overlapping chunks (600 characters, 250 overlap), embeds each chunk with `text-embedding-3-large`, and saves a FAISS index to `./faiss_index` |
| 2 | `retriever.py` | Loads the index and returns the top K (default 6) closest chunks for a question |
| 3 | `query_expansion.py` | Asks `gpt-4o-mini` to rewrite the question several ways, searches with each version, then merges the results and removes duplicates |
| 3b | `reranker.py` | Re-scores chunks against the original question with the cross-encoder `cross-encoder/ms-marco-MiniLM-L-6-v2` and keeps the top N (default 5) |
| 3c | `answer_chain.py` | Sends the kept chunks to `gpt-4o`, which answers only from them |

---

## 2. Setup (once)

```
cd RAG_with_QueryExpansion_Reranker-main
pip install -r requirements.txt
```

`requirements.txt` now includes `streamlit` and `flask`.

Put your OpenAI key in a `.env` file in this folder:

```
OPENAI_API_KEY=sk-...
```

The apps need an index to search. Build one with `python ingest.py` or from the
**Ingest** tab or page in either app.

---

## 3. Streamlit app (`app.py`)

### Run

```
streamlit run app.py
```

If `streamlit` isn't recognized, use `python -m streamlit run app.py` instead.

The browser opens on its own. If it doesn't, go to **http://localhost:8501**. If that port
is busy, Streamlit uses the next one (8502, 8503…); the terminal prints the exact
"Local URL" to open.

### Stop

Click the terminal where it is running and press **Ctrl+C**. If that doesn't stop it,
press it again, or close that terminal with the trash-can icon in VS Code. Closing the
browser tab does **not** stop the app.

### Tabs

**Sidebar**
- FAISS index path. The default is `./faiss_index`.
- Whether the index loaded, and how many vectors it has.
- A warning if `OPENAI_API_KEY` is missing.

**1 · Ingest PDFs** (uses `ingest.py`)
- PDF source: upload PDFs, or scan a folder (the default is the project folder with the three Arctis reports).
- Sliders for chunk size and overlap (defaults 600 and 250).
- Shows each step as it runs: load → split → embed → save.
- Shows counts for pages, chunks and average chunk length, plus a few sample chunks.
- The new index is used straight away by the other tabs.

**2 · Retrieve** (uses `retriever.py`)
- Plain similarity search: no query expansion, no reranking, no LLM.
- Top-K slider (default 6).
- Each chunk shows its file, page, length and full text, plus a distance score (lower means a closer match).

**3 · Rerank** (uses `reranker.py` and `answer_chain.py`)
- Fetches a wider set of candidate chunks from FAISS (default 15).
- Scores each candidate against your question with the cross-encoder and keeps the top N (default 5).
- **Generate answer** checkbox (ticked by default): sends the kept chunks to `gpt-4o` and shows the answer in a box.
- Counts: candidates fetched, chunks kept, and how many were promoted into the top N from below the cut-off.
- **Before → after table:** new rank, FAISS rank, how far it moved, score bar, kept or dropped, file, page and preview.
- The full text of each kept chunk.
- The first run loads the reranker model, so it takes longer than later runs.

---

## 4. Flask app (`flask_app.py`)

Laid out like the "Retriever Playground / Query Expansion + Reranking" demo app.

### Run

```
python flask_app.py
```

Then open **http://127.0.0.1:5000**. Stop it with **Ctrl+C** in the terminal.

### Pages

| Page | Address | Uses |
|---|---|---|
| Ingest | `/ingest` | `ingest.py` |
| Retriever Playground | `/` | `retriever.py` |
| Query Expansion + Reranking | `/expansion` | `query_expansion.py`, `reranker.py`, `answer_chain.py` |

The top-right corner of every page shows whether the index loaded and how many vectors it has.

**Query Expansion + Reranking page**
- Question box with example questions you can click. **Ctrl+Enter** runs the pipeline.
- Settings: **Expansions** (default 5), **Keep top N** (default 5), and the **Rerank** and **Generate answer** checkboxes.
- A "Done in X s" line, plus five counts: queries searched, chunks retrieved, duplicates removed, unique chunks, and chunks sent to the LLM.
- **Step 1, Query expansion:** your question plus each rewritten version.
- **Step 2, Retrieval & dedupe:** what each version found, with every chunk marked NEW or duplicate.
- **Step 3, Reranking:** each chunk's score, its old and new rank (▲/▼), and whether it was kept or dropped.
- **Step 4, Answer:** the `gpt-4o` answer, plus the chunks that were sent to it.

**Retriever Playground page:** question box, Top K setting, and the retrieved chunks with their distance scores.

**Ingest page:** use the project folder or upload PDFs, set chunk size and overlap, then build the index. Shows counts and sample chunks.

### API (used by the pages)

| Method | Endpoint | Body |
|---|---|---|
| GET | `/api/status` | – |
| POST | `/api/ingest` | form data: `source` (`folder` or `upload`), `files`, `chunk_size`, `chunk_overlap` |
| POST | `/api/retrieve` | JSON: `{"query": "...", "k": 6}` |
| POST | `/api/expansion` | JSON: `{"query": "...", "num_expansions": 5, "top_n": 5, "rerank": true, "answer": true}` |

---

## 5. Example test results

| App | Question | Result |
|---|---|---|
| Flask, Query Expansion | "What is the EBITDA for Q2 FY 2024?" (3 expansions, top 3) | 4 queries searched, 24 chunks found, 15 duplicates, 9 unique. Reranking moved the 8th-ranked chunk to the top. Answer: **"The EBITDA for Q2 FY2024 is 487 Cr."** |
| Streamlit, Rerank | "What was the EBITDA in Q2?" (10 candidates, top 3) | The reranker moved FAISS #5 (the Q3 report, page 1) to #1. Answer: **"The EBITDA in Q2 FY2024 was 487 Cr."** |

---

## 6. Notes and troubleshooting

- **The first rerank is slow.** The first time, the cross-encoder model is downloaded and loaded, which took about 100 seconds in testing. Later runs take a few seconds.
- **"No index found."** Build the index first, with `python ingest.py` or the Ingest tab or page.
- **"OPENAI_API_KEY is not set."** Add the key to `.env` in this folder, then restart the app.
- **Cost.** Ingesting, searching (each question is embedded), query expansion and answering all call the OpenAI API. Reranking runs on your own machine.
- **The sliders don't change the scripts.** They change the settings in `ingest.py` and `retriever.py` only for that one run, then put the original values back. The `.py` files on disk are never edited.
- **Distance compared with rerank score.** FAISS distance: lower means a closer match. Cross-encoder score: higher means more relevant.
- **Duplicate OpenMP crash on macOS.** Both apps set `KMP_DUPLICATE_LIB_OK=TRUE` before FAISS loads, the same as the scripts.

---

## 7. Files

```
RAG_with_QueryExpansion_Reranker-main/
├── app.py               # Streamlit app: Ingest / Retrieve / Rerank (+ answer)
├── flask_app.py         # Flask app: routes and API
├── templates/
│   ├── base.html        # shared layout, styles, navigation, index status
│   ├── ingest.html      # /ingest
│   ├── retriever.html   # /  (Retriever Playground)
│   └── expansion.html   # /expansion (Query Expansion + Reranking)
├── ingest.py            # stage 1
├── retriever.py         # stage 2
├── query_expansion.py   # stage 3
├── reranker.py          # cross-encoder reranking
├── answer_chain.py      # gpt-4o answer
└── requirements.txt     # now includes streamlit and flask
```

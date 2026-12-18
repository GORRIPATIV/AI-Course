##############################################################################
# flask_app.py
#
# PURPOSE:
#   A browser UI for the whole pipeline, built with Flask:
#
#     /            Retriever Playground       -> retriever.py
#     /ingest      Build the FAISS index      -> ingest.py
#     /expansion   Query Expansion + Reranking -> query_expansion.py,
#                                                reranker.py, answer_chain.py
#
#   Like app.py (the Streamlit version), it imports and calls the pipeline's
#   own functions instead of re-implementing them. The only logic repeated
#   here is the expand -> retrieve -> dedupe loop and the rerank scoring,
#   because the CLI versions print to the terminal and don't return the
#   per-step details (which query found which chunk, the rerank scores)
#   that the page needs to display.
#
# RUN:
#   python flask_app.py        then open http://127.0.0.1:5000
##############################################################################

import os
import tempfile
import threading
import time

os.environ.setdefault("KMP_DUPLICATE_LIB_OK", "TRUE")
# Must be set before faiss is imported (see ingest.py for the explanation).

from flask import Flask, jsonify, render_template, request

import answer_chain
import ingest
import query_expansion
import reranker
import retriever

app = Flask(__name__)

_vector_store = None
_lock = threading.Lock()  # ingest rewrites the index; don't search while it does


def get_vector_store():
    """Loads the FAISS index once and keeps it in memory."""
    global _vector_store
    if _vector_store is None:
        _vector_store = retriever.load_vector_store(retriever.FAISS_INDEX_PATH)
    return _vector_store


def index_exists() -> bool:
    return os.path.exists(os.path.join(retriever.FAISS_INDEX_PATH, "index.faiss"))


def doc_to_json(doc, **extra) -> dict:
    return {
        "source": os.path.basename(doc.metadata.get("source", "unknown")),
        "page": doc.metadata.get("page", 0) + 1,  # PyPDFLoader pages are 0-indexed
        "chars": len(doc.page_content),
        "text": doc.page_content,
        **extra,
    }


def clamp(value, low, high, default):
    try:
        return max(low, min(high, int(value)))
    except (TypeError, ValueError):
        return default


# ─────────────────────────────────────────────────────────────
# PAGES
# ─────────────────────────────────────────────────────────────

@app.get("/")
def page_retriever():
    return render_template("retriever.html", active="retriever", top_k=retriever.TOP_K)


@app.get("/ingest")
def page_ingest():
    return render_template(
        "ingest.html", active="ingest",
        chunk_size=ingest.CHUNK_SIZE, chunk_overlap=ingest.CHUNK_OVERLAP,
        folder=os.path.abspath(ingest.DOCUMENTS_DIR),
    )


@app.get("/expansion")
def page_expansion():
    return render_template(
        "expansion.html", active="expansion",
        num_expansions=query_expansion.NUM_EXPANSIONS,
        top_n=query_expansion.RERANK_TOP_N,
    )


# ─────────────────────────────────────────────────────────────
# API
# ─────────────────────────────────────────────────────────────

@app.get("/api/status")
def api_status():
    folder = ingest.DOCUMENTS_DIR
    pdfs = sorted(f for f in os.listdir(folder) if f.lower().endswith(".pdf"))
    status = {
        "index_exists": index_exists(),
        "vectors": None,
        "pdfs": pdfs,
        "api_key": bool(os.getenv("OPENAI_API_KEY")),
        "embedding_model": ingest.EMBEDDING_MODEL,
    }
    if status["index_exists"]:
        try:
            status["vectors"] = get_vector_store().index.ntotal
        except Exception as e:
            status["error"] = str(e)
    return jsonify(status)


@app.post("/api/ingest")
def api_ingest():
    """Stage 1: PDFs -> chunks -> embeddings -> FAISS index on disk."""
    global _vector_store
    chunk_size = clamp(request.form.get("chunk_size"), 100, 4000, ingest.CHUNK_SIZE)
    chunk_overlap = clamp(request.form.get("chunk_overlap"), 0, 2000, ingest.CHUNK_OVERLAP)
    if chunk_overlap >= chunk_size:
        return jsonify(error="Chunk overlap must be smaller than chunk size."), 400

    files = [f for f in request.files.getlist("files") if f.filename]
    use_upload = request.form.get("source") == "upload"
    if use_upload and not files:
        return jsonify(error="Choose at least one PDF to upload."), 400

    t0 = time.time()
    with _lock:
        # split_documents() reads these module-level settings at call time.
        ingest.CHUNK_SIZE = chunk_size
        ingest.CHUNK_OVERLAP = chunk_overlap
        try:
            with tempfile.TemporaryDirectory() as tmp:
                docs_dir = ingest.DOCUMENTS_DIR
                if use_upload:
                    for f in files:
                        f.save(os.path.join(tmp, os.path.basename(f.filename)))
                    docs_dir = tmp
                documents = ingest.load_documents(docs_dir)
                chunks = ingest.split_documents(documents)
            vector_store = ingest.embed_and_store(chunks)
            ingest.save_vector_store(vector_store, ingest.FAISS_INDEX_PATH)
            _vector_store = None  # reload the new index on the next search
        except Exception as e:
            return jsonify(error=str(e)), 500

    return jsonify(
        elapsed=round(time.time() - t0, 1),
        files=sorted({os.path.basename(d.metadata.get("source", "")) for d in documents}),
        pages=len(documents),
        chunks=len(chunks),
        vectors=vector_store.index.ntotal,
        avg_chars=int(sum(len(c.page_content) for c in chunks) / max(len(chunks), 1)),
        chunk_size=chunk_size,
        chunk_overlap=chunk_overlap,
        samples=[doc_to_json(c) for c in chunks[:3]],
    )


@app.post("/api/retrieve")
def api_retrieve():
    """Stage 2: plain similarity search, no expansion or reranking."""
    data = request.get_json(force=True)
    query = (data.get("query") or "").strip()
    k = clamp(data.get("k"), 1, 30, retriever.TOP_K)
    if not query:
        return jsonify(error="Enter a question."), 400

    t0 = time.time()
    with _lock:
        try:
            vector_store = get_vector_store()
            # Same search the retriever.py retriever runs ("similarity"),
            # called directly so the L2 distance comes back too.
            results = vector_store.similarity_search_with_score(query, k=k)
        except Exception as e:
            return jsonify(error=str(e)), 500

    return jsonify(
        elapsed=round(time.time() - t0, 1),
        vectors=vector_store.index.ntotal,
        chunks=[doc_to_json(d, distance=round(float(s), 4)) for d, s in results],
    )


@app.post("/api/expansion")
def api_expansion():
    """Stage 3: expand -> retrieve each phrasing -> dedupe -> rerank -> answer."""
    data = request.get_json(force=True)
    question = (data.get("query") or "").strip()
    num_expansions = clamp(data.get("num_expansions"), 1, 10, query_expansion.NUM_EXPANSIONS)
    top_n = clamp(data.get("top_n"), 1, 20, query_expansion.RERANK_TOP_N)
    do_rerank = bool(data.get("rerank", True))
    do_answer = bool(data.get("answer", True))
    if not question:
        return jsonify(error="Enter a question."), 400

    t0 = time.time()
    with _lock:
        try:
            vector_store = get_vector_store()
            ret = retriever.build_retriever(vector_store)

            # STEP 1 — query expansion (LLM)
            queries = query_expansion.expand_query(question, num_expansions)

            # STEP 2 — one search per phrasing, merged and deduplicated
            seen, merged, per_query = set(), [], []
            for i, q in enumerate(queries):
                rows = []
                for chunk in ret.invoke(q):
                    is_new = chunk.page_content not in seen
                    if is_new:
                        seen.add(chunk.page_content)
                        merged.append(chunk)
                    rows.append(doc_to_json(chunk, new=is_new, merged_rank=len(merged) if is_new else None))
                per_query.append({
                    "query": q,
                    "label": "original" if i == 0 else f"expansion {i}",
                    "results": rows,
                    "new": sum(r["new"] for r in rows),
                })
            retrieved_total = sum(len(p["results"]) for p in per_query)

            # STEP 3 — rerank against the ORIGINAL question with the cross-encoder
            ranked = []
            if do_rerank and merged:
                model = reranker.get_reranker_model()
                scores = model.predict([[question, c.page_content] for c in merged])
                scored = sorted(
                    ((c, float(s), i + 1) for i, (c, s) in enumerate(zip(merged, scores))),
                    key=lambda t: t[1], reverse=True,
                )
                kept = [c for c, _, _ in scored[:top_n]]
                ranked = [
                    doc_to_json(c, score=round(s, 4), original_rank=orig, kept=rank <= top_n)
                    for rank, (c, s, orig) in enumerate(scored, start=1)
                ]
            else:
                kept = merged[:top_n]

            # STEP 4 — final answer (gpt-4o) from the kept chunks only
            answer = None
            if do_answer:
                answer = answer_chain.build_answer_chain().invoke({
                    "context": answer_chain.format_context(kept),
                    "question": question,
                })
        except Exception as e:
            return jsonify(error=str(e)), 500

    return jsonify(
        elapsed=round(time.time() - t0, 1),
        queries=queries,
        per_query=per_query,
        stats={
            "queries": len(queries),
            "retrieved": retrieved_total,
            "duplicates": retrieved_total - len(merged),
            "unique": len(merged),
            "sent": len(kept),
        },
        reranked=do_rerank,
        ranked=ranked,
        kept=[doc_to_json(c) for c in kept],
        answer=answer,
        top_n=top_n,
    )


if __name__ == "__main__":
    app.run(debug=True, port=5000)

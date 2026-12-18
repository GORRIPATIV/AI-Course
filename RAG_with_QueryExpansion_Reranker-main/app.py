##############################################################################
# app.py
#
# PURPOSE:
#   A Streamlit UI on top of ingest.py (stage 1) and retriever.py (stage 2).
#   It does not re-implement any pipeline logic — it imports and calls the
#   same functions those scripts use, so the UI and the CLI never drift apart.
#
# RUN:
#   streamlit run app.py
##############################################################################

import os
import tempfile
from contextlib import contextmanager

os.environ.setdefault("KMP_DUPLICATE_LIB_OK", "TRUE")
# Must be set before faiss is imported (see ingest.py for the explanation).

import pandas as pd
import streamlit as st

import answer_chain
import ingest
import reranker
import retriever

st.set_page_config(page_title="RAG Ingest & Retrieve", page_icon="🔎", layout="wide")


# ─────────────────────────────────────────────────────────────
# CACHED VECTOR STORE
# Loading the index re-reads index.pkl from disk, so cache it and only
# clear the cache after a fresh ingest.
# ─────────────────────────────────────────────────────────────

@st.cache_resource(show_spinner="Loading FAISS index...")
def get_vector_store(index_path: str):
    return retriever.load_vector_store(index_path)


def index_exists(path: str) -> bool:
    return os.path.exists(os.path.join(path, "index.faiss"))


@contextmanager
def override(module, **settings):
    """Temporarily change a pipeline module's config constants (e.g. TOP_K),
    then restore them, so the defaults the sliders start from never drift."""
    old = {name: getattr(module, name) for name in settings}
    for name, value in settings.items():
        setattr(module, name, value)
    try:
        yield
    finally:
        for name, value in old.items():
            setattr(module, name, value)


def retrieve(vector_store, query: str, k: int) -> list:
    """Runs the retriever exactly as retriever.py builds it, with K chunks."""
    with override(retriever, TOP_K=k):
        return retriever.build_retriever(vector_store).invoke(query)


# ─────────────────────────────────────────────────────────────
# SIDEBAR — index status and shared settings
# ─────────────────────────────────────────────────────────────

with st.sidebar:
    st.header("Index")
    index_path = st.text_input("FAISS index path", value=ingest.FAISS_INDEX_PATH)
    st.caption(f"Embedding model: `{ingest.EMBEDDING_MODEL}`")

    if index_exists(index_path):
        try:
            vs = get_vector_store(index_path)
            st.success(f"Index loaded — {vs.index.ntotal} vectors")
        except Exception as e:
            st.error(f"Could not load index: {e}")
    else:
        st.warning("No index found. Build one in the Ingest tab.")

    if not os.getenv("OPENAI_API_KEY"):
        st.error("OPENAI_API_KEY is not set (check your .env file).")


st.title("🔎 RAG Pipeline — Ingest, Retrieve & Rerank")
tab_ingest, tab_retrieve, tab_rerank = st.tabs(["1 · Ingest PDFs", "2 · Retrieve", "3 · Rerank"])


# ─────────────────────────────────────────────────────────────
# TAB 1: INGEST  (ingest.py)
# ─────────────────────────────────────────────────────────────

with tab_ingest:
    st.subheader("Build the vector index")

    source = st.radio(
        "PDF source",
        ["Upload PDFs", "Use PDFs in a folder"],
        horizontal=True,
    )

    uploaded_files = None
    folder = ingest.DOCUMENTS_DIR
    if source == "Upload PDFs":
        uploaded_files = st.file_uploader(
            "Upload one or more PDF reports", type=["pdf"], accept_multiple_files=True
        )
    else:
        folder = st.text_input("Folder to scan", value=ingest.DOCUMENTS_DIR)
        if os.path.isdir(folder):
            pdfs = sorted(f for f in os.listdir(folder) if f.lower().endswith(".pdf"))
            if pdfs:
                st.write(f"Found **{len(pdfs)}** PDF(s):")
                for name in pdfs:
                    st.markdown(f"- `{name}`")
            else:
                st.info("No PDFs in that folder.")
        else:
            st.error("Folder does not exist.")

    col1, col2 = st.columns(2)
    chunk_size = col1.slider("Chunk size (characters)", 100, 2000, ingest.CHUNK_SIZE, 50)
    chunk_overlap = col2.slider(
        "Chunk overlap (characters)", 0, max(0, chunk_size - 50),
        min(ingest.CHUNK_OVERLAP, max(0, chunk_size - 50)), 25,
    )

    if st.button("Run ingestion", type="primary"):
        if source == "Upload PDFs" and not uploaded_files:
            st.error("Upload at least one PDF first.")
            st.stop()

        try:
            with st.status("Ingesting...", expanded=True) as status:
                with tempfile.TemporaryDirectory() as tmp:
                    docs_dir = folder
                    if source == "Upload PDFs":
                        for f in uploaded_files:
                            with open(os.path.join(tmp, f.name), "wb") as out:
                                out.write(f.getbuffer())
                        docs_dir = tmp

                    st.write("**Step 1** — Loading PDFs...")
                    documents = ingest.load_documents(docs_dir)
                    st.write(f"Loaded {len(documents)} page(s).")

                    st.write("**Step 2** — Splitting into chunks...")
                    # split_documents() reads these module settings at call time.
                    with override(ingest, CHUNK_SIZE=chunk_size, CHUNK_OVERLAP=chunk_overlap):
                        chunks = ingest.split_documents(documents)
                    st.write(f"Created {len(chunks)} chunk(s).")

                st.write("**Step 3** — Embedding chunks (OpenAI API)...")
                vector_store = ingest.embed_and_store(chunks)
                st.write(f"Index contains {vector_store.index.ntotal} vector(s).")

                st.write("**Step 4** — Saving index to disk...")
                ingest.save_vector_store(vector_store, index_path)
                st.write(f"Saved to `{index_path}` (index.faiss, index.pkl).")

                status.update(label="Ingestion complete ✅", state="complete")

            get_vector_store.clear()  # force the Retrieve tab to reload the new index

            m1, m2, m3 = st.columns(3)
            m1.metric("Pages", len(documents))
            m2.metric("Chunks", len(chunks))
            m3.metric("Avg chunk length", int(sum(len(c.page_content) for c in chunks) / max(len(chunks), 1)))

            if chunks:
                with st.expander("Sample chunks", expanded=True):
                    for c in chunks[:3]:
                        st.caption(f"{os.path.basename(c.metadata.get('source', '?'))} · page {c.metadata.get('page', 0) + 1}")
                        st.text(c.page_content)
                        st.divider()
        except Exception as e:
            st.error(f"Ingestion failed: {e}")


# ─────────────────────────────────────────────────────────────
# TAB 2: RETRIEVE  (retriever.py)
# ─────────────────────────────────────────────────────────────

with tab_retrieve:
    st.subheader("Test raw retrieval")
    st.caption("Plain similarity search — no query expansion, no reranking, no LLM answer.")

    if not index_exists(index_path):
        st.info("Build the index in the Ingest tab first.")
    else:
        with st.form("query_form"):
            query = st.text_input("Your question", placeholder="e.g. What was Q2 EBITDA?")
            top_k = st.slider("Top K chunks", 1, 20, retriever.TOP_K)
            submitted = st.form_submit_button("Search", type="primary")

        if submitted and query.strip():
            try:
                vector_store = get_vector_store(index_path)

                with st.spinner("Searching..."):
                    # Same retriever retriever.py builds, with the chosen K.
                    chunks = retrieve(vector_store, query, top_k)
                    # Scores for display only (FAISS L2 distance: lower = closer).
                    scored = vector_store.similarity_search_with_score(query, k=top_k)
                scores = {d.page_content: s for d, s in scored}

                st.write(f"Retrieved **{len(chunks)}** chunk(s) for: _{query}_")
                for i, chunk in enumerate(chunks, start=1):
                    source = os.path.basename(chunk.metadata.get("source", "unknown source"))
                    page = chunk.metadata.get("page", 0) + 1
                    score = scores.get(chunk.page_content)
                    score_txt = f" · distance {score:.4f}" if score is not None else ""
                    with st.expander(f"Chunk {i} — {source} · page {page}{score_txt}", expanded=i <= 3):
                        st.caption(f"{len(chunk.page_content)} characters")
                        st.text(chunk.page_content)
            except Exception as e:
                st.error(f"Retrieval failed: {e}")


# ─────────────────────────────────────────────────────────────
# TAB 3: RERANK  (reranker.py)
# Retrieve a wide set of candidates with FAISS, then re-score each one
# against the question with the cross-encoder and keep the best N.
# ─────────────────────────────────────────────────────────────

@st.cache_resource(show_spinner="Loading reranker model (first run only, can take a minute)...")
def get_reranker_model():
    return reranker.get_reranker_model()


with tab_rerank:
    st.subheader("Retrieve, then rerank with a cross-encoder")
    st.caption(
        f"FAISS returns the candidates closest in embedding space; the cross-encoder "
        f"`{reranker.RERANKER_MODEL}` then reads each (question, chunk) pair together "
        "and re-scores it for real relevance."
    )

    if not index_exists(index_path):
        st.info("Build the index in the Ingest tab first.")
    else:
        with st.form("rerank_form"):
            rr_query = st.text_input("Your question", placeholder="e.g. What was Q2 EBITDA?")
            c1, c2 = st.columns(2)
            candidates_k = c1.slider("Candidates to retrieve (K)", 2, 30, 15)
            top_n = c2.slider("Keep top N after reranking", 1, 15, reranker.TOP_N)
            gen_answer = st.checkbox(
                f"Generate answer with {answer_chain.ANSWER_MODEL} from the kept chunks", value=True)
            rr_submitted = st.form_submit_button("Retrieve & rerank", type="primary")

        if rr_submitted and rr_query.strip():
            top_n = min(top_n, candidates_k)
            try:
                vector_store = get_vector_store(index_path)
                with st.spinner("Retrieving candidates..."):
                    candidates = retrieve(vector_store, rr_query, candidates_k)

                model = get_reranker_model()
                with st.spinner(f"Reranking {len(candidates)} chunks..."):
                    scores = model.predict([[rr_query, c.page_content] for c in candidates])
                    # Same scoring as reranker.rerank(), kept here so the UI can show
                    # every score and how far each chunk moved.

                order = sorted(range(len(candidates)), key=lambda i: float(scores[i]), reverse=True)
                kept = [candidates[i] for i in order[:top_n]]

                rows = []
                for new_rank, i in enumerate(order, start=1):
                    chunk = candidates[i]
                    rows.append({
                        "New rank": new_rank,
                        "FAISS rank": i + 1,
                        "Moved": (i + 1) - new_rank,
                        "Score": float(scores[i]),
                        "Status": "kept" if new_rank <= top_n else "dropped",
                        "Source": os.path.basename(chunk.metadata.get("source", "unknown")),
                        "Page": chunk.metadata.get("page", 0) + 1,
                        "Preview": " ".join(chunk.page_content.split())[:200],
                    })
                df = pd.DataFrame(rows)

                m1, m2, m3 = st.columns(3)
                m1.metric("Candidates", len(candidates))
                m2.metric("Kept", len(kept))
                promoted = sum(1 for i in order[:top_n] if i >= top_n)
                m3.metric("Promoted into top N", promoted,
                          help="Chunks FAISS ranked below the cut-off that the reranker moved into the kept set.")

                if gen_answer:
                    # Same answer step as query_expansion.py: only the reranked top N
                    # chunks go into the prompt, via answer_chain.py.
                    with st.spinner(f"Generating answer with {answer_chain.ANSWER_MODEL}..."):
                        answer = answer_chain.build_answer_chain().invoke({
                            "context": answer_chain.format_context(kept),
                            "question": rr_query,
                        })
                    with st.container(border=True):
                        st.markdown("**Answer**")
                        st.markdown(answer.replace("$", r"\$"))  # keep "$" from turning into math
                        st.caption(f"Based on the top {len(kept)} reranked chunk(s) listed below.")

                st.markdown("**Before → after**")
                st.dataframe(
                    df,
                    hide_index=True,
                    alt="Reranked candidate chunks with FAISS rank, cross-encoder score and kept or dropped status",
                    column_config={
                        "Moved": st.column_config.NumberColumn(
                            format="%+d", help="Positive = moved up compared with FAISS order"),
                        "Score": st.column_config.ProgressColumn(
                            format="%.3f", min_value=float(df["Score"].min()), max_value=float(df["Score"].max()),
                            help="Cross-encoder relevance score (higher = more relevant)"),
                        "Preview": st.column_config.TextColumn(width="large"),
                    },
                )

                st.markdown(f"**Top {len(kept)} chunks after reranking**")
                for rank, chunk in enumerate(kept, start=1):
                    source = os.path.basename(chunk.metadata.get("source", "unknown source"))
                    page = chunk.metadata.get("page", 0) + 1
                    row = df.iloc[rank - 1]
                    with st.expander(
                        f"#{rank} — {source} · page {page} · score {row['Score']:.3f} "
                        f"(was #{row['FAISS rank']} in FAISS)",
                        expanded=rank <= 2,
                    ):
                        st.text(chunk.page_content)
            except Exception as e:
                st.error(f"Reranking failed: {e}")

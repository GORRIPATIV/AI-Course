"""rerank.py - cross-encoder reranking of the agent's candidates."""
from sentence_transformers import CrossEncoder
import config
def show(chunks):
    print("\n=== KEPT CHUNKS ===")
    for i, c in enumerate(chunks, start=1):
        text = c["text"][:150].replace("\n", " ")
        print(f"   {i}. {c['id']}  embed_rank={c.get('embed_rank', i)}  rerank_score={c.get('rerank_score', '-')}")
        print(f"      {text}...")
    return chunks
_model = None
def get_model() -> CrossEncoder:
    global _model
    if _model is None:                       # load once; it is ~90 MB
        _model = CrossEncoder(config.RERANK_MODEL)
    return _model
def dedupe(chunks: list[dict]) -> list[dict]:
    # TODO 8.1: keep the first occurrence of each chunk id
    chunks_set = set()
    unique_chunks = []
    for chunk in chunks:
        if chunk["id"] not in chunks_set:
            chunks_set.add(chunk["id"])
            unique_chunks.append(chunk)
    return unique_chunks
def rerank(question: str, chunks: list[dict], top_k: int = config.RERANK_TOP_K) -> list[dict]:
    chunks = dedupe(chunks)
    if not config.USE_RERANKER:
        # baseline for Question D1: just keep the highest embedding scores
        return show(sorted(chunks, key=lambda c: c["score"], reverse=True)[:top_k])
    # TODO 8.2: score every (question, chunk["text"]) pair with get_model().predict(...)
    by_embedding = sorted(chunks, key=lambda c: c["score"], reverse=True)
    for rank, chunk in enumerate(by_embedding, start=1):
        chunk["embed_rank"] = rank
    scores = get_model().predict([(question, chunk["text"]) for chunk in chunks])
    # TODO 8.3: return the top_k chunks by that score, each with a new key "rerank_score"
    #           and keep the old embedding rank so you can print how far each chunk moved
    for i, chunk in enumerate(chunks):
        chunk["rerank_score"] = float(scores[i])
    return show(sorted(chunks, key=lambda c: c["rerank_score"], reverse=True)[:top_k])
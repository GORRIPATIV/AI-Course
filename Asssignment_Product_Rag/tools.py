"""tools.py - retrieval exposed as a tool the research agent can call."""
from typing import Literal, Optional
from langchain_core.tools import tool
import config
from ingest import get_collection
_collection = get_collection()
DocType = Literal["prd", "pricing", "releases", "competitive", "insights"]
@tool
def search_product_docs(query: str, doc_type: Optional[DocType] = None) -> list[dict]:
    """Search FlowDesk's internal product documents.
    query: a short, specific search query (rewrite the user's question; do not paste it).
    doc_type: restrict to one document. prd = features/requirements/targets,
        pricing = plans/prices/discounts, releases = versions/dates/roadmap,
        competitive = competitors, competitor prices, win rates (dated March 2026, may be outdated),
        insights = customers/ARR/NPS/churn/feature requests. Leave empty to search all.
    """
    # TODO 7.1: build a Chroma `where` filter from doc_type (None -> no filter)
    where = {"doc_type": doc_type} if doc_type is not None else None
    res = _collection.query(query_texts=[query], n_results=config.SEARCH_TOP_K, where=where)
    # TODO 7.2: turn `res` into a list of chunk dicts:
    # {"id", "text", "doc_type", "doc_date", "page", "score"}
    #   score = 1 - distance   (the collection uses cosine distance
    chunks = []
    for id_, text, meta, dist in zip(res["ids"][0], res["documents"][0], res["metadatas"][0], res["distances"][0]):
        chunks.append({"id": id_, "text": text, "doc_type": meta.get("doc_type"), "doc_date": meta.get("doc_date"), "page": meta.get("page"), "score": 1 - dist})
    return chunks
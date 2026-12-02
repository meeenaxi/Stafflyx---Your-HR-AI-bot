"""
Stafflyx HR AI - Retrieval Agent.

1. Semantic search in the FAISS store (optionally restricted to the KB
   category suggested by the query agent, with a fallback to all categories).
2. Keyword reranking: blends the cosine score with the share of query
   keywords that appear in each chunk.
3. Groups the top results by media type for the context builder and the UI.
"""

import re
from typing import Any, Dict, List, Optional

from config.settings import RERANK_TOP_N, RETRIEVAL_TOP_K, SIMILARITY_THRESHOLD
from backend.vector_db.faiss_store import get_vector_store

SEMANTIC_WEIGHT = 0.8
KEYWORD_WEIGHT = 0.2
FALLBACK_THRESHOLD = 0.08

_STOPWORDS = {
    "a", "an", "and", "are", "am", "as", "at", "be", "by", "can", "do", "does", "for",
    "from", "how", "i", "in", "is", "it", "me", "my", "of", "on", "or", "the", "to",
    "what", "when", "where", "which", "who", "why", "will", "with", "you", "your",
    "there", "this", "that", "have", "has", "get", "about",
}

TEXT_TYPES = {"pdf", "docx", "markdown", "md", "txt"}


def _keywords(query: str) -> List[str]:
    return [w for w in re.findall(r"[a-z0-9]+", query.lower())
            if w not in _STOPWORDS and len(w) > 2]


def _keyword_score(text: str, keywords: List[str]) -> float:
    if not keywords:
        return 0.0
    t = text.lower()
    return sum(1 for k in keywords if k in t) / len(keywords)


def _group(chunks: List[Dict[str, Any]]) -> Dict[str, List[Dict[str, Any]]]:
    grouped = {"text": [], "video": [], "link": [], "image": []}
    for c in chunks:
        st = c.get("metadata", {}).get("source_type", "")
        key = "text" if st in TEXT_TYPES else st
        grouped.setdefault(key, []).append(c)
    return grouped


def retrieve_and_rerank(query: str, category_filter: Optional[str] = None,
                        top_k: int = RETRIEVAL_TOP_K, top_n: int = RERANK_TOP_N) -> Dict[str, Any]:
    """Retrieve, rerank and group knowledge-base chunks for ``query``."""
    store = get_vector_store()
    candidates = store.query_sync(query, top_k=top_k, category_filter=category_filter)
    if category_filter and not candidates:
        candidates = store.query_sync(query, top_k=top_k)  # hint was wrong: search everything

    keywords = _keywords(query)
    for c in candidates:
        c["keyword_score"] = _keyword_score(c["text"], keywords)
        c["reranked_score"] = round(SEMANTIC_WEIGHT * c["score"] + KEYWORD_WEIGHT * c["keyword_score"], 4)

    # Hashed fallback embeddings produce lower cosine scores than MiniLM.
    threshold = SIMILARITY_THRESHOLD if store.embedder.name != "hashing-fallback" else FALLBACK_THRESHOLD
    ranked = sorted(candidates, key=lambda c: c["reranked_score"], reverse=True)
    relevant = [c for c in ranked if c["score"] >= threshold][:top_n]

    return {
        "chunks": relevant,
        "grouped": _group(relevant),
        "retrieved_count": len(relevant),
        "top_score": relevant[0]["reranked_score"] if relevant else 0.0,
    }

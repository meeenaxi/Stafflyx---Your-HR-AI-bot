"""
Stafflyx HR AI - FAISS vector store.

Stores normalised chunk embeddings in a FAISS inner-product index (so scores
are cosine similarities) together with each chunk's text and metadata.
Persists to disk under data/faiss_db/ and supports upsert by chunk id,
deletion by source file and simple statistics for the admin console.

All methods are synchronous and thread-safe; FastAPI routes call them via
asyncio.to_thread().
"""

import logging
import pickle
import threading
from collections import Counter
from typing import Any, Dict, List, Optional

import faiss
import numpy as np

from config.settings import FAISS_INDEX_PATH, FAISS_META_PATH, VECTOR_DB_DIR
from backend.vector_db.embeddings import get_embedder

logger = logging.getLogger(__name__)


class VectorStore:
    def __init__(self):
        self._lock = threading.RLock()
        self.embedder = get_embedder()
        self.records: List[Dict[str, Any]] = []  # [{"id", "text", "metadata"}], aligned with index rows
        self.index = None
        self._load()

    # ── Persistence ───────────────────────────────────────────────────────────

    def _new_index(self):
        return faiss.IndexFlatIP(self.embedder.dim)

    def _load(self):
        if FAISS_INDEX_PATH.exists() and FAISS_META_PATH.exists():
            try:
                with open(FAISS_META_PATH, "rb") as f:
                    saved = pickle.load(f)
                index = faiss.read_index(str(FAISS_INDEX_PATH))
                if saved.get("embedder") != self.embedder.name or index.d != self.embedder.dim:
                    logger.warning("Saved index was built with a different embedder; "
                                   "starting empty. Run a full re-index.")
                else:
                    self.index, self.records = index, saved["records"]
                    logger.info(f"Loaded FAISS index with {len(self.records)} chunks")
                    return
            except Exception as e:
                logger.error(f"Failed to load FAISS index ({e}); starting empty.")
        self.index, self.records = self._new_index(), []

    def _save(self):
        VECTOR_DB_DIR.mkdir(parents=True, exist_ok=True)
        faiss.write_index(self.index, str(FAISS_INDEX_PATH))
        with open(FAISS_META_PATH, "wb") as f:
            pickle.dump({"embedder": self.embedder.name, "records": self.records}, f)

    def _rebuild(self, records: List[Dict[str, Any]]):
        """Rebuild the index from records (FAISS flat indexes can't delete rows cheaply)."""
        index = self._new_index()
        if records:
            index.add(self.embedder.encode([r["text"] for r in records]))
        self.index, self.records = index, records

    # ── Writes ────────────────────────────────────────────────────────────────

    def add_chunks_sync(self, chunks: List[Dict[str, Any]]) -> int:
        """Upsert chunks (matched by id). Returns the number of chunks written."""
        if not chunks:
            return 0
        with self._lock:
            # Re-indexing a file replaces all of its previous chunks, so edited
            # files never leave stale text behind.
            new_ids = {c["id"] for c in chunks}
            files = {c["metadata"].get("file_name") for c in chunks}
            keep = [r for r in self.records
                    if r["id"] not in new_ids and r["metadata"].get("file_name") not in files]
            if len(keep) != len(self.records):
                self._rebuild(keep)

            vectors = self.embedder.encode([c["text"] for c in chunks])
            self.index.add(vectors)
            self.records.extend({"id": c["id"], "text": c["text"], "metadata": c["metadata"]} for c in chunks)
            self._save()
            return len(chunks)

    def delete_by_source(self, file_name: str) -> int:
        """Remove every chunk that came from ``file_name``. Returns count removed."""
        with self._lock:
            keep = [r for r in self.records if r["metadata"].get("file_name") != file_name]
            removed = len(self.records) - len(keep)
            if removed:
                self._rebuild(keep)
                self._save()
            return removed

    def reset_collection(self):
        """Delete everything."""
        with self._lock:
            self.index, self.records = self._new_index(), []
            self._save()

    # ── Reads ─────────────────────────────────────────────────────────────────

    def query_sync(self, query: str, top_k: int = 8,
                   category_filter: Optional[str] = None) -> List[Dict[str, Any]]:
        """Return up to top_k chunks ordered by cosine similarity.

        If ``category_filter`` is given, only chunks from that KB category are returned.
        """
        with self._lock:
            if not self.records:
                return []
            qv = self.embedder.encode([query])
            # Search wider when filtering so enough results survive the filter.
            k = len(self.records) if category_filter else min(top_k, len(self.records))
            scores, idxs = self.index.search(qv, k)
            results = []
            for score, i in zip(scores[0], idxs[0]):
                if i < 0:
                    continue
                rec = self.records[i]
                if category_filter and rec["metadata"].get("category") != category_filter:
                    continue
                results.append({**rec, "score": float(score)})
                if len(results) >= top_k:
                    break
            return results

    def get_stats(self) -> Dict[str, Any]:
        with self._lock:
            metas = [r["metadata"] for r in self.records]
            return {
                "total_chunks": len(self.records),
                "unique_files": len({m.get("file_name") for m in metas}),
                "source_types": dict(Counter(m.get("source_type", "unknown") for m in metas)),
                "categories": dict(Counter(m.get("category", "general") for m in metas)),
                "embedder": self.embedder.name,
            }


_store: Optional[VectorStore] = None
_store_lock = threading.Lock()


def get_vector_store() -> VectorStore:
    """Process-wide singleton."""
    global _store
    with _store_lock:
        if _store is None:
            _store = VectorStore()
        return _store

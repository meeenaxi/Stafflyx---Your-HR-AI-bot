"""
Stafflyx HR AI - Embedding model wrapper.

Uses sentence-transformers (all-MiniLM-L6-v2) when available. If the model
cannot be loaded (package missing, or no internet on first run to download
the weights), it falls back to a deterministic hashed bag-of-words embedding
so the system still works for demos and tests. The fallback is lower quality
and logs a warning.
"""

import hashlib
import logging
import re
import threading
from typing import List

import numpy as np

from config.settings import EMBEDDING_DIMENSION, EMBEDDING_MODEL

logger = logging.getLogger(__name__)

_TOKEN_RE = re.compile(r"[a-z0-9]+")


class HashingEmbedder:
    """Dependency-free fallback: hashed unigrams + bigrams, L2-normalised."""

    name = "hashing-fallback"

    def __init__(self, dim: int = EMBEDDING_DIMENSION):
        self.dim = dim

    def _bucket(self, token: str) -> int:
        return int.from_bytes(hashlib.md5(token.encode()).digest()[:4], "little") % self.dim

    def encode(self, texts: List[str]) -> np.ndarray:
        out = np.zeros((len(texts), self.dim), dtype=np.float32)
        for i, text in enumerate(texts):
            tokens = _TOKEN_RE.findall(text.lower())
            for tok in tokens + [f"{a}_{b}" for a, b in zip(tokens, tokens[1:])]:
                out[i, self._bucket(tok)] += 1.0
        norms = np.linalg.norm(out, axis=1, keepdims=True)
        return out / np.maximum(norms, 1e-9)


class SentenceTransformerEmbedder:
    def __init__(self, model_name: str = EMBEDDING_MODEL):
        from sentence_transformers import SentenceTransformer
        self.model = SentenceTransformer(model_name)
        self.name = model_name
        self.dim = self.model.get_sentence_embedding_dimension()

    def encode(self, texts: List[str]) -> np.ndarray:
        vecs = self.model.encode(texts, normalize_embeddings=True, show_progress_bar=False)
        return np.asarray(vecs, dtype=np.float32)


_embedder = None
_lock = threading.Lock()


def get_embedder():
    """Return the process-wide embedder (loaded lazily, once)."""
    global _embedder
    with _lock:
        if _embedder is None:
            try:
                _embedder = SentenceTransformerEmbedder()
                logger.info(f"Loaded embedding model '{_embedder.name}'")
            except Exception as e:
                logger.warning(
                    f"Could not load '{EMBEDDING_MODEL}' ({e}). "
                    "Falling back to hashed bag-of-words embeddings."
                )
                _embedder = HashingEmbedder()
        return _embedder

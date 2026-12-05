"""Hybrid retriever: BM25 keyword score + embedding cosine, fused with fixed weights."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Optional

from .bm25 import BM25
from .chunker import Chunk
from .embeddings import Embedder, cosine, get_embedder


@dataclass
class Hit:
    chunk: Chunk
    kw: float
    vec: float
    score: float


class KnowledgeBase:
    KW_WEIGHT = 0.55
    VEC_WEIGHT = 0.45

    def __init__(self, chunks: Optional[list[Chunk]] = None, embedder: Optional[Embedder] = None) -> None:
        self.embedder = embedder or get_embedder()
        self._static: list[Chunk] = list(chunks or [])
        self._dynamic: dict[str, Chunk] = {}  # payment history, registry state: replaced by id
        self._rebuild()

    # ------------------------------------------------------------------ index
    def _all(self) -> list[Chunk]:
        return self._static + list(self._dynamic.values())

    def _rebuild(self) -> None:
        chunks = self._all()
        texts = [f"{c.source} {c.loc} {c.text}" for c in chunks]
        self._bm25 = BM25(texts)
        self._vecs = self.embedder.embed(texts)

    def upsert(self, chunk: Chunk) -> None:
        """Add or replace a dynamic chunk (e.g. a new payment record) and re-index."""
        self._dynamic[chunk.id] = chunk
        self._rebuild()

    def clear_dynamic(self) -> None:
        self._dynamic.clear()
        self._rebuild()

    def all(self) -> list[Chunk]:
        return self._all()

    # ------------------------------------------------------------------ search
    def search(self, query: str, k: int = 5, where: Optional[Callable[[Chunk], bool]] = None) -> list[Hit]:
        chunks = self._all()
        if not chunks:
            return []
        kw_raw = self._bm25.scores(query)
        top = max(kw_raw) or 1.0
        qv = self.embedder.embed([query])[0]
        hits: list[Hit] = []
        for c, kw, v in zip(chunks, kw_raw, self._vecs):
            if where is not None and not where(c):
                continue
            kw_n = kw / top if top > 0 else 0.0
            vec = max(0.0, cosine(qv, v))
            hits.append(Hit(c, round(kw_n, 3), round(vec, 3), round(self.KW_WEIGHT * kw_n + self.VEC_WEIGHT * vec, 3)))
        hits.sort(key=lambda h: h.score, reverse=True)
        return [h for h in hits[:k] if h.score > 0]

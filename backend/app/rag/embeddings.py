"""Embedding providers (vector half of hybrid retrieval).

Default: a deterministic hashing embedder (character n-grams + words into 512 signed buckets). It needs no
network, no model download and gives reproducible scores, which is what we want for a demo and for tests.
Optional: sentence-transformers, selected with EMBEDDING_PROVIDER=sentence-transformers. The retriever
only depends on the `embed()` interface, so a hosted embedding API or pgvector can be dropped in.
"""
from __future__ import annotations

import math
import os
import re
import zlib
from typing import Protocol

DIM = 512


class Embedder(Protocol):
    name: str

    def embed(self, texts: list[str]) -> list[list[float]]: ...


class HashingEmbedder:
    name = "hashing-512"

    def _vec(self, text: str) -> list[float]:
        v = [0.0] * DIM
        t = re.sub(r"\s+", " ", text.lower())
        feats = re.findall(r"[a-z0-9]+(?:-[a-z0-9]+)*", t)
        for n in (3, 4, 5):
            feats += [t[i : i + n] for i in range(len(t) - n + 1)]
        for f in feats:
            h = zlib.crc32(f.encode())
            v[h % DIM] += 1.0 if (h >> 16) & 1 else -1.0
        norm = math.sqrt(sum(x * x for x in v)) or 1.0
        return [x / norm for x in v]

    def embed(self, texts: list[str]) -> list[list[float]]:
        return [self._vec(t) for t in texts]


class SentenceTransformerEmbedder:  # pragma: no cover - optional dependency
    def __init__(self, model: str = "sentence-transformers/all-MiniLM-L6-v2") -> None:
        from sentence_transformers import SentenceTransformer

        self.name = model
        self._m = SentenceTransformer(model)

    def embed(self, texts: list[str]) -> list[list[float]]:
        return [list(map(float, v)) for v in self._m.encode(texts, normalize_embeddings=True)]


def get_embedder() -> Embedder:
    if os.getenv("EMBEDDING_PROVIDER", "hash").lower().startswith("sentence"):
        return SentenceTransformerEmbedder()
    return HashingEmbedder()


def cosine(a: list[float], b: list[float]) -> float:
    return sum(x * y for x, y in zip(a, b))

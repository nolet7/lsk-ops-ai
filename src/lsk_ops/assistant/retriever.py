"""RAG retrieval (Module 8): chunk -> embed -> hybrid retrieve (BM25 + vector) -> re-rank.

Vector backends (VECTOR_BACKEND):
- numpy  (default) in-memory cosine search; zero extra dependencies, fine for a few thousand chunks
- faiss  FAISS IndexFlatIP, same vectors; the step up for large local indexes and offline evals
- chroma Chroma persistent collection; the Dev-environment vector DB
Pinecone is the managed Prod option: swap `_VectorIndex` for a Pinecone index with the same API.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer

from lsk_ops.config import get_settings

TOKEN = re.compile(r"[a-z0-9]+")
STOP = set(
    "the a an and or of to in for is are be on at by with from this that it as who what how when "
    "where which why do does did i my me we our can should would please".split()
)


def tokenize(text: str) -> list[str]:
    return [t for t in TOKEN.findall(text.lower()) if t not in STOP]


@dataclass(frozen=True)
class Chunk:
    chunk_id: str
    doc_id: str
    title: str
    section: str
    text: str
    owner_role: str


def chunk_markdown(path: Path) -> list[Chunk]:
    """Split on '## ' headings; each chunk keeps doc and section metadata for filtering + citing."""
    raw = path.read_text()
    title = raw.splitlines()[0].lstrip("# ").strip()
    doc_id = title.split(" ")[0]
    owner = ""
    m = re.search(r"Owner role: ([^.\n]+)", raw)
    if m:
        owner = m.group(1).strip()
    chunks = []
    for i, part in enumerate(re.split(r"\n(?=## )", raw)):
        lines = part.strip().splitlines()
        section = lines[0].lstrip("# ").strip() if lines[0].startswith("##") else "Overview"
        body = "\n".join(lines[1:] if lines[0].startswith("#") else lines).strip()
        if body:
            chunks.append(Chunk(f"{doc_id}#{i}", doc_id, title, section, body, owner))
    return chunks


class _BM25:
    def __init__(self, docs: list[list[str]], k1: float = 1.5, b: float = 0.75) -> None:
        self.docs, self.k1, self.b = docs, k1, b
        self.avgdl = sum(map(len, docs)) / max(len(docs), 1)
        df = Counter(t for d in docs for t in set(d))
        n = len(docs)
        self.idf = {t: math.log(1 + (n - f + 0.5) / (f + 0.5)) for t, f in df.items()}
        self.tf = [Counter(d) for d in docs]

    def scores(self, query: list[str]) -> np.ndarray:
        out = np.zeros(len(self.docs))
        for i, (tf, d) in enumerate(zip(self.tf, self.docs, strict=True)):
            norm = self.k1 * (1 - self.b + self.b * len(d) / self.avgdl)
            out[i] = sum(
                self.idf.get(t, 0) * tf[t] * (self.k1 + 1) / (tf[t] + norm)
                for t in query
                if t in tf
            )
        return out


class _VectorIndex:
    """Embeds chunks with TF-IDF (swap for a HuggingFace sentence embedding model in Prod)."""

    def __init__(self, texts: list[str], backend: str) -> None:
        self.vectorizer = TfidfVectorizer(
            ngram_range=(1, 2), sublinear_tf=True, stop_words="english"
        )
        mat = self.vectorizer.fit_transform(texts).toarray().astype("float32")
        self.matrix = mat / (np.linalg.norm(mat, axis=1, keepdims=True) + 1e-9)
        self.backend = backend
        self._faiss = None
        self._chroma = None
        if backend == "faiss":
            import faiss  # optional

            self._faiss = faiss.IndexFlatIP(self.matrix.shape[1])
            self._faiss.add(self.matrix)
        elif backend == "chroma":
            import chromadb  # optional

            client = chromadb.EphemeralClient()
            self._chroma = client.get_or_create_collection(
                "lsk_sops", metadata={"hnsw:space": "cosine"}
            )
            self._chroma.add(
                ids=[str(i) for i in range(len(texts))],
                embeddings=self.matrix.tolist(),
                documents=texts,
            )

    def embed(self, text: str) -> np.ndarray:
        v = self.vectorizer.transform([text]).toarray().astype("float32")[0]
        return v / (np.linalg.norm(v) + 1e-9)

    def scores(self, text: str) -> np.ndarray:
        q = self.embed(text)
        if self._faiss is not None:
            sims, idx = self._faiss.search(q[None, :], self.matrix.shape[0])
            out = np.zeros(self.matrix.shape[0])
            out[idx[0]] = sims[0]
            return out
        if self._chroma is not None:
            n = self.matrix.shape[0]
            res = self._chroma.query(query_embeddings=[q.tolist()], n_results=n)
            out = np.zeros(n)
            for id_, dist in zip(res["ids"][0], res["distances"][0], strict=True):
                out[int(id_)] = 1.0 - dist
            return out
        return self.matrix @ q


@dataclass
class Hit:
    chunk: Chunk
    score: float
    bm25: float
    vector: float


class Retriever:
    def __init__(self, docs_dir: Path, backend: str = "numpy") -> None:
        self.chunks = [c for p in sorted(docs_dir.glob("*.md")) for c in chunk_markdown(p)]
        texts = [f"{c.title} {c.section} {c.text}" for c in self.chunks]
        self.bm25 = _BM25([tokenize(t) for t in texts])
        self.vectors = _VectorIndex(texts, backend)

    def search(self, query: str, k: int = 4, doc_prefix: str | None = None) -> list[Hit]:
        q_tokens = tokenize(query)
        bm = self.bm25.scores(q_tokens)
        vec = self.vectors.scores(query)
        # Reciprocal-rank fusion merges keyword and semantic rankings robustly.
        fused = np.zeros(len(self.chunks))
        for arr in (bm, vec):
            for rank, idx in enumerate(np.argsort(-arr)):
                fused[idx] += 1 / (60 + rank)
        candidates = [
            i
            for i in np.argsort(-fused)[: max(k * 3, 8)]
            if doc_prefix is None or self.chunks[i].doc_id.startswith(doc_prefix)
        ]
        # Re-rank: reward chunks whose section heading or text covers more query terms.
        q_set = set(q_tokens)

        def rerank(i: int) -> float:
            c = self.chunks[i]
            cover = len(q_set & set(tokenize(c.section + " " + c.text))) / max(len(q_set), 1)
            return fused[i] * 30 + cover + 0.3 * float(vec[i])

        ranked = sorted(candidates, key=rerank, reverse=True)[:k]
        return [
            Hit(
                self.chunks[i], round(rerank(i), 4), round(float(bm[i]), 3), round(float(vec[i]), 3)
            )
            for i in ranked
        ]


@lru_cache
def get_retriever() -> Retriever:
    s = get_settings()
    return Retriever(s.docs_dir, s.vector_backend)

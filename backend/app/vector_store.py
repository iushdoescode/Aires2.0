"""Chroma vector search for interview prep.

Postgres stays the source of truth for passages and their vectors (table prep_chunks). For each run,
a prep's vectors are loaded into an in-memory Chroma collection, which does the similarity search
with a metadata filter for job-post or resume passages. Rebuilding from Postgres means a restart or
a paused prep (waiting for the user's review) loses nothing.
"""
import threading
from collections import Counter
from dataclasses import dataclass

import chromadb
from chromadb.config import Settings as ChromaSettings

from .models import PrepChunk

_client = None
_client_lock = threading.Lock()


def _chroma():
    global _client
    with _client_lock:
        if _client is None:
            _client = chromadb.EphemeralClient(ChromaSettings(anonymized_telemetry=False))
        return _client


@dataclass
class Passage:
    label: str  # "J3" or "R2", as shown to the LLM
    source_label: str
    kind: str
    text: str
    score: float


class ChromaIndex:
    """One prep's passages in a Chroma collection, searched by cosine similarity."""

    def __init__(self, prep_id: str, chunks: list[PrepChunk], labels: dict[str, str]):
        self.name = f"prep-{prep_id}"
        self.labels = labels  # source id -> human label
        self.chunks = {c.id: c for c in chunks}
        self.counts = Counter(c.kind for c in chunks)
        client = _chroma()
        try:
            client.delete_collection(self.name)  # left over from an interrupted run
        except Exception:  # noqa: BLE001 - nothing to delete
            pass
        # Our own vectors (Voyage or the local stand-in), so Chroma needs no embedding model
        self.collection = client.create_collection(self.name, metadata={"hnsw:space": "cosine"}, embedding_function=None)
        rows = [c for c in chunks if c.embedding]
        step = 500
        for i in range(0, len(rows), step):
            part = rows[i:i + step]
            self.collection.add(
                ids=[c.id for c in part],
                embeddings=[c.embedding for c in part],
                metadatas=[{"kind": c.kind, "source_id": c.source_id} for c in part],
            )

    def search(self, query_vec: list[float], kind: str, k: int) -> list[tuple[PrepChunk, float]]:
        n = min(k, self.counts.get(kind, 0))
        if n <= 0:
            return []
        res = self.collection.query(query_embeddings=[query_vec], n_results=n, where={"kind": kind}, include=["distances"])
        # Chroma returns cosine distance; similarity = 1 - distance
        return [(self.chunks[i], 1 - d) for i, d in zip(res["ids"][0], res["distances"][0])]

    def passages(self, query_vec: list[float], jd_k: int, resume_k: int) -> list[Passage]:
        out = []
        for kind, k, prefix in (("jd", jd_k, "J"), ("resume", resume_k, "R")):
            for i, (c, score) in enumerate(self.search(query_vec, kind, k), 1):
                out.append(Passage(f"{prefix}{i}", self.labels.get(c.source_id, ""), kind, c.text, score))
        return out

    def close(self) -> None:
        try:
            _chroma().delete_collection(self.name)
        except Exception:  # noqa: BLE001
            pass

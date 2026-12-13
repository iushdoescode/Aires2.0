"""Text embeddings for retrieval: Voyage AI when a key is set, otherwise a local stand-in.

The stand-in hashes words and word pairs into a fixed-size vector. It only matches shared
words, unlike a real embedding model, but lets the prep pipeline run without any key."""
import hashlib
import math
import re
import time
from typing import Literal

import httpx

from .config import get_settings

VOYAGE_URL = "https://api.voyageai.com/v1/embeddings"
# Stay well under the per-request limits (1,000 inputs, 1M tokens for voyage-4-lite)
BATCH_INPUTS = 128
BATCH_CHARS = 120_000
BACKOFF_SECONDS = (2, 4, 8, 16, 30)


class EmbeddingError(RuntimeError):
    pass


def embeddings_configured() -> bool:
    return bool(get_settings().voyage_api_key)


def embed(texts: list[str], input_type: Literal["document", "query"]) -> list[list[float]]:
    """One unit-length vector per text, in the same order."""
    if not texts:
        return []
    if not embeddings_configured():
        return [_hashed(t) for t in texts]
    vectors: list[list[float]] = []
    for batch in _batches(texts):
        vectors.extend(_voyage(batch, input_type))
    return vectors


def _batches(texts: list[str]):
    batch, size = [], 0
    for t in texts:
        if batch and (len(batch) >= BATCH_INPUTS or size + len(t) > BATCH_CHARS):
            yield batch
            batch, size = [], 0
        batch.append(t)
        size += len(t)
    if batch:
        yield batch


def _voyage(batch: list[str], input_type: str) -> list[list[float]]:
    s = get_settings()
    body = {"input": batch, "model": s.voyage_model, "input_type": input_type, "output_dimension": s.embedding_dimension}
    for attempt, wait in enumerate((*BACKOFF_SECONDS, None)):
        try:
            res = httpx.post(VOYAGE_URL, headers={"Authorization": f"Bearer {s.voyage_api_key}"}, json=body, timeout=60)
        except httpx.HTTPError as e:
            if wait is None:
                raise EmbeddingError("Couldn't reach the embeddings service.") from e
            time.sleep(wait)
            continue
        # Rate limits and brief outages: back off and retry, as Voyage recommends
        if res.status_code in (429, 500, 502, 503, 504) and wait is not None:
            time.sleep(wait)
            continue
        if res.status_code >= 400:
            raise EmbeddingError(f"Embeddings error {res.status_code}: {res.text[:200]}")
        data = sorted(res.json()["data"], key=lambda d: d["index"])
        return [_unit(d["embedding"]) for d in data]
    raise EmbeddingError("The embeddings service is busy. Try again in a minute.")


_WORD = re.compile(r"[a-z0-9][a-z0-9+#.]*")


def _hashed(text: str) -> list[float]:
    dim = get_settings().embedding_dimension
    words = [w.strip(".") for w in _WORD.findall(text.lower())]
    words = [w for w in words if w]
    vec = [0.0] * dim
    for gram in words + [f"{a} {b}" for a, b in zip(words, words[1:])]:
        h = int.from_bytes(hashlib.blake2b(gram.encode(), digest_size=8).digest(), "big")
        vec[h % dim] += 1.0 if (h >> 32) & 1 else -1.0
    return _unit(vec)


def _unit(vec: list[float]) -> list[float]:
    norm = math.sqrt(sum(x * x for x in vec)) or 1.0
    return [x / norm for x in vec]


def cosine(a: list[float], b: list[float]) -> float:
    # Vectors are stored unit-length, so the dot product is the cosine similarity
    return sum(x * y for x, y in zip(a, b))

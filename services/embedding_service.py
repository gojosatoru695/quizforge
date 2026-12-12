"""Provider-independent EmbeddingProvider interface with offline hashed TF-IDF fallback."""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections import Counter
from collections.abc import Sequence
import hashlib
import math
import re
import struct
from typing import Any

import numpy as np
from openai import (
    APIConnectionError,
    APIError,
    APITimeoutError,
    AuthenticationError,
    BadRequestError,
    OpenAI,
    RateLimitError,
)
from pydantic import BaseModel

import config

_STOPWORDS = frozenset(
    {
        "a", "an", "and", "are", "as", "at", "be", "by", "for", "from",
        "in", "into", "is", "it", "of", "on", "or", "that", "the", "this",
        "to", "was", "were", "will", "with",
    }
)


class EmbeddingSpace(BaseModel):
    """Exact compatibility signature paired with every stored embedding vector."""

    provider: str
    model: str
    dimensions: int
    vector_kind: str  # "dense_neural" | "hashed_tfidf"

    def key(self) -> tuple[str, str, int, str]:
        return (self.provider, self.model, int(self.dimensions), self.vector_kind)

    def label(self) -> str:
        return f"{self.provider}:{self.model} ({self.dimensions}d, {self.vector_kind})"


class EmbeddingError(RuntimeError):
    """Redacted error raised when online embedding execution fails."""

    def __init__(self, user_message: str, detail: str = "") -> None:
        super().__init__(user_message)
        self.user_message = user_message
        self.detail = detail


class EmbeddingProvider(ABC):
    """Minimal contract shared by OpenAI-compatible and offline embedding backends."""

    @abstractmethod
    def space(self) -> EmbeddingSpace:
        """Return exact provider/model/dimension/vector_kind descriptor."""

    @abstractmethod
    def embed_texts(self, texts: Sequence[str]) -> np.ndarray:
        """Return L2-normalized `float32` matrix of shape `(len(texts), dimensions)`."""


class OfflineHashedTfidfEmbeddingProvider(EmbeddingProvider):
    """Deterministic lexical fallback using signed feature hashing + sublinear TF-IDF.

    NOTE: This is strictly a lexical bag-of-ngrams approximation rather than neural
    semantic embeddings; synonyms without shared tokens rely on FTS5 or API embeddings.
    """

    def __init__(self, dimensions: int = 256) -> None:
        self._dimensions = max(32, int(dimensions))

    def space(self) -> EmbeddingSpace:
        return EmbeddingSpace(
            provider="offline",
            model="hashed-tfidf-v1",
            dimensions=self._dimensions,
            vector_kind="hashed_tfidf",
        )

    @staticmethod
    def _tokens(text: str) -> list[str]:
        words = [
            w for w in re.findall(r"[a-z0-9_]+", text.lower())
            if len(w) >= 2 and w not in _STOPWORDS
        ]
        if not words:
            return ["_empty_"]
        bigrams = [f"{words[i]}_{words[i + 1]}" for i in range(len(words) - 1)]
        return words + bigrams

    @staticmethod
    def _hash_bucket_and_sign(token: str, dims: int) -> tuple[int, float]:
        digest = hashlib.blake2b(token.encode("utf-8"), digest_size=8).digest()
        val = struct.unpack("<Q", digest)[0]
        bucket = val % dims
        sign = 1.0 if ((val >> 63) & 1) == 0 else -1.0
        return bucket, sign

    def embed_texts(self, texts: Sequence[str]) -> np.ndarray:
        if not texts:
            return np.zeros((0, self._dimensions), dtype=np.float32)

        mat = np.zeros((len(texts), self._dimensions), dtype=np.float32)
        for row_idx, raw in enumerate(texts):
            toks = self._tokens(str(raw))
            counts = Counter(toks)
            total = max(1, len(toks))
            for tok, cnt in counts.items():
                bucket, sign = self._hash_bucket_and_sign(tok, self._dimensions)
                # Sublinear TF + length balance keeps frequent stopwords from dominating.
                tf = 1.0 + math.log(cnt)
                idf_proxy = 1.0 + (0.25 if "_" in tok else 0.0)
                mat[row_idx, bucket] += sign * (tf * idf_proxy) / math.sqrt(total)

        norms = np.linalg.norm(mat, axis=1, keepdims=True)
        norms[norms == 0.0] = 1.0
        return (mat / norms).astype(np.float32)


class OpenAICompatibleEmbeddingProvider(EmbeddingProvider):
    """Provider-independent OpenAI SDK adapter configured via dedicated `EMBEDDING_*` vars."""

    def __init__(
        self,
        *,
        api_key: str,
        base_url: str,
        model: str,
        dimensions: int | None = None,
        timeout_s: float = 30.0,
        client: Any | None = None,
    ) -> None:
        self._api_key = api_key
        self._base_url = base_url
        self._model = model
        self._dimensions = dimensions
        self._timeout_s = timeout_s
        self._provider_name = config.infer_provider_name(base_url).lower().replace(" ", "_")
        self._client = client

    def _get_client(self) -> Any:
        if self._client is None:
            self._client = OpenAI(
                api_key=self._api_key,
                base_url=self._base_url,
                timeout=self._timeout_s,
            )
        return self._client

    def space(self) -> EmbeddingSpace:
        dims = int(self._dimensions) if self._dimensions else 1536
        return EmbeddingSpace(
            provider=self._provider_name,
            model=self._model,
            dimensions=dims,
            vector_kind="dense_neural",
        )

    def embed_texts(self, texts: Sequence[str]) -> np.ndarray:
        if not texts:
            dims = int(self._dimensions) if self._dimensions else 1536
            return np.zeros((0, dims), dtype=np.float32)

        client = self._get_client()
        kwargs: dict[str, Any] = {
            "model": self._model,
            "input": [str(t) for t in texts],
        }
        if self._dimensions is not None:
            kwargs["dimensions"] = int(self._dimensions)

        try:
            resp = client.embeddings.create(**kwargs)
            rows = [list(item.embedding) for item in resp.data]
        except (AuthenticationError, BadRequestError, APITimeoutError, RateLimitError, APIConnectionError, APIError, Exception) as exc:
            raise EmbeddingError(
                "Embedding API request failed. Verify EMBEDDING_* settings or switch to offline lexical retrieval.",
                detail=config.redact_secret(str(exc), api_key=self._api_key),
            ) from exc

        if not rows:
            raise EmbeddingError("Embedding endpoint returned zero vectors.")

        arr = np.asarray(rows, dtype=np.float32)
        if self._dimensions is None:
            self._dimensions = int(arr.shape[1])
        norms = np.linalg.norm(arr, axis=1, keepdims=True)
        norms[norms == 0.0] = 1.0
        return (arr / norms).astype(np.float32)


def get_active_embedding_provider(
    *,
    force_offline: bool = False,
    client: Any | None = None,
) -> EmbeddingProvider:
    """Return configured online embedding adapter ONLY when explicitly configured, else offline TF-IDF."""
    cfg = config.get_embedding_config()
    if not force_offline and (client is not None or config.has_live_embeddings()):
        if not cfg.get("model"):
            cfg["model"] = "text-embedding-3-small"
        if not cfg.get("api_key") and client is None:
            return OfflineHashedTfidfEmbeddingProvider(dimensions=int(cfg["offline_dimensions"]))
        return OpenAICompatibleEmbeddingProvider(
            api_key=str(cfg.get("api_key") or "fake-test-key"),
            base_url=str(cfg.get("base_url") or "https://api.openai.com/v1"),
            model=str(cfg["model"]),
            dimensions=cfg.get("dimensions"),
            timeout_s=float(cfg.get("timeout_s") or 30.0),
            client=client,
        )
    return OfflineHashedTfidfEmbeddingProvider(dimensions=int(cfg["offline_dimensions"]))

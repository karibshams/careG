from __future__ import annotations

import hashlib
import math
import os
import re

import httpx


class EmbeddingService:
    """Generates dense vector embeddings via OpenAI API or deterministic local hashing."""

    def __init__(self, dim: int | None = None, provider: str | None = None) -> None:
        self.dim = dim or int(os.getenv("EMBEDDING_DIM", "384"))
        self.provider = (provider or os.getenv("EMBEDDING_PROVIDER", "local-hash")).strip().lower()
        self.api_key = os.getenv("LLM_API_KEY", "").strip()
        self.model = os.getenv("EMBEDDING_MODEL", "text-embedding-3-small").strip()

    def _local_hash_embedding(self, text: str) -> list[float]:
        vec = [0.0] * self.dim
        tokens = re.findall(r"[a-z0-9]+", (text or "").lower())
        if not tokens:
            return vec

        features: list[str] = list(tokens)
        for tok in tokens:
            if len(tok) >= 3:
                features.extend(tok[i : i + 3] for i in range(len(tok) - 2))

        for feat in features:
            digest = hashlib.sha256(feat.encode("utf-8")).digest()
            idx = int.from_bytes(digest[:4], "little") % self.dim
            sign = 1.0 if (digest[4] & 1) == 0 else -1.0
            vec[idx] += sign

        norm = math.sqrt(sum(v * v for v in vec))
        if norm > 0:
            vec = [round(v / norm, 6) for v in vec]
        return vec

    def generate(self, text: str) -> list[float]:
        """Generate a dense embedding vector for semantic search."""
        if self.provider == "openai" and self.api_key and text.strip():
            try:
                with httpx.Client(timeout=20.0) as client:
                    resp = client.post(
                        "https://api.openai.com/v1/embeddings",
                        headers={"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"},
                        json={"model": self.model, "input": text[:8000], "dimensions": self.dim},
                    )
                    resp.raise_for_status()
                    return resp.json()["data"][0]["embedding"]
            except Exception:
                pass
        return self._local_hash_embedding(text)

    @staticmethod
    def cosine_similarity(vec_a: list[float], vec_b: list[float]) -> float:
        """Compute cosine similarity between two embedding vectors."""
        if not vec_a or not vec_b or len(vec_a) != len(vec_b):
            return 0.0
        dot = sum(a * b for a, b in zip(vec_a, vec_b))
        norm_a = math.sqrt(sum(a * a for a in vec_a))
        norm_b = math.sqrt(sum(b * b for b in vec_b))
        if norm_a == 0.0 or norm_b == 0.0:
            return 0.0
        return dot / (norm_a * norm_b)

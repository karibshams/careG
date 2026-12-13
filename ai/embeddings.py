from __future__ import annotations

import hashlib
import math
import os
import re

import httpx

_MODEL_CACHE: dict[str, object] = {}


class EmbeddingService:
    """Generates 384-d embeddings via fastembed (default), sentence-transformers, OpenAI, or labelled local-hash fallback."""

    def __init__(self, dim: int | None = None, provider: str | None = None) -> None:
        self.dim = dim or int(os.getenv("EMBEDDING_DIM", "384"))
        self.provider = (provider or os.getenv("EMBEDDING_PROVIDER", "fastembed")).strip().lower()
        self.api_key = os.getenv("LLM_API_KEY", "").strip()
        default_models = {
            "fastembed": "BAAI/bge-small-en-v1.5",
            "sentence-transformers": "all-MiniLM-L6-v2",
            "openai": "text-embedding-3-small",
            "local-hash": "local-hash",
        }
        self.model = os.getenv("EMBEDDING_MODEL", "").strip() or default_models.get(self.provider, "BAAI/bge-small-en-v1.5")

    @classmethod
    def _get_fastembed_model(cls, model_name: str):
        key = f"fastembed:{model_name}"
        if key not in _MODEL_CACHE:
            from fastembed import TextEmbedding

            cache_dir = os.getenv("FASTEMBED_CACHE_PATH", "").strip() or None
            kwargs = {"cache_dir": cache_dir} if cache_dir else {}
            _MODEL_CACHE[key] = TextEmbedding(model_name=model_name, **kwargs)
        return _MODEL_CACHE[key]

    @classmethod
    def _get_sentence_transformer(cls, model_name: str):
        key = f"st:{model_name}"
        if key not in _MODEL_CACHE:
            from sentence_transformers import SentenceTransformer

            _MODEL_CACHE[key] = SentenceTransformer(model_name)
        return _MODEL_CACHE[key]

    def _local_hash_embedding(self, text: str) -> list[float]:
        """Labelled test-only deterministic fallback embedding."""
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
        clean_text = (text or "").strip()
        if not clean_text:
            return [0.0] * self.dim

        if self.provider == "local-hash":
            return self._local_hash_embedding(clean_text)

        if self.provider == "fastembed":
            model = self._get_fastembed_model(self.model)
            vec = next(model.embed([clean_text[:4000]]))
            return [round(float(x), 6) for x in vec.tolist()]

        if self.provider == "sentence-transformers":
            model = self._get_sentence_transformer(self.model)
            vec = model.encode(clean_text[:4000], normalize_embeddings=True)
            return [round(float(x), 6) for x in vec.tolist()]

        if self.provider == "openai" and self.api_key:
            with httpx.Client(timeout=20.0) as client:
                resp = client.post(
                    "https://api.openai.com/v1/embeddings",
                    headers={"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"},
                    json={"model": self.model, "input": clean_text[:8000], "dimensions": self.dim},
                )
                resp.raise_for_status()
                return resp.json()["data"][0]["embedding"]

        raise ValueError(f"Unsupported EMBEDDING_PROVIDER: {self.provider}")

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

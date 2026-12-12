from __future__ import annotations

import json
import os
import re
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any

import httpx


@dataclass
class LLMConfig:
    provider: str
    model: str
    api_key: str
    base_url: str

    @classmethod
    def from_env(cls) -> "LLMConfig":
        provider = os.getenv("LLM_PROVIDER", "groq").strip().lower()
        defaults = {
            "groq": ("llama-3.1-8b-instant", "https://api.groq.com/openai/v1"),
            "openai": ("gpt-4o-mini", "https://api.openai.com/v1"),
            "anthropic": ("claude-3-5-haiku-latest", "https://api.anthropic.com/v1"),
        }
        default_model, default_url = defaults.get(provider, defaults["groq"])
        return cls(
            provider=provider,
            model=os.getenv("LLM_MODEL", "").strip() or default_model,
            api_key=os.getenv("LLM_API_KEY", "").strip(),
            base_url=(os.getenv("LLM_BASE_URL", "").strip() or default_url).rstrip("/"),
        )


def _parse_json_response(content: str) -> dict[str, Any]:
    cleaned = content.strip()
    fence = re.search(r"```(?:json)?\s*([\s\S]*?)```", cleaned)
    if fence:
        cleaned = fence.group(1).strip()
    return json.loads(cleaned)


class BaseLLMProvider(ABC):
    def __init__(self, config: LLMConfig) -> None:
        self.config = config

    @abstractmethod
    def extract_json(self, system_prompt: str, user_prompt: str) -> dict[str, Any]:
        """Send prompts to the configured LLM and parse a JSON object response."""


class OpenAICompatibleProvider(BaseLLMProvider):
    """Shared adapter for OpenAI and Groq OpenAI-compatible chat completions."""

    def extract_json(self, system_prompt: str, user_prompt: str) -> dict[str, Any]:
        url = f"{self.config.base_url}/chat/completions"
        headers = {
            "Authorization": f"Bearer {self.config.api_key}",
            "Content-Type": "application/json",
        }
        payload = {
            "model": self.config.model,
            "temperature": 0.0,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }
        with httpx.Client(timeout=45.0) as client:
            resp = client.post(url, headers=headers, json=payload)
            resp.raise_for_status()
            data = resp.json()
        text = data["choices"][0]["message"]["content"]
        return _parse_json_response(text)


class AnthropicProvider(BaseLLMProvider):
    """Adapter for Anthropic Claude Messages API."""

    def extract_json(self, system_prompt: str, user_prompt: str) -> dict[str, Any]:
        url = f"{self.config.base_url}/messages"
        headers = {
            "x-api-key": self.config.api_key,
            "anthropic-version": "2023-06-01",
            "Content-Type": "application/json",
        }
        payload = {
            "model": self.config.model,
            "max_tokens": 1500,
            "temperature": 0.0,
            "system": system_prompt,
            "messages": [{"role": "user", "content": user_prompt}],
        }
        with httpx.Client(timeout=45.0) as client:
            resp = client.post(url, headers=headers, json=payload)
            resp.raise_for_status()
            data = resp.json()
        text = data["content"][0]["text"]
        return _parse_json_response(text)


def get_llm_provider(config: LLMConfig | None = None) -> BaseLLMProvider | None:
    """Return the configured LLM provider adapter, or None if no API key is set."""
    cfg = config or LLMConfig.from_env()
    if not cfg.api_key:
        return None
    if cfg.provider in {"groq", "openai"}:
        return OpenAICompatibleProvider(cfg)
    if cfg.provider == "anthropic":
        return AnthropicProvider(cfg)
    raise ValueError(f"Unsupported LLM_PROVIDER: {cfg.provider}")

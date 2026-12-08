"""NVIDIA NIM chat client.

NVIDIA's API is OpenAI-compatible, so the SDK is the transport and nothing here
speaks HTTP. The model and endpoint are environment variables because the key
decides which models are available.
"""

from __future__ import annotations

import os
from functools import lru_cache

from dotenv import load_dotenv
from openai import OpenAI

# Loaded once, before anything reads os.environ.
load_dotenv()

BASE_URL = os.environ.get("LLM_BASE_URL", "https://integrate.api.nvidia.com/v1")
MODEL = os.environ.get("LLM_MODEL", "nvidia/nemotron-3.5-bolt-e4b")
# The stepfun judge takes ~60s per call even for a one-word reply; 90s timed out a
# third of a run.
TIMEOUT_S = float(os.environ.get("LLM_TIMEOUT_S", "240"))


@lru_cache(maxsize=1)
def client() -> OpenAI:
    key = os.environ.get("NVIDIA_API_KEY")
    if not key:
        raise RuntimeError(
            "NVIDIA_API_KEY is not set. Copy .env.example to .env and paste your key."
        )
    return OpenAI(base_url=BASE_URL, api_key=key, timeout=TIMEOUT_S)


def chat(
    messages: list[dict],
    temperature: float = 0.0,
    max_tokens: int = 700,
    model: str | None = None,
) -> tuple[str, dict]:
    """Return (text, usage). Usage is what the grader and the cost metric need."""
    response = client().chat.completions.create(
        model=model or MODEL,
        messages=messages,
        temperature=temperature,
        max_tokens=max_tokens,
    )
    usage = response.usage
    return response.choices[0].message.content or "", {
        "prompt_tokens": getattr(usage, "prompt_tokens", 0),
        "completion_tokens": getattr(usage, "completion_tokens", 0),
    }

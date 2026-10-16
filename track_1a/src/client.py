"""Thin OpenAI-compatible client for Apertus.

Configuration comes from the environment variables required by the
HackApertus template:

    LLM_NAME      model name   (default: swiss-ai/Apertus-v1.5-8B)
    LLM_BASE_URL  endpoint URL (default: https://api.inference.cscs.ch/v1)
    LLM_API_KEY   API key      (required, never hard-coded)
"""
from __future__ import annotations

import os
import time

DEFAULT_MODEL = "swiss-ai/Apertus-v1.5-8B"
DEFAULT_BASE_URL = "https://api.inference.cscs.ch/v1"


class ApertusClient:
    """Sends chat requests with a fixed temperature and a per-call seed."""

    def __init__(self, temperature: float, retries: int = 4, timeout: float = 120.0):
        from openai import OpenAI  # imported lazily so tests run without the package

        self.model = os.environ.get("LLM_NAME") or DEFAULT_MODEL
        self.base_url = os.environ.get("LLM_BASE_URL") or DEFAULT_BASE_URL
        api_key = os.environ.get("LLM_API_KEY")
        if not api_key:
            raise SystemExit(
                "LLM_API_KEY is not set. Set it before running:\n"
                "  macOS/Linux:        export LLM_API_KEY=<your key>\n"
                "  Windows PowerShell: $env:LLM_API_KEY=\"<your key>\""
            )
        self.temperature = temperature
        self.retries = retries
        self.use_seed = True
        self._client = OpenAI(base_url=self.base_url, api_key=api_key, timeout=timeout)

    def chat(self, messages: list[dict], seed: int, max_tokens: int,
             temperature: float | None = None) -> str:
        from openai import BadRequestError

        last_error: Exception | None = None
        for attempt in range(self.retries):
            kwargs = dict(
                model=self.model,
                messages=messages,
                temperature=self.temperature if temperature is None else temperature,
                max_tokens=max_tokens,
            )
            if self.use_seed:
                kwargs["seed"] = seed
            try:
                response = self._client.chat.completions.create(**kwargs)
                return (response.choices[0].message.content or "").strip()
            except BadRequestError as error:
                # Some deployments reject the seed parameter; fall back once.
                if self.use_seed and "seed" in str(error).lower():
                    self.use_seed = False
                    continue
                raise
            except Exception as error:  # network errors, rate limits, timeouts
                last_error = error
                time.sleep(min(2 ** attempt, 20))
        raise RuntimeError(f"API call failed after {self.retries} attempts: {last_error}")

"""Anthropic Messages API client using stdlib urllib only."""
from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from typing import Any, Optional

from .config import (
    ANTHROPIC_API_BASE,
    ANTHROPIC_API_KEY,
    ANTHROPIC_API_VERSION,
    DERIVE_MODEL,
    LLM_MAX_RETRIES,
    LLM_TIMEOUT,
)


def call_messages(
    messages: list[dict],
    *,
    model: Optional[str] = None,
    system: Optional[str] = None,
    max_tokens: int = 8192,
) -> str:
    """Call the Anthropic Messages API. Returns the assistant text content."""
    api_key = ANTHROPIC_API_KEY
    if not api_key:
        raise RuntimeError(
            "ANTHROPIC_API_KEY is not set. Export it before running specgate."
        )
    if model is None:
        model = DERIVE_MODEL

    url = f"{ANTHROPIC_API_BASE}/v1/messages"
    payload: dict[str, Any] = {
        "model": model,
        "max_tokens": max_tokens,
        "messages": messages,
    }
    if system:
        payload["system"] = system

    body = json.dumps(payload).encode()
    headers = {
        "Content-Type": "application/json",
        "x-api-key": api_key,
        "anthropic-version": ANTHROPIC_API_VERSION,
    }

    last_error: Optional[Exception] = None
    for attempt in range(LLM_MAX_RETRIES):
        try:
            req = urllib.request.Request(url, data=body, headers=headers, method="POST")
            with urllib.request.urlopen(req, timeout=LLM_TIMEOUT) as resp:
                data = json.loads(resp.read().decode())
                return data["content"][0]["text"]
        except urllib.error.HTTPError as exc:
            last_error = exc
            if exc.code in (429, 529):
                time.sleep(2**attempt)
            elif exc.code >= 500:
                time.sleep(2**attempt)
            else:
                body_text = exc.read().decode(errors="replace")
                raise RuntimeError(f"Anthropic API error {exc.code}: {body_text}") from exc
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            last_error = exc
            time.sleep(2**attempt)

    raise RuntimeError(
        f"LLM call failed after {LLM_MAX_RETRIES} attempts: {last_error}"
    )

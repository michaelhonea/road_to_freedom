"""One place that talks to the AI provider.

Uses Anthropic directly when ANTHROPIC_API_KEY is set (preferred), otherwise OpenRouter.
"""
import logging

import httpx

from ..config import settings

log = logging.getLogger(__name__)

ANTHROPIC_URL = "https://api.anthropic.com/v1/messages"


class LLMError(Exception):
    """Provider failed; .status is the HTTP status (0 = network) and .detail the provider's reason."""

    def __init__(self, status: int, detail: str):
        super().__init__(f"{status}: {detail}")
        self.status = status
        self.detail = detail


def provider() -> str:
    if settings.anthropic_api_key:
        return "anthropic"
    if settings.openrouter_api_key:
        return "openrouter"
    return ""


def model_name() -> str:
    return settings.anthropic_model if provider() == "anthropic" else settings.openrouter_model


def configured() -> bool:
    return bool(provider())


def complete(system: str, user: str, max_tokens: int = 500, timeout: int = 30) -> str:
    which = provider()
    if not which:
        raise LLMError(0, "No AI key is set.")
    try:
        if which == "anthropic":
            resp = httpx.post(
                ANTHROPIC_URL,
                headers={"x-api-key": settings.anthropic_api_key, "anthropic-version": "2023-06-01"},
                json={"model": settings.anthropic_model, "max_tokens": max_tokens, "system": system,
                      "messages": [{"role": "user", "content": user}]},
                timeout=timeout,
            )
        else:
            resp = httpx.post(
                f"{settings.openrouter_base_url.rstrip('/')}/chat/completions",
                headers={"Authorization": f"Bearer {settings.openrouter_api_key}"},
                json={"model": settings.openrouter_model, "max_tokens": max_tokens,
                      "messages": [{"role": "system", "content": system},
                                   {"role": "user", "content": user}]},
                timeout=timeout,
            )
    except httpx.HTTPError as exc:
        raise LLMError(0, f"Could not reach {which}: {type(exc).__name__}") from exc
    if resp.status_code >= 400:
        log.error("%s %s for model %s: %s", which, resp.status_code, model_name(), resp.text[:500])
        raise LLMError(resp.status_code, resp.text[:300])
    data = resp.json()
    if which == "anthropic":
        return "".join(b.get("text", "") for b in data.get("content", []) if b.get("type") == "text").strip()
    return (data["choices"][0]["message"].get("content") or "").strip()

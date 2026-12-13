"""LLM client factory (Google Gemini, free tier).

The agent uses one chat model for everything: deciding whether a request is
clear, planning searches, extracting skills, and producing the structured
brief. Keeping the model behind a small factory means we can swap the model or
temperature in one place (and inject fakes in tests).
"""

from __future__ import annotations

from typing import Any

from langchain_core.messages import BaseMessage
from langchain_google_genai import ChatGoogleGenerativeAI

from talent_scout.settings import get_settings


def get_llm(
    *, model: str | None = None, temperature: float | None = None
) -> ChatGoogleGenerativeAI:
    """Build a Gemini chat model, or fail loudly if the key is missing.

    ``temperature`` is only forwarded when explicitly set, because some Gemini
    models (e.g. ``gemini-3.5-flash-lite``) use fixed sampling defaults and warn
    if it is provided.
    """
    settings = get_settings()
    if not settings.google_api_key:
        raise RuntimeError(
            "GOOGLE_API_KEY is missing. Add it to .env to use the LLM."
        )

    kwargs: dict[str, Any] = {
        "model": model or settings.gemini_model,
        "google_api_key": settings.google_api_key,
    }
    if temperature is not None:
        kwargs["temperature"] = temperature
    return ChatGoogleGenerativeAI(**kwargs)


def message_text(message: BaseMessage | Any) -> str:
    """Flatten a model message's content into plain text.

    Gemini 3.x returns content as a list of typed blocks (for example
    ``{"type": "text", "text": "ready"}``) instead of a bare string.
    """
    content = getattr(message, "content", message)
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for block in content:
            if isinstance(block, str):
                parts.append(block)
            elif isinstance(block, dict) and block.get("type") == "text":
                parts.append(str(block.get("text", "")))
        return "".join(parts)
    return str(content)

"""LLM client factory with provider selection and a real fallback path.

Gemini is the default provider; Groq is available as a second provider and, by
default, as the automatic fallback when a structured call fails (rate limit,
timeout, or malformed output). Keeping models behind a small factory means
providers can be swapped in one place and fakes can be injected in tests.
"""

from __future__ import annotations

from typing import Any, Literal, TypeVar

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import BaseMessage
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_groq import ChatGroq
from pydantic import BaseModel

from talent_scout.settings import get_settings

Provider = Literal["gemini", "groq"]

SchemaT = TypeVar("SchemaT", bound=BaseModel)

# Sentinel: ``_AUTO`` means "use the configured fallback provider".
_AUTO: Any = object()


def get_llm(
    *,
    provider: str | None = None,
    model: str | None = None,
    temperature: float | None = None,
) -> BaseChatModel:
    """Build a chat model for ``provider`` (default: settings.llm_provider).

    ``temperature`` is only forwarded when explicitly set, because some Gemini
    models (e.g. ``gemini-3.5-flash-lite``) use fixed sampling defaults and warn
    if it is provided.
    """
    settings = get_settings()
    chosen = (provider or settings.llm_provider or "gemini").strip().lower()

    if chosen == "groq":
        if not settings.groq_api_key:
            raise RuntimeError(
                "GROQ_API_KEY is missing. Add it to .env to use Groq."
            )
        kwargs: dict[str, Any] = {
            "model": model or settings.groq_model,
            "api_key": settings.groq_api_key,
        }
        if temperature is not None:
            kwargs["temperature"] = temperature
        return ChatGroq(**kwargs)

    if chosen == "gemini":
        if not settings.google_api_key:
            raise RuntimeError(
                "GOOGLE_API_KEY is missing. Add it to .env to use the LLM."
            )
        kwargs = {
            "model": model or settings.gemini_model,
            "google_api_key": settings.google_api_key,
        }
        if temperature is not None:
            kwargs["temperature"] = temperature
        return ChatGoogleGenerativeAI(**kwargs)

    raise ValueError(
        f"Unknown LLM provider {chosen!r}; expected 'gemini' or 'groq'."
    )


def get_fallback_llm(*, temperature: float | None = None) -> BaseChatModel | None:
    """Return the other configured provider, or ``None`` if it is unavailable.

    Gemini falls back to Groq and vice versa, so whichever key is present can
    keep the run alive.
    """
    settings = get_settings()
    primary = (settings.llm_provider or "gemini").strip().lower()

    if primary == "groq":
        if settings.google_api_key:
            return get_llm(provider="gemini", temperature=temperature)
        return None

    if settings.groq_api_key:
        return get_llm(provider="groq", temperature=temperature)
    return None


def _invoke_structured(model: BaseChatModel, schema: type[SchemaT], messages: list):
    result = model.with_structured_output(schema).invoke(messages)
    if result is None:
        raise ValueError("the model returned no structured output")
    return result


def structured_call(
    schema: type[SchemaT],
    messages: list,
    *,
    llm: BaseChatModel | None = None,
    fallback_llm: BaseChatModel | None | Any = _AUTO,
) -> SchemaT:
    """Run a structured-output call, retrying on a fallback provider if needed.

    When ``llm`` is supplied (for example by tests) it is used alone unless an
    explicit ``fallback_llm`` is also passed. With no ``llm`` the primary comes
    from settings and the fallback is resolved automatically.
    """
    if llm is not None:
        primary = llm
        fallback = None if fallback_llm is _AUTO else fallback_llm
    else:
        primary = get_llm()
        fallback = get_fallback_llm() if fallback_llm is _AUTO else fallback_llm

    try:
        return _invoke_structured(primary, schema, messages)
    except Exception as primary_exc:
        if fallback is None:
            raise
        try:
            return _invoke_structured(fallback, schema, messages)
        except Exception as fallback_exc:
            raise RuntimeError(
                "Structured call failed on both providers "
                f"(primary: {primary_exc!r}; fallback: {fallback_exc!r})"
            ) from fallback_exc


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

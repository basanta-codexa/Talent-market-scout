"""Offline tests for the LLM factory, fallback and message flattening (no network)."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from langchain_core.messages import AIMessage
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_groq import ChatGroq
from pydantic import BaseModel

from talent_scout import llm


class _Out(BaseModel):
    value: str


def _settings(**overrides):
    base = {
        "llm_provider": "gemini",
        "google_api_key": "fake-key",
        "gemini_model": "gemini-3.5-flash-lite",
        "groq_api_key": "fake-groq-key",
        "groq_model": "openai/gpt-oss-120b",
    }
    base.update(overrides)
    return SimpleNamespace(**base)


class _Structured:
    def __init__(self, result=None, error=None):
        self.result = result
        self.error = error

    def invoke(self, _messages):
        if self.error is not None:
            raise self.error
        return self.result


class _FakeModel:
    def __init__(self, result=None, error=None):
        self._structured = _Structured(result=result, error=error)

    def with_structured_output(self, _schema):
        return self._structured


def test_get_llm_requires_api_key(monkeypatch):
    monkeypatch.setattr(llm, "get_settings", lambda: _settings(google_api_key=None))
    with pytest.raises(RuntimeError):
        llm.get_llm()


def test_get_llm_builds_gemini_model(monkeypatch):
    monkeypatch.setattr(llm, "get_settings", lambda: _settings())
    model = llm.get_llm()

    assert isinstance(model, ChatGoogleGenerativeAI)
    assert getattr(model, "model", None) == "gemini-3.5-flash-lite"


def test_get_llm_builds_groq_model(monkeypatch):
    monkeypatch.setattr(llm, "get_settings", lambda: _settings())
    model = llm.get_llm(provider="groq")

    assert isinstance(model, ChatGroq)
    assert getattr(model, "model_name", None) == "openai/gpt-oss-120b"


def test_get_llm_uses_configured_provider(monkeypatch):
    monkeypatch.setattr(
        llm, "get_settings", lambda: _settings(llm_provider="groq")
    )
    assert isinstance(llm.get_llm(), ChatGroq)


def test_get_llm_groq_requires_api_key(monkeypatch):
    monkeypatch.setattr(llm, "get_settings", lambda: _settings(groq_api_key=None))
    with pytest.raises(RuntimeError):
        llm.get_llm(provider="groq")


def test_get_llm_rejects_unknown_provider(monkeypatch):
    monkeypatch.setattr(llm, "get_settings", lambda: _settings())
    with pytest.raises(ValueError):
        llm.get_llm(provider="openai")


def test_fallback_is_groq_when_gemini_is_primary(monkeypatch):
    monkeypatch.setattr(llm, "get_settings", lambda: _settings())
    assert isinstance(llm.get_fallback_llm(), ChatGroq)


def test_no_fallback_without_the_other_key(monkeypatch):
    monkeypatch.setattr(llm, "get_settings", lambda: _settings(groq_api_key=None))
    assert llm.get_fallback_llm() is None


def test_structured_call_uses_supplied_model_only():
    expected = _Out(value="primary")
    result = llm.structured_call(
        _Out, [], llm=_FakeModel(result=expected)
    )
    assert result is expected


def test_structured_call_honours_explicit_fallback_with_supplied_model():
    fallback = _Out(value="fallback")
    result = llm.structured_call(
        _Out,
        [],
        llm=_FakeModel(error=RuntimeError("boom")),
        fallback_llm=_FakeModel(result=fallback),
    )
    assert result is fallback


def test_structured_call_falls_back_automatically(monkeypatch):
    fallback = _Out(value="fallback")
    monkeypatch.setattr(llm, "get_llm", lambda: _FakeModel(error=RuntimeError("boom")))
    monkeypatch.setattr(
        llm, "get_fallback_llm", lambda temperature=None: _FakeModel(result=fallback)
    )

    assert llm.structured_call(_Out, []) is fallback


def test_structured_call_treats_empty_output_as_failure(monkeypatch):
    fallback = _Out(value="fallback")
    monkeypatch.setattr(llm, "get_llm", lambda: _FakeModel(result=None))
    monkeypatch.setattr(
        llm, "get_fallback_llm", lambda temperature=None: _FakeModel(result=fallback)
    )

    assert llm.structured_call(_Out, []) is fallback


def test_structured_call_raises_when_no_fallback(monkeypatch):
    monkeypatch.setattr(
        llm, "get_llm", lambda: _FakeModel(error=RuntimeError("primary down"))
    )
    monkeypatch.setattr(llm, "get_fallback_llm", lambda temperature=None: None)

    with pytest.raises(RuntimeError, match="primary down"):
        llm.structured_call(_Out, [])


def test_structured_call_reports_both_failures(monkeypatch):
    monkeypatch.setattr(
        llm, "get_llm", lambda: _FakeModel(error=RuntimeError("primary down"))
    )
    monkeypatch.setattr(
        llm,
        "get_fallback_llm",
        lambda temperature=None: _FakeModel(error=RuntimeError("fallback down")),
    )

    with pytest.raises(RuntimeError, match="both providers"):
        llm.structured_call(_Out, [])


def test_message_text_handles_string_content():
    message = AIMessage(content="hello")
    assert llm.message_text(message) == "hello"


def test_message_text_flattens_typed_blocks():
    message = AIMessage(
        content=[
            {"type": "text", "text": "a"},
            {"type": "text", "text": "b"},
        ]
    )
    assert llm.message_text(message) == "ab"

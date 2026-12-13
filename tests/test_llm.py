"""Offline tests for the LLM factory and message flattening (no network)."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from langchain_core.messages import AIMessage
from langchain_google_genai import ChatGoogleGenerativeAI

from talent_scout import llm


def _settings(**overrides):
    base = {"google_api_key": "fake-key", "gemini_model": "gemini-3.5-flash-lite"}
    base.update(overrides)
    return SimpleNamespace(**base)


def test_get_llm_requires_api_key(monkeypatch):
    monkeypatch.setattr(llm, "get_settings", lambda: _settings(google_api_key=None))
    with pytest.raises(RuntimeError):
        llm.get_llm()


def test_get_llm_builds_gemini_model(monkeypatch):
    monkeypatch.setattr(llm, "get_settings", lambda: _settings())
    model = llm.get_llm()

    assert isinstance(model, ChatGoogleGenerativeAI)
    assert getattr(model, "model", None) == "gemini-3.5-flash-lite"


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

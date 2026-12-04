"""
Tests for src/llm.py with the Gemini client mocked (no network).
"""

import pytest
from google import genai

import llm

# Captured at import time, before the autouse no_network fixture replaces it
real_generate_json = llm.generate_json


class FakeResponse:
    def __init__(self, text):
        self.text = text


def fake_client(monkeypatch, text=None, error=None):
    """
    Replaces genai.Client; returns a dict that records what was sent
    """
    sent = {}

    class Models:
        def generate_content(self, model, contents, config):
            sent.update(model=model, contents=contents, config=config)
            if error is not None:
                raise error
            return FakeResponse(text)

    class Client:
        def __init__(self, api_key):
            sent["api_key"] = api_key
            self.models = Models()

    monkeypatch.setattr(genai, "Client", Client)
    return sent


SCHEMA = {"type": "OBJECT", "properties": {"x": {"type": "STRING"}}}


def test_returns_parsed_json_and_sends_json_config(monkeypatch):
    sent = fake_client(monkeypatch, text='{"x": "hi"}')

    assert real_generate_json("prompt", SCHEMA, system="sys", timeout=7) == {"x": "hi"}
    config = sent["config"]
    assert sent["model"] == "fake-model"  # LLM_MODEL from conftest
    assert config.response_mime_type == "application/json"
    assert config.response_schema is not None
    assert config.system_instruction == "sys"
    assert config.http_options.timeout == 7000


def test_default_model_when_not_configured(monkeypatch):
    monkeypatch.delenv("LLM_MODEL")
    sent = fake_client(monkeypatch, text="[]")
    assert real_generate_json("p", SCHEMA) == []
    assert sent["model"] == llm.DEFAULT_MODEL
    assert sent["config"].http_options.timeout == llm.DEFAULT_TIMEOUT * 1000


def test_missing_key_raises(monkeypatch):
    monkeypatch.delenv("LLM_API_KEY")
    with pytest.raises(llm.LLMError):
        real_generate_json("p", SCHEMA)


@pytest.mark.parametrize("text", ["not json", "", None, '"just a string"'])
def test_bad_answers_raise_retryable_error(monkeypatch, text):
    fake_client(monkeypatch, text=text)
    with pytest.raises(llm.LLMError) as info:
        real_generate_json("p", SCHEMA)
    assert info.value.retryable is True


def test_api_errors_raise_non_retryable_error_without_details(monkeypatch):
    fake_client(monkeypatch, error=TimeoutError("fake-test-key leaked?"))
    with pytest.raises(llm.LLMError) as info:
        real_generate_json("p", SCHEMA)
    assert info.value.retryable is False
    assert "fake-test-key" not in str(info.value)
    assert "TimeoutError" in str(info.value)

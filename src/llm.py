"""
Small wrapper around the LLM provider (Google Gemini).  Owner: Ziyu

Every Gemini-specific line of code lives in this file, so the provider can be
swapped later without touching the routes. The rest of the app only uses:

    generate_json(prompt, schema, system=None, timeout=None) -> dict | list
    LLMError

Settings (read from the environment / .env):
  LLM_API_KEY   the Gemini API key (required; never logged or returned)
  LLM_MODEL     optional model name, default DEFAULT_MODEL below
"""

import json
import os

DEFAULT_MODEL = "gemini-3.5-flash-lite"
DEFAULT_TIMEOUT = 20  # seconds


class LLMError(Exception):
    """
    Raised for any LLM failure: missing key, network error, timeout, API error,
    empty or non-JSON answer. `retryable` is True when asking again could help
    (e.g. the model returned broken JSON), False for things like timeouts.
    """

    def __init__(self, message, retryable=False):
        super().__init__(message)
        self.retryable = retryable


# ---------- helper functions ----------


def model_name():
    """
    The model to call: LLM_MODEL if set, otherwise the default
    """
    return os.environ.get("LLM_MODEL") or DEFAULT_MODEL


def _config(schema, system, timeout):
    """
    Builds the Gemini request config: JSON output that follows `schema`,
    a request timeout, no automatic retries (the caller decides) and, on
    Gemini 3 models, a low thinking level to keep answers fast and cheap.
    """
    from google.genai import types

    options = {
        "response_mime_type": "application/json",
        "response_schema": schema,
        "temperature": 0.8,
        "http_options": types.HttpOptions(
            timeout=int(timeout * 1000),  # milliseconds
            retry_options=types.HttpRetryOptions(attempts=1),
        ),
    }
    if system:
        options["system_instruction"] = system
    if model_name().startswith("gemini-3"):
        options["thinking_config"] = types.ThinkingConfig(thinking_level="low")
    return types.GenerateContentConfig(**options)


# ---------- public function ----------


def generate_json(prompt, schema, system=None, timeout=None):
    """
    Sends `prompt` to the model and returns its answer parsed from JSON
    (a dict or a list). `schema` is the response schema (OpenAPI-style dict,
    e.g. {"type": "OBJECT", "properties": {...}}). `system` is an optional
    system instruction. Raises LLMError for every kind of failure.
    """
    api_key = os.environ.get("LLM_API_KEY")
    if not api_key:
        raise LLMError("LLM_API_KEY is not set")
    timeout = DEFAULT_TIMEOUT if timeout is None else timeout

    try:
        from google import genai

        client = genai.Client(api_key=api_key)
        response = client.models.generate_content(
            model=model_name(),
            contents=prompt,
            config=_config(schema, system, timeout),
        )
        text = response.text
    except Exception as error:  # network, timeout, API and SDK errors
        # Only the error type is kept, so no request details (or the key) leak
        raise LLMError("LLM request failed (%s)" % type(error).__name__) from None

    if not text:
        raise LLMError("LLM returned an empty answer", retryable=True)
    try:
        data = json.loads(text)
    except ValueError:
        raise LLMError("LLM returned invalid JSON", retryable=True) from None
    if not isinstance(data, (dict, list)):
        raise LLMError("LLM returned JSON that is not an object or list", retryable=True)
    return data

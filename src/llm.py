"""
Calls OpenAI's chat completions API with the standard library.

The key is LLM_API_KEY and the model name is LLM_MODEL. Neither is logged.
This module does not know about gifts or events; it only returns the
assistant's text.
"""

import json
import os
import socket
import urllib.error
import urllib.request

OPENAI_URL = "https://api.openai.com/v1/chat/completions"
DEFAULT_TIMEOUT = 20


class LlmError(Exception):
    """
    The model request failed, or the app is not configured to make one
    """


class LlmTimeout(LlmError):
    """
    The model did not answer before the timeout
    """


def complete(messages, timeout=DEFAULT_TIMEOUT):
    """
    Sends `messages` to OpenAI and returns the assistant message text.

    Raises LlmTimeout on a timeout, and LlmError for anything else.
    """
    key = os.environ.get("LLM_API_KEY", "").strip()
    model = os.environ.get("LLM_MODEL", "").strip()
    if not key or not model:
        raise LlmError("LLM_API_KEY or LLM_MODEL is not set")

    payload = json.dumps(
        {
            "model": model,
            "messages": messages,
            "response_format": {"type": "json_object"},
            "temperature": 0.7,
        }
    ).encode("utf-8")
    request = urllib.request.Request(
        OPENAI_URL,
        data=payload,
        headers={
            "Authorization": "Bearer %s" % key,
            "Content-Type": "application/json",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read().decode("utf-8")
    except (TimeoutError, socket.timeout) as error:
        raise LlmTimeout("The model timed out") from error
    except urllib.error.URLError as error:
        if isinstance(getattr(error, "reason", None), (TimeoutError, socket.timeout)):
            raise LlmTimeout("The model timed out") from error
        raise LlmError("The model request failed") from error

    try:
        data = json.loads(raw)
        return data["choices"][0]["message"]["content"]
    except (KeyError, TypeError, ValueError) as error:
        raise LlmError("The model returned an unexpected response") from error

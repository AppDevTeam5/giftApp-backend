"""
Test setup: a temporary SQLite database, fast password hashing and a fake LLM.
No test ever reaches the real Gemini API or needs a real API key.
"""

import json
import os
import sys
import tempfile

import bcrypt
import pytest

# Must happen before the app is imported: app.py reads these at import time,
# and load_dotenv() never overrides variables that are already set.
TEST_DIR = tempfile.mkdtemp(prefix="giftapp-tests-")
os.environ["DATABASE_FILE"] = os.path.join(TEST_DIR, "test.db").replace("\\", "/")
os.environ["LLM_API_KEY"] = "fake-test-key"
os.environ["LLM_MODEL"] = "fake-model"

SRC = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src")
sys.path.insert(0, SRC)

# bcrypt with 13 rounds makes every register take ~1 s; 4 is plenty for tests
_real_gensalt = bcrypt.gensalt
bcrypt.gensalt = lambda rounds=12, prefix=b"2b": _real_gensalt(4, prefix)

import llm  # noqa: E402
from app import app as flask_app  # noqa: E402
from db import db  # noqa: E402


DEFAULT_GIFTS = {
    "suggestions": [
        {"title": "Matcha Starter Kit", "price": 35, "reason": "She loves tea."},
        {"title": "Trail Photography Guide", "price": 22.5, "reason": "Combines hiking and photos."},
        {"title": "Handmade Ceramic Mug", "price": None, "reason": "A cozy everyday treat."},
    ]
}
DEFAULT_EVENT_IDEAS = {
    "suggestions": [
        {"title": "Garden tea party theme", "reason": "Several guests love tea."},
        {"title": "Build-your-own taco bar", "reason": "Easy food for a mixed group."},
        {"title": "Photo scavenger hunt", "reason": "Fits the photographers in the group."},
    ]
}


class FakeLLM:
    """
    Stands in for llm.generate_json. `answers` is a queue of dicts to return or
    exceptions to raise; when it is empty, `default` is returned. Every call's
    prompt, schema and system instruction are recorded in `calls`.
    """

    def __init__(self):
        self.answers = []
        self.default = DEFAULT_GIFTS
        self.calls = []

    def __call__(self, prompt, schema, system=None, timeout=None):
        self.calls.append({"prompt": prompt, "schema": schema, "system": system,
                           "timeout": timeout})
        answer = self.answers.pop(0) if self.answers else self.default
        if isinstance(answer, Exception):
            raise answer
        return answer

    @property
    def last_prompt(self):
        return self.calls[-1]["prompt"]


@pytest.fixture
def fake_llm(monkeypatch):
    fake = FakeLLM()
    monkeypatch.setattr(llm, "generate_json", fake)
    return fake


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    """
    Safety net: even a test without fake_llm can never call Gemini
    """
    def blocked(*args, **kwargs):
        raise AssertionError("A test tried to call the real LLM")

    monkeypatch.setattr(llm, "generate_json", blocked)


@pytest.fixture
def app():
    with flask_app.app_context():
        db.drop_all()
        db.create_all()
    yield flask_app


@pytest.fixture
def client(app):
    return app.test_client()


# ---------- helpers used by the tests ----------


class Api:
    """
    Small helper around the test client for logged-in requests
    """

    def __init__(self, client):
        self.client = client

    def register(self, email, name="Test User", **extra):
        body = {"email": email, "password": "pw-123456", "name": name,
                "birth_month": 5, "birth_day": 17, **extra}
        response = self.client.post("/api/register/", json=body)
        assert response.status_code == 201, response.get_data(as_text=True)
        data = json.loads(response.get_data(as_text=True))
        return {"Authorization": "Bearer " + data["session_token"], "id": data["user"]["id"]}

    def call(self, method, url, user=None, body=None):
        headers = {"Authorization": user["Authorization"]} if user else {}
        response = self.client.open(url, method=method, headers=headers,
                                    json=body if body is not None else {})
        # The app sends JSON text without a JSON content type, so parse it here
        return response.status_code, json.loads(response.get_data(as_text=True))

    def make_friends(self, a, b):
        code, row = self.call("POST", "/api/friends/requests/", a, {"user_id": b["id"]})
        assert code == 201
        code, _ = self.call("POST", "/api/friends/requests/%d/accept/" % row["id"], b)
        assert code == 200

    def contact_for(self, owner, friend):
        _, data = self.call("GET", "/api/friends/", owner)
        return next(f["person_id"] for f in data["friends"] if f["id"] == friend["id"])


@pytest.fixture
def api(client):
    return Api(client)

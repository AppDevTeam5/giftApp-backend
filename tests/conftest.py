"""
Pytest fixtures: an in-memory app, a test client, and a register-and-login helper.
"""

import json
import os
import tempfile

# The module builds an app as soon as it is imported. Point that one at a
# temp file so collecting tests does not create giftapp.db in the repo.
os.environ["DATABASE_FILE"] = os.path.join(
    tempfile.gettempdir(), "giftapp-pytest-import.db"
)

import itertools

import bcrypt
import pytest

import llm

os.environ["LLM_API_KEY"] = "fake-test-key"
os.environ["LLM_MODEL"] = "fake-model"

from app import create_app
from db import db
from helpers import DEFAULT_PASSWORD, TEST_CONFIG, assert_status, body

_real_gensalt = bcrypt.gensalt
_user_number = itertools.count(1)


@pytest.fixture(autouse=True)
def fast_password_hashes(monkeypatch):
    """
    Hash passwords with fewer bcrypt rounds so the suite stays quick.

    User() still asks for rounds=13. This replaces gensalt only in tests.
    """

    def gensalt(rounds=12, prefix=b"2b"):
        """
        Builds a bcrypt salt with 4 rounds, ignoring the requested cost
        """
        return _real_gensalt(rounds=4, prefix=prefix)

    monkeypatch.setattr(bcrypt, "gensalt", gensalt)


@pytest.fixture
def app():
    """
    A new Flask app backed by a fresh in-memory database
    """
    application = create_app(TEST_CONFIG)
    yield application
    with application.app_context():
        db.session.rollback()
        db.session.remove()
        db.engine.dispose()


@pytest.fixture
def client(app):
    """
    The Flask test client for `app`
    """
    return app.test_client()


@pytest.fixture
def register_and_login(client):
    """
    Returns a function that registers a user, logs in, and returns
    Authorization headers for that session.
    """

    def _register_and_login(**overrides):
        """
        Registers one user and returns Bearer headers for the logged-in session
        """
        number = next(_user_number)
        payload = {
            "email": "user%s@example.com" % number,
            "password": DEFAULT_PASSWORD,
            "name": "User %s" % number,
            "birth_month": 1,
            "birth_day": 15,
        }
        payload.update(overrides)
        registered = client.post("/api/register/", json=payload)
        assert_status(registered, 201)
        logged_in = client.post(
            "/api/login/",
            json={"email": payload["email"], "password": payload["password"]},
        )
        assert_status(logged_in, 200)
        token = body(logged_in)["session_token"]
        return {"Authorization": "Bearer %s" % token}

    return _register_and_login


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

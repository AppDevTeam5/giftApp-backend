"""
Pytest fixtures: an in-memory app, a test client, and a register-and-login helper.
"""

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

"""
Register, login, session refresh and logout.
"""

import datetime

import pytest

from db import LoginAttempt, User, db, hash_token
from helpers import SESSION_ERROR, assert_status, body, me
from routes.auth import LOGIN_FAILURE_LIMIT, LOGIN_LIMIT_ERROR

# Every route that calls get_current_user() before doing anything else.
PROTECTED_ROUTES = [
    ("get", "/api/me/"),
    ("patch", "/api/me/"),
    ("get", "/api/users/1/"),
    ("post", "/api/friends/requests/"),
    ("get", "/api/friends/requests/"),
    ("post", "/api/friends/requests/1/accept/"),
    ("post", "/api/friends/requests/1/decline/"),
    ("get", "/api/friends/"),
    ("delete", "/api/friends/1/"),
    ("get", "/api/users/search/"),
    ("get", "/api/people/"),
    ("post", "/api/people/"),
    ("get", "/api/people/1/"),
    ("patch", "/api/people/1/"),
    ("delete", "/api/people/1/"),
    ("get", "/api/wishlist/"),
    ("post", "/api/wishlist/"),
    ("patch", "/api/wishlist/1/"),
    ("delete", "/api/wishlist/1/"),
    ("get", "/api/users/1/wishlist/"),
    ("post", "/api/wishlist/1/claim/"),
    ("delete", "/api/wishlist/1/claim/"),
    ("post", "/api/people/1/gifts/"),
    ("patch", "/api/gifts/1/"),
    ("delete", "/api/gifts/1/"),
    ("get", "/api/budget/"),
    ("get", "/api/upcoming/"),
    ("get", "/api/special-days/"),
    ("post", "/api/special-days/"),
    ("delete", "/api/special-days/1/"),
    ("get", "/api/events/"),
    ("post", "/api/events/"),
    ("get", "/api/events/1/"),
    ("patch", "/api/events/1/"),
    ("delete", "/api/events/1/"),
    ("post", "/api/events/1/invitations/"),
    ("delete", "/api/events/1/invitations/2/"),
    ("get", "/api/invitations/"),
    ("post", "/api/invitations/1/accept/"),
    ("post", "/api/invitations/1/decline/"),
    ("post", "/api/logout/"),
    ("post", "/api/people/1/suggestions/"),
    ("post", "/api/events/1/suggestions/"),
    ("patch", "/api/suggestions/1/"),
    ("post", "/api/suggestions/1/to-gift/"),
]


def _account(**overrides):
    """
    A valid register body, with `overrides` applied
    """
    payload = {
        "email": "ada@example.com",
        "password": "secret123",
        "name": "Ada",
        "birth_month": 12,
        "birth_day": 10,
    }
    payload.update(overrides)
    return payload


def test_register_returns_user_and_tokens(client):
    """
    A new account is created and already logged in
    """
    response = client.post("/api/register/", json=_account(birth_year=1998))
    assert_status(response, 201)
    data = body(response)
    assert set(data["user"]) == {
        "id",
        "email",
        "name",
        "birth_month",
        "birth_day",
        "birth_year",
        "mbti",
        "hobbies",
        "additional_info",
        "yearly_budget",
    }
    assert data["user"]["email"] == "ada@example.com"
    assert data["user"]["name"] == "Ada"
    assert data["user"]["birth_year"] == 1998
    assert data["user"]["yearly_budget"] == 0
    assert "password" not in data["user"]
    assert "session_token" not in data["user"]
    assert data["session_token"] != data["update_token"]
    expires = datetime.datetime.fromisoformat(data["session_expiration"])
    assert expires > datetime.datetime.now()
    headers = {"Authorization": "Bearer %s" % data["session_token"]}
    assert me(client, headers)["id"] == data["user"]["id"]


def test_register_rejects_missing_fields_and_bad_birthdays(client):
    """
    Register needs an email, password, name and a real birthday
    """
    missing = client.post("/api/register/", json={"email": "ada@example.com"})
    assert_status(missing, 400)
    assert "Missing" in body(missing)["error"]

    empty = client.post("/api/register/", data="not-json")
    assert_status(empty, 400)

    listed = client.post("/api/register/", json=["not", "an", "object"])
    assert_status(listed, 400)

    for birthday in (
        {"birth_month": 13, "birth_day": 1},
        {"birth_month": 2, "birth_day": 30},
        {"birth_month": 2, "birth_day": 29, "birth_year": 2026},
    ):
        response = client.post("/api/register/", json=_account(**birthday))
        assert_status(response, 400)
        assert body(response)["error"] == "Invalid birthday"

    leap_day = client.post(
        "/api/register/",
        json=_account(email="leap@example.com", birth_month=2, birth_day=29),
    )
    assert_status(leap_day, 201)
    known_leap_year = client.post(
        "/api/register/",
        json=_account(
            email="leap-year@example.com",
            birth_month=2,
            birth_day=29,
            birth_year=2024,
        ),
    )
    assert_status(known_leap_year, 201)


def test_duplicate_email_returns_409(client):
    """
    The same email cannot be registered twice
    """
    assert_status(client.post("/api/register/", json=_account()), 201)
    again = client.post("/api/register/", json=_account(name="Ada Two"))
    assert_status(again, 409)
    assert body(again)["error"] == "An account with this email already exists"


def test_email_is_stored_lowercase_and_login_ignores_case(client):
    """
    A padded, mixed-case email is stored lowercase and logs in either way
    """
    registered = client.post(
        "/api/register/",
        json=_account(email=" Ada@Example.com "),
    )
    assert_status(registered, 201)
    assert body(registered)["user"]["email"] == "ada@example.com"
    logged_in = client.post(
        "/api/login/",
        json={"email": "ada@example.com", "password": "secret123"},
    )
    assert_status(logged_in, 200)
    mixed = client.post(
        "/api/login/",
        json={"email": "ADA@example.com", "password": "secret123"},
    )
    assert_status(mixed, 200)
    again = client.post("/api/register/", json=_account(email="ada@example.com"))
    assert_status(again, 409)
    bad = client.post("/api/register/", json=_account(email="not-an-email"))
    assert_status(bad, 400)
    assert "email" in body(bad)["error"]


def test_login_returns_fresh_tokens_and_rejects_bad_passwords(client):
    """
    Login checks the password, and a wrong password leaves the old session
    """
    registered = body(client.post("/api/register/", json=_account()))
    old_token = registered["session_token"]

    missing = client.post("/api/login/", json={"email": "ada@example.com"})
    assert_status(missing, 400)
    assert body(missing)["error"] == "Missing email or password"

    wrong = client.post(
        "/api/login/",
        json={"email": "ada@example.com", "password": "nope"},
    )
    assert_status(wrong, 401)
    assert body(wrong)["error"] == "Incorrect email or password"
    assert_status(client.get("/api/me/", headers={"Authorization": "Bearer %s" % old_token}), 200)

    unknown = client.post(
        "/api/login/",
        json={"email": "missing@example.com", "password": "secret123"},
    )
    assert_status(unknown, 401)
    assert body(unknown)["error"] == "Incorrect email or password"

    logged_in = client.post(
        "/api/login/",
        json={"email": "ada@example.com", "password": "secret123"},
    )
    assert_status(logged_in, 200)
    data = body(logged_in)
    assert data["user"]["email"] == "ada@example.com"
    assert data["session_token"] != old_token
    assert_status(
        client.get("/api/me/", headers={"Authorization": "Bearer %s" % old_token}),
        401,
    )
    assert_status(
        client.get("/api/me/", headers={"Authorization": "Bearer %s" % data["session_token"]}),
        200,
    )


def test_refresh_rotates_both_tokens(client):
    """
    The update token issues a new session, and both old tokens stop working
    """
    registered = body(client.post("/api/register/", json=_account()))

    missing = client.post("/api/session/")
    assert_status(missing, 401)
    assert body(missing)["error"] == "Missing update token"

    # The session token is not an update token.
    reused = client.post(
        "/api/session/",
        headers={"Authorization": "Bearer %s" % registered["session_token"]},
    )
    assert_status(reused, 401)
    assert body(reused)["error"] == "Invalid update token"

    refreshed = client.post(
        "/api/session/",
        headers={"Authorization": "Bearer %s" % registered["update_token"]},
    )
    assert_status(refreshed, 200)
    tokens = body(refreshed)
    assert tokens["session_token"] != registered["session_token"]
    assert tokens["update_token"] != registered["update_token"]
    assert "user" not in tokens

    old_session = client.get(
        "/api/me/",
        headers={"Authorization": "Bearer %s" % registered["session_token"]},
    )
    assert_status(old_session, 401)
    old_update = client.post(
        "/api/session/",
        headers={"Authorization": "Bearer %s" % registered["update_token"]},
    )
    assert_status(old_update, 401)
    assert_status(
        client.get("/api/me/", headers={"Authorization": "Bearer %s" % tokens["session_token"]}),
        200,
    )


def test_logout_expires_the_session(client):
    """
    After logout the session token is rejected
    """
    registered = body(client.post("/api/register/", json=_account()))
    headers = {"Authorization": "Bearer %s" % registered["session_token"]}
    logged_out = client.post("/api/logout/", headers=headers)
    assert_status(logged_out, 200)
    assert body(logged_out) == {"message": "Logged out"}
    again = client.get("/api/me/", headers=headers)
    assert_status(again, 401)
    assert body(again)["error"] == SESSION_ERROR


@pytest.mark.parametrize("method,path", PROTECTED_ROUTES)
def test_protected_routes_require_a_session(client, method, path):
    """
    A missing or unknown session token is a 401 on every protected route
    """
    call = getattr(client, method)
    missing = call(path)
    assert_status(missing, 401)
    assert body(missing)["error"] == SESSION_ERROR

    garbage = call(path, headers={"Authorization": "Bearer not-a-real-token"})
    assert_status(garbage, 401)
    assert body(garbage)["error"] == SESSION_ERROR


def test_session_and_update_tokens_are_stored_as_hashes(client, app):
    """
    The client receives the raw tokens. The database stores their sha256 digests.
    """
    registered = body(client.post("/api/register/", json=_account()))
    raw_session = registered["session_token"]
    raw_update = registered["update_token"]
    with app.app_context():
        user = User.query.filter_by(email="ada@example.com").one()
        assert user.session_token != raw_session
        assert user.update_token != raw_update
        assert user.session_token == hash_token(raw_session)
        assert user.update_token == hash_token(raw_update)
    assert_status(
        client.get("/api/me/", headers={"Authorization": "Bearer %s" % raw_session}),
        200,
    )


def _failed_login(client, email="ada@example.com", password="nope"):
    """
    Posts one login that should not succeed, and returns the response
    """
    return client.post("/api/login/", json={"email": email, "password": password})


def test_five_failed_logins_then_block_even_the_right_password(client):
    """
    Four wrong passwords are 401. The fifth is 429, and the right password is too.
    """
    assert_status(client.post("/api/register/", json=_account()), 201)
    for _ in range(LOGIN_FAILURE_LIMIT - 1):
        wrong = _failed_login(client)
        assert_status(wrong, 401)
        assert body(wrong)["error"] == "Incorrect email or password"

    blocked = _failed_login(client, email="ADA@example.com")
    assert_status(blocked, 429)
    assert body(blocked)["error"] == LOGIN_LIMIT_ERROR

    correct = client.post(
        "/api/login/",
        json={"email": "ada@example.com", "password": "secret123"},
    )
    assert_status(correct, 429)
    assert body(correct)["error"] == LOGIN_LIMIT_ERROR


def test_unknown_emails_are_rate_limited_too(client):
    """
    An email with no account still counts toward the five failures
    """
    for _ in range(LOGIN_FAILURE_LIMIT - 1):
        assert_status(_failed_login(client, email="missing@example.com"), 401)
    blocked = _failed_login(client, email="missing@example.com")
    assert_status(blocked, 429)
    assert body(blocked)["error"] == LOGIN_LIMIT_ERROR


def test_a_successful_login_clears_the_failure_counter(client):
    """
    Logging in after a few failures starts the counter over
    """
    assert_status(client.post("/api/register/", json=_account()), 201)
    for _ in range(LOGIN_FAILURE_LIMIT - 1):
        assert_status(_failed_login(client), 401)
    logged_in = client.post(
        "/api/login/",
        json={"email": "ada@example.com", "password": "secret123"},
    )
    assert_status(logged_in, 200)
    for _ in range(LOGIN_FAILURE_LIMIT - 1):
        wrong = _failed_login(client)
        assert_status(wrong, 401)


def test_login_limit_resets_when_the_window_passes(client, app):
    """
    Moving the stored window into the past allows the next login
    """
    assert_status(client.post("/api/register/", json=_account()), 201)
    for _ in range(LOGIN_FAILURE_LIMIT):
        _failed_login(client)
    assert_status(_failed_login(client), 429)

    with app.app_context():
        row = LoginAttempt.query.filter_by(email="ada@example.com").one()
        row.window_start = datetime.datetime.now() - datetime.timedelta(minutes=16)
        db.session.commit()

    logged_in = client.post(
        "/api/login/",
        json={"email": "ada@example.com", "password": "secret123"},
    )
    assert_status(logged_in, 200)
    with app.app_context():
        assert LoginAttempt.query.filter_by(email="ada@example.com").first() is None


def test_a_bad_login_body_does_not_count_as_a_failure(client, app):
    """
    A missing password or a malformed email is a 400 and is not counted
    """
    assert_status(client.post("/api/register/", json=_account()), 201)
    missing = client.post("/api/login/", json={"email": "ada@example.com"})
    assert_status(missing, 400)
    malformed = client.post(
        "/api/login/",
        json={"email": "not-an-email", "password": "secret123"},
    )
    assert_status(malformed, 400)
    with app.app_context():
        assert LoginAttempt.query.count() == 0

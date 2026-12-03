"""
Shared helpers for the API tests.
"""

import datetime
import json

from sqlalchemy.pool import StaticPool

# Passed to create_app(). StaticPool keeps one connection so the in-memory
# database survives from request to request.
TEST_CONFIG = {
    "TESTING": True,
    "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
    "SQLALCHEMY_ENGINE_OPTIONS": {
        "connect_args": {"check_same_thread": False},
        "poolclass": StaticPool,
    },
}

SESSION_ERROR = "Invalid or expired session token"
DEFAULT_PASSWORD = "password123"


def body(response):
    """
    Parses a response body as JSON
    """
    return json.loads(response.get_data(as_text=True))


def assert_status(response, code):
    """
    Checks the status code and shows the body when it does not match
    """
    assert response.status_code == code, response.get_data(as_text=True)


def me(client, headers):
    """
    The logged-in user's profile
    """
    response = client.get("/api/me/", headers=headers)
    assert_status(response, 200)
    return body(response)


def become_friends(client, headers_a, headers_b):
    """
    `headers_a` sends a friend request and `headers_b` accepts it
    """
    addressee_id = me(client, headers_b)["id"]
    created = client.post(
        "/api/friends/requests/",
        json={"user_id": addressee_id},
        headers=headers_a,
    )
    assert_status(created, 201)
    accepted = client.post(
        "/api/friends/requests/%s/accept/" % body(created)["id"],
        headers=headers_b,
    )
    assert_status(accepted, 200)
    return body(accepted)


def days_from_today(days):
    """
    The date `days` after today. A negative number is in the past.
    """
    return datetime.date.today() + datetime.timedelta(days=days)

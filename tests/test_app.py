"""
Application factory and the public health check.
"""

from app import create_app
from db import db
from helpers import TEST_CONFIG, assert_status, body


def test_health_check(client):
    """
    GET / returns the ok status without logging in
    """
    response = client.get("/")
    assert_status(response, 200)
    assert body(response) == {"status": "ok"}


def test_gunicorn_app_is_created_at_import():
    """
    `gunicorn app:app` needs a module-level app with the routes registered
    """
    import app as app_module

    paths = {rule.rule for rule in app_module.app.url_map.iter_rules()}
    assert "/" in paths
    assert "/api/register/" in paths
    assert "/api/events/" in paths


def test_each_create_app_gets_its_own_database():
    """
    Two apps from the factory do not share users
    """
    first = create_app(TEST_CONFIG)
    second = create_app(TEST_CONFIG)
    try:
        assert first.config["SQLALCHEMY_DATABASE_URI"] == "sqlite:///:memory:"
        client_a = first.test_client()
        client_b = second.test_client()
        registered = client_a.post(
            "/api/register/",
            json={
                "email": "ada@example.com",
                "password": "password123",
                "name": "Ada",
                "birth_month": 3,
                "birth_day": 14,
            },
        )
        assert_status(registered, 201)
        login = client_b.post(
            "/api/login/",
            json={"email": "ada@example.com", "password": "password123"},
        )
        assert_status(login, 401)
        assert body(client_a.get("/")) == {"status": "ok"}
        assert body(client_b.get("/")) == {"status": "ok"}
    finally:
        for application in (first, second):
            with application.app_context():
                db.session.rollback()
                db.session.remove()
                db.engine.dispose()

"""
Application factory and the public health check.
"""

import re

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


def test_health_check_reports_a_database_failure(client, monkeypatch):
    """
    A database that does not answer is a JSON 500, not an HTML crash page
    """

    def down():
        """
        Stands in for a query the database cannot run
        """
        raise RuntimeError("db down")

    monkeypatch.setattr("app.database_ready", down)
    response = client.get("/")
    assert_status(response, 500)
    assert body(response)["error"] == "Database unavailable"


def test_schema_comes_from_migrations(app):
    """
    Startup applies Alembic revisions instead of creating tables ad hoc
    """
    with app.app_context():
        rows = db.session.execute(db.text("SELECT version_num FROM alembic_version")).all()
    assert len(rows) == 1
    assert rows[0][0]


def test_requests_are_logged_without_the_query_string(client, capsys):
    """
    Each request logs method, path and status. The query string is left out.
    """
    response = client.get("/?token=secret")
    assert_status(response, 200)
    captured = capsys.readouterr().out
    assert re.search(r"GET / 200 \d+\.\d+ms", captured)
    assert "secret" not in captured
    assert "token" not in captured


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

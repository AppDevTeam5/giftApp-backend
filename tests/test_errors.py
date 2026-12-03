"""
Errors for unknown URLs, wrong HTTP methods, and unexpected crashes.
"""

import pytest

from helpers import assert_status, body


def test_unknown_path_returns_json_404(client):
    """
    A URL the app does not define is a JSON 404
    """
    response = client.get("/api/does-not-exist/")
    assert response.status_code == 404
    assert body(response) == {"error": "Not found"}


@pytest.mark.parametrize(
    "method,path",
    [
        ("get", "/api/register/"),
        ("get", "/api/logout/"),
        ("post", "/api/budget/"),
    ],
)
def test_method_not_allowed_returns_json(client, method, path):
    """
    Using a method a route does not allow is a JSON 405
    """
    response = getattr(client, method)(path)
    assert response.status_code == 405
    assert body(response) == {"error": "Method not allowed"}


def test_unhandled_exception_returns_json_500(app, client):
    """
    A crash inside a route is a JSON 500, and the next request still works
    """

    @app.route("/api/crash/")
    def crash():
        """
        Raises on purpose so the error handler can be tested
        """
        raise RuntimeError("nope")

    app.config["PROPAGATE_EXCEPTIONS"] = False
    response = client.get("/api/crash/")
    assert_status(response, 500)
    assert body(response) == {"error": "Internal server error"}
    assert_status(client.get("/"), 200)

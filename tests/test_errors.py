"""
Errors for unknown URLs and wrong HTTP methods.

The route helpers already return JSON. Flask's own 404 and 405 pages do not.
"""

import pytest

from helpers import body


@pytest.mark.xfail(
    reason=(
        "BUG: an unknown path returns Flask's HTML 404 page instead of "
        '{"error": "..."}. Phase 2 should register a JSON handler for 404.'
    ),
    strict=True,
)
def test_unknown_path_returns_json_404(client):
    """
    A URL the app does not define is a JSON 404
    """
    response = client.get("/api/does-not-exist/")
    assert response.status_code == 404
    assert "error" in body(response)


@pytest.mark.xfail(
    reason=(
        "BUG: the wrong HTTP method returns Flask's HTML 405 page instead of "
        '{"error": "..."}. Phase 2 should register a JSON handler for 405.'
    ),
    strict=True,
)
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
    assert "error" in body(response)

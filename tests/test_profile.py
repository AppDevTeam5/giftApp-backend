"""
The logged-in user's profile and other users' friend cards.
"""

import pytest

from helpers import assert_status, body, me


def test_get_and_update_my_profile(client, register_and_login):
    """
    GET /api/me/ returns the full card, and PATCH changes only the fields sent
    """
    headers = register_and_login(name="Ada", email="ada@example.com", birth_year=1998)
    profile = me(client, headers)
    assert profile["email"] == "ada@example.com"
    assert profile["birth_year"] == 1998

    updated = client.patch(
        "/api/me/",
        json={
            "name": "Ada Lovelace",
            "mbti": "INTJ",
            "hobbies": "Mathematics, tea",
            "additional_info": "Likes patterns",
            "yearly_budget": 150,
            "email": "hacker@example.com",
        },
        headers=headers,
    )
    assert_status(updated, 200)
    data = body(updated)
    assert data["name"] == "Ada Lovelace"
    assert data["mbti"] == "INTJ"
    assert data["hobbies"] == "Mathematics, tea"
    assert data["additional_info"] == "Likes patterns"
    assert data["yearly_budget"] == 150
    assert data["email"] == "ada@example.com"
    assert data["birth_year"] == 1998


def test_profile_rejects_empty_name_bad_birthday_and_bad_budget(client, register_and_login):
    """
    A failed update does not change the profile
    """
    headers = register_and_login(name="Ada", birth_month=12, birth_day=10)
    client.patch("/api/me/", json={"yearly_budget": 80}, headers=headers)

    empty = client.patch("/api/me/", json={"name": ""}, headers=headers)
    assert_status(empty, 400)
    assert body(empty)["error"] == "name cannot be empty"

    birthday = client.patch(
        "/api/me/",
        json={"name": "New Name", "birth_month": 2, "birth_day": 31},
        headers=headers,
    )
    assert_status(birthday, 400)
    assert body(birthday)["error"] == "Invalid birthday"

    for value in (-1, True, "100"):
        budget = client.patch("/api/me/", json={"yearly_budget": value}, headers=headers)
        assert_status(budget, 400)
        assert "yearly_budget" in body(budget)["error"]

    cleared = client.patch("/api/me/", json={"birth_year": None, "yearly_budget": 0}, headers=headers)
    assert_status(cleared, 200)
    profile = body(cleared)
    assert profile["name"] == "Ada"
    assert profile["birth_month"] == 12
    assert profile["birth_day"] == 10
    assert profile["birth_year"] is None
    assert profile["yearly_budget"] == 0


@pytest.mark.xfail(
    reason=(
        "BUG: a non-string name is coerced and saved (123 becomes \"123\") "
        "instead of a 400. Phase 2 should require string fields to be strings."
    ),
    strict=True,
)
def test_profile_name_must_be_a_string(client, register_and_login):
    """
    A numeric name is rejected
    """
    headers = register_and_login(name="Ada")
    response = client.patch("/api/me/", json={"name": 123}, headers=headers)
    assert_status(response, 400)
    assert me(client, headers)["name"] == "Ada"


@pytest.mark.xfail(
    reason=(
        "BUG: a non-string hobbies value is written to SQLite and the request "
        "crashes (500) instead of returning 400. Phase 2 should reject it."
    ),
    strict=True,
)
def test_profile_hobbies_must_be_a_string(client, register_and_login):
    """
    A list of hobbies is rejected instead of crashing
    """
    headers = register_and_login()
    response = client.patch("/api/me/", json={"hobbies": ["tea", "books"]}, headers=headers)
    assert_status(response, 400)


def test_friend_card_depends_on_the_relationship(client, register_and_login):
    """
    Strangers see the name only; friends see the card without email or budget
    """
    ada = register_and_login(
        name="Ada",
        email="ada@example.com",
        birth_month=12,
        birth_day=10,
        birth_year=1998,
    )
    grace = register_and_login(name="Grace", email="grace@example.com")
    ada_id = me(client, ada)["id"]
    grace_id = me(client, grace)["id"]
    client.patch(
        "/api/me/",
        json={"mbti": "INTP", "hobbies": "Compilers", "yearly_budget": 400, "additional_info": "Navy"},
        headers=grace,
    )

    stranger = body(client.get("/api/users/%s/" % grace_id, headers=ada))
    assert stranger == {"id": grace_id, "name": "Grace", "friend_status": None}

    sent = client.post("/api/friends/requests/", json={"user_id": grace_id}, headers=ada)
    assert_status(sent, 201)
    pending = body(client.get("/api/users/%s/" % grace_id, headers=ada))
    assert pending["friend_status"] == "request_sent"
    assert "email" not in pending
    assert "hobbies" not in pending
    received = body(client.get("/api/users/%s/" % ada_id, headers=grace))
    assert received["friend_status"] == "request_received"

    client.post("/api/friends/requests/%s/accept/" % body(sent)["id"], headers=grace)
    card = body(client.get("/api/users/%s/" % grace_id, headers=ada))
    assert card["friend_status"] == "friends"
    assert card["name"] == "Grace"
    assert card["mbti"] == "INTP"
    assert card["hobbies"] == "Compilers"
    assert card["additional_info"] == "Navy"
    assert card["birth_month"] == 1
    assert "email" not in card
    assert "yearly_budget" not in card

    myself = body(client.get("/api/users/%s/" % ada_id, headers=ada))
    assert myself["email"] == "ada@example.com"
    assert "friend_status" not in myself

    missing = client.get("/api/users/9999/", headers=ada)
    assert_status(missing, 404)
    assert body(missing)["error"] == "User not found"

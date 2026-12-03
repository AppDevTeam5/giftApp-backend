"""
Contacts saved by hand, and contacts linked to a friend.
"""

from helpers import assert_status, become_friends, body, me


def test_manual_contact_crud(client, register_and_login):
    """
    A user can add, edit, list and delete their own contacts
    """
    ada = register_and_login()
    grace = register_and_login()

    missing = client.post("/api/people/", json={"name": "Sam"}, headers=ada)
    assert_status(missing, 400)
    bad_day = client.post(
        "/api/people/",
        json={"name": "Sam", "birth_month": 2, "birth_day": 31},
        headers=ada,
    )
    assert_status(bad_day, 400)
    bad_budget = client.post(
        "/api/people/",
        json={"name": "Sam", "birth_month": 5, "birth_day": 1, "budget": -5},
        headers=ada,
    )
    assert_status(bad_budget, 400)
    assert body(bad_budget)["error"] == "budget must be a number of 0 or more"
    assert body(client.get("/api/people/", headers=ada))["people"] == []

    mia = client.post(
        "/api/people/",
        json={
            "name": "mia",
            "birth_month": 5,
            "birth_day": 2,
            "birth_year": 2001,
            "mbti": "ENFP",
            "hobbies": "Climbing",
            "budget": 40,
            "relationship": "family",
        },
        headers=ada,
    )
    assert_status(mia, 201)
    mia_id = body(mia)["id"]
    assert body(mia)["gifts"] == []
    assert body(mia)["linked_user_id"] is None

    sam = client.post(
        "/api/people/",
        json={"name": "Sam", "birth_month": 1, "birth_day": 9},
        headers=ada,
    )
    assert_status(sam, 201)

    listed = body(client.get("/api/people/", headers=ada))["people"]
    assert [person["name"] for person in listed] == ["mia", "Sam"]
    assert "gifts" not in listed[0]

    edited = client.patch(
        "/api/people/%s/" % mia_id,
        json={"hobbies": "Climbing, maps", "budget": None, "relationship": "cousin"},
        headers=ada,
    )
    assert_status(edited, 200)
    assert body(edited)["hobbies"] == "Climbing, maps"
    assert body(edited)["budget"] is None
    assert body(edited)["relationship"] == "cousin"
    assert body(edited)["birth_year"] == 2001

    empty_name = client.patch("/api/people/%s/" % mia_id, json={"name": ""}, headers=ada)
    assert_status(empty_name, 400)
    bool_budget = client.patch("/api/people/%s/" % mia_id, json={"budget": True}, headers=ada)
    assert_status(bool_budget, 400)

    stolen = client.patch("/api/people/%s/" % mia_id, json={"name": "Stolen"}, headers=grace)
    assert_status(stolen, 404)
    assert body(stolen)["error"] == "Contact not found"
    assert_status(client.get("/api/people/%s/" % mia_id, headers=grace), 404)
    assert_status(client.delete("/api/people/%s/" % mia_id, headers=grace), 404)

    deleted = client.delete("/api/people/%s/" % mia_id, headers=ada)
    assert_status(deleted, 200)
    assert body(deleted)["id"] == mia_id
    assert_status(client.get("/api/people/%s/" % mia_id, headers=ada), 404)
    assert [person["name"] for person in body(client.get("/api/people/", headers=ada))["people"]] == ["Sam"]


def test_contact_text_fields_must_be_strings(client, register_and_login):
    """
    A list or number in a text field is a 400, not a database crash
    """
    headers = register_and_login()
    response = client.post(
        "/api/people/",
        json={"name": ["Sam"], "birth_month": 1, "birth_day": 2, "hobbies": ["tea"]},
        headers=headers,
    )
    assert_status(response, 400)
    assert "string" in body(response)["error"]
    assert body(client.get("/api/people/", headers=headers))["people"] == []


def test_linked_contact_uses_the_friend_profile_and_locks_it(client, register_and_login):
    """
    A linked contact follows the friend's card. Only budget and relationship can change.
    """
    ada = register_and_login(name="Ada")
    grace = register_and_login(name="Grace", hobbies="Compilers", birth_month=12, birth_day=9)
    become_friends(client, ada, grace)
    grace_id = me(client, grace)["id"]
    people = body(client.get("/api/people/", headers=ada))["people"]
    person_id = people[0]["id"]

    client.patch("/api/me/", json={"hobbies": "Compilers, teaching"}, headers=grace)
    followed = body(client.get("/api/people/%s/" % person_id, headers=ada))
    assert followed["linked_user_id"] == grace_id
    assert followed["name"] == "Grace"
    assert followed["hobbies"] == "Compilers, teaching"

    locked = client.patch("/api/people/%s/" % person_id, json={"name": "Nickname"}, headers=ada)
    assert_status(locked, 400)
    assert "only budget and relationship" in body(locked)["error"]

    updated = client.patch(
        "/api/people/%s/" % person_id,
        json={"budget": 30, "relationship": "classmate"},
        headers=ada,
    )
    assert_status(updated, 200)
    assert body(updated)["name"] == "Grace"
    assert body(updated)["budget"] == 30
    assert body(updated)["relationship"] == "classmate"
    assert body(updated)["hobbies"] == "Compilers, teaching"

    removed = client.delete("/api/people/%s/" % person_id, headers=ada)
    assert_status(removed, 400)
    assert "remove the friend first" in body(removed)["error"]
    assert_status(client.get("/api/people/%s/" % person_id, headers=ada), 200)

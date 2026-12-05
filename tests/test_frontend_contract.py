"""
Fields the current iPhone app decodes. New fields may be added. These may not change.
"""

import datetime

from helpers import assert_status, body


def register(client, email, name):
    """
    Registers and returns (headers, user id, raw response)
    """
    response = client.post(
        "/api/register/",
        json={
            "email": email,
            "password": "password123",
            "name": name,
            "birth_month": 6,
            "birth_day": 2,
        },
    )
    assert_status(response, 201)
    data = body(response)
    return {"Authorization": "Bearer " + data["session_token"]}, data["user"]["id"], data


def test_iphone_fields_stay(client, fake_llm):
    """
    Replays the requests the current app makes and checks the fields it reads
    """
    ada_headers, ada_id, registered = register(client, "ada@example.com", "Ada")
    assert isinstance(registered["user"]["name"], str)
    assert isinstance(registered["session_token"], str)
    grace_headers, grace_id, _grace = register(client, "grace@example.com", "Grace")
    found = body(client.get("/api/users/search/?q=Grace", headers=ada_headers))
    match = next(user for user in found["users"] if user["id"] == grace_id)
    assert isinstance(match["id"], int)
    assert isinstance(match["name"], str)
    assert match["friend_status"] is None or isinstance(match["friend_status"], str)

    sent = client.post("/api/friends/requests/", json={"user_id": grace_id}, headers=ada_headers)
    assert_status(sent, 201)
    request_id = body(sent)["id"]
    assert isinstance(request_id, int)
    assert isinstance(body(sent)["requester"]["name"], str)
    inbox = body(client.get("/api/friends/requests/", headers=grace_headers))
    assert isinstance(inbox["received"], list)
    assert inbox["received"][0]["id"] == request_id
    accepted = client.post("/api/friends/requests/%s/accept/" % request_id, headers=grace_headers)
    assert_status(accepted, 200)
    assert isinstance(body(accepted)["id"], int)
    assert isinstance(body(accepted)["requester"]["name"], str)

    friends = body(client.get("/api/friends/", headers=ada_headers))["friends"]
    friend = next(row for row in friends if row["id"] == grace_id)
    assert isinstance(friend["name"], str)
    assert isinstance(friend["birth_month"], int)
    assert isinstance(friend["birth_day"], int)
    assert isinstance(friend["person_id"], int)

    item = client.post(
        "/api/wishlist/",
        json={"name": "Pen", "url": "https://example.com/pen", "price": 4, "note": "Blue"},
        headers=grace_headers,
    )
    assert_status(item, 201)
    own = body(client.get("/api/wishlist/", headers=grace_headers))["items"][0]
    for key in ("id", "name", "url", "price", "note"):
        assert key in own
    assert "claim" not in own
    theirs = body(client.get("/api/users/%s/wishlist/" % grace_id, headers=ada_headers))["items"][0]
    assert theirs["claim"] is None or isinstance(theirs["claim"], str)
    claimed = client.post("/api/wishlist/%s/claim/" % theirs["id"], headers=ada_headers)
    assert_status(claimed, 200)
    assert body(claimed)["claim"] == "by_you"
    released = client.delete("/api/wishlist/%s/claim/" % theirs["id"], headers=ada_headers)
    assert_status(released, 200)
    removed = client.delete("/api/wishlist/%s/" % own["id"], headers=grace_headers)
    assert_status(removed, 200)
    assert isinstance(body(removed)["id"], int)

    profile = body(client.get("/api/me/", headers=ada_headers))
    assert isinstance(profile["name"], str)
    assert "hobbies" in profile
    assert "additional_info" in profile
    patched = client.patch("/api/me/", json={"hobbies": "tea"}, headers=ada_headers)
    assert_status(patched, 200)
    assert body(patched)["hobbies"] == "tea"

    today = datetime.date.today().isoformat()
    upcoming = client.get("/api/upcoming/?days=30&start=%s" % today, headers=ada_headers)
    assert_status(upcoming, 200)
    upcoming_body = body(upcoming)
    assert upcoming_body["start"] == today
    for card in upcoming_body["upcoming"]:
        assert isinstance(card["name"], str)
        assert isinstance(card["date"], str)
        assert isinstance(card["kind"], str)
        assert "person_id" in card

    special = client.post(
        "/api/special-days/",
        json={"name": "Trip", "date": "2026-09-01", "recurring": False},
        headers=ada_headers,
    )
    assert_status(special, 201)
    for row in body(client.get("/api/special-days/", headers=ada_headers))["special_days"]:
        assert isinstance(row["id"], int)
        assert isinstance(row["name"], str)
        assert isinstance(row["date"], str)
        assert isinstance(row["recurring"], bool)
        assert isinstance(row["shared"], bool)

    suggested = client.post(
        "/api/people/%s/suggestions/" % friend["person_id"],
        json={},
        headers=ada_headers,
    )
    assert_status(suggested, 201)
    idea = body(suggested)["suggestions"][0]
    assert isinstance(idea["id"], int)
    assert isinstance(idea["title"], str)
    assert "price" in idea
    assert isinstance(idea["reason"], str)
    assert isinstance(idea["from_wishlist"], bool)
    assert isinstance(body(suggested)["questionnaire_applied"], bool)

    logged_in = client.post(
        "/api/login/",
        json={"email": "ada@example.com", "password": "password123"},
    )
    assert_status(logged_in, 200)
    login_body = body(logged_in)
    assert isinstance(login_body["user"]["name"], str)
    assert isinstance(login_body["session_token"], str)

"""
Friend requests, linked contacts, and removing a friend.
"""

from helpers import assert_status, become_friends, body, me


def test_friend_request_rules(client, register_and_login):
    """
    Requests can only be sent to someone else, and only the receiver answers
    """
    ada = register_and_login(name="Ada", email="ada@example.com")
    grace = register_and_login(name="Grace", email="grace@example.com")
    mia = register_and_login(name="Mia")
    ada_id = me(client, ada)["id"]
    grace_id = me(client, grace)["id"]

    myself = client.post("/api/friends/requests/", json={"user_id": ada_id}, headers=ada)
    assert_status(myself, 400)
    assert "yourself" in body(myself)["error"]

    missing_id = client.post("/api/friends/requests/", json={}, headers=ada)
    assert_status(missing_id, 400)

    missing_user = client.post("/api/friends/requests/", json={"user_id": 9999}, headers=ada)
    assert_status(missing_user, 404)

    sent = client.post("/api/friends/requests/", json={"user_id": grace_id}, headers=ada)
    assert_status(sent, 201)
    request_id = body(sent)["id"]
    assert body(sent)["status"] == "pending"
    assert body(sent)["requester"] == {"id": ada_id, "name": "Ada"}
    assert body(sent)["addressee"] == {"id": grace_id, "name": "Grace"}

    again = client.post("/api/friends/requests/", json={"user_id": grace_id}, headers=ada)
    assert_status(again, 409)
    assert body(again)["error"] == "Friend request already sent"

    back = client.post("/api/friends/requests/", json={"user_id": ada_id}, headers=grace)
    assert_status(back, 409)
    assert "Accept it instead" in body(back)["error"]

    lists = body(client.get("/api/friends/requests/", headers=ada))
    assert [row["id"] for row in lists["sent"]] == [request_id]
    assert lists["received"] == []
    grace_lists = body(client.get("/api/friends/requests/", headers=grace))
    assert [row["id"] for row in grace_lists["received"]] == [request_id]
    assert grace_lists["sent"] == []

    sender_accepts = client.post("/api/friends/requests/%s/accept/" % request_id, headers=ada)
    assert_status(sender_accepts, 403)
    stranger_accepts = client.post("/api/friends/requests/%s/accept/" % request_id, headers=mia)
    assert_status(stranger_accepts, 403)
    missing = client.post("/api/friends/requests/9999/accept/", headers=grace)
    assert_status(missing, 404)

    declined = client.post("/api/friends/requests/%s/decline/" % request_id, headers=grace)
    assert_status(declined, 200)
    assert body(declined) == {"message": "Friend request declined"}
    assert body(client.get("/api/friends/requests/", headers=ada)) == {"received": [], "sent": []}

    # The row is gone, so Ada can ask again.
    resent = client.post("/api/friends/requests/", json={"user_id": grace_id}, headers=ada)
    assert_status(resent, 201)


def test_accept_creates_linked_contacts(client, register_and_login):
    """
    Accepting a request gives both users a contact linked to the other account
    """
    ada = register_and_login(name="Ada", birth_month=12, birth_day=10, birth_year=1998)
    grace = register_and_login(
        name="Grace",
        birth_month=12,
        birth_day=9,
        birth_year=1906,
    )
    client.patch("/api/me/", json={"mbti": "INTP", "hobbies": "Compilers"}, headers=grace)
    ada_id = me(client, ada)["id"]
    grace_id = me(client, grace)["id"]

    accepted = become_friends(client, ada, grace)
    assert accepted["status"] == "accepted"

    ada_friends = body(client.get("/api/friends/", headers=ada))["friends"]
    grace_friends = body(client.get("/api/friends/", headers=grace))["friends"]
    assert len(ada_friends) == 1
    assert ada_friends[0]["id"] == grace_id
    assert ada_friends[0]["name"] == "Grace"
    assert ada_friends[0]["birth_month"] == 12
    assert ada_friends[0]["birth_day"] == 9
    assert ada_friends[0]["person_id"] is not None
    assert grace_friends[0]["id"] == ada_id
    assert grace_friends[0]["person_id"] is not None

    ada_contact = body(client.get("/api/people/%s/" % ada_friends[0]["person_id"], headers=ada))
    assert ada_contact["linked_user_id"] == grace_id
    assert ada_contact["relationship"] == "friend"
    assert ada_contact["name"] == "Grace"
    assert ada_contact["mbti"] == "INTP"
    assert ada_contact["hobbies"] == "Compilers"
    assert ada_contact["birth_year"] == 1906
    assert ada_contact["gifts"] == []

    again = client.post("/api/friends/requests/", json={"user_id": grace_id}, headers=ada)
    assert_status(again, 409)
    assert body(again)["error"] == "You are already friends"


def test_accept_links_a_matching_manual_contact(client, register_and_login):
    """
    A hand-saved contact with the same name and birthday is reused, gifts included
    """
    ada = register_and_login(name="Ada", birth_month=12, birth_day=10)
    grace = register_and_login(name="Grace", birth_month=8, birth_day=9)
    ada_id = me(client, ada)["id"]

    created = client.post(
        "/api/people/",
        json={"name": "Ada", "birth_month": 12, "birth_day": 10, "relationship": "classmate"},
        headers=grace,
    )
    assert_status(created, 201)
    person_id = body(created)["id"]
    gift = client.post(
        "/api/people/%s/gifts/" % person_id,
        json={"name": "Notebook", "price": 8, "status": "idea"},
        headers=grace,
    )
    assert_status(gift, 201)

    become_friends(client, ada, grace)
    people = body(client.get("/api/people/", headers=grace))["people"]
    assert len(people) == 1
    assert people[0]["id"] == person_id
    assert people[0]["linked_user_id"] == ada_id
    contact = body(client.get("/api/people/%s/" % person_id, headers=grace))
    assert [item["name"] for item in contact["gifts"]] == ["Notebook"]
    assert contact["relationship"] == "classmate"


def test_search_users_by_name_or_email(client, register_and_login):
    """
    Search returns other users and how they relate to me
    """
    ada = register_and_login(name="Ada Lovelace", email="ada@example.com")
    grace = register_and_login(name="Grace Hopper", email="grace@example.com")
    grace_id = me(client, grace)["id"]

    empty = client.get("/api/users/search/", headers=ada)
    assert_status(empty, 400)
    blank = client.get("/api/users/search/?q=%20%20", headers=ada)
    assert_status(blank, 400)

    # Ada does not find herself, even by her own email.
    self_search = body(client.get("/api/users/search/?q=ada@example.com", headers=ada))
    assert self_search["users"] == []

    found = body(client.get("/api/users/search/?q=grace", headers=ada))["users"]
    assert found == [{"id": grace_id, "name": "Grace Hopper", "friend_status": None}]

    by_email = body(client.get("/api/users/search/?q=GRACE@example", headers=ada))["users"]
    assert [user["id"] for user in by_email] == [grace_id]

    client.post("/api/friends/requests/", json={"user_id": grace_id}, headers=ada)
    after = body(client.get("/api/users/search/?q=Hopper", headers=ada))["users"]
    assert after[0]["friend_status"] == "request_sent"


def test_remove_friend_unlinks_contacts_and_releases_claims(client, register_and_login):
    """
    Removing a friend keeps the contact and its gifts, and clears wishlist claims
    """
    ada = register_and_login(name="Ada", birth_month=3, birth_day=2)
    grace = register_and_login(name="Grace", birth_month=8, birth_day=9)
    ada_id = me(client, ada)["id"]
    grace_id = me(client, grace)["id"]
    become_friends(client, ada, grace)

    ada_people = body(client.get("/api/people/", headers=ada))["people"]
    grace_contact_id = ada_people[0]["id"]
    gift = client.post(
        "/api/people/%s/gifts/" % grace_contact_id,
        json={"name": "Tea", "price": 12, "status": "idea"},
        headers=ada,
    )
    assert_status(gift, 201)
    budget = client.patch(
        "/api/people/%s/" % grace_contact_id,
        json={"budget": 25},
        headers=ada,
    )
    assert_status(budget, 200)

    ada_item = body(client.post("/api/wishlist/", json={"name": "Book"}, headers=ada))
    grace_item = body(client.post("/api/wishlist/", json={"name": "Mug"}, headers=grace))
    assert_status(client.post("/api/wishlist/%s/claim/" % ada_item["id"], headers=grace), 200)
    assert_status(client.post("/api/wishlist/%s/claim/" % grace_item["id"], headers=ada), 200)

    # While they are friends, Grace's card is what Ada's contact shows.
    renamed = client.patch("/api/me/", json={"name": "Grace Hopper"}, headers=grace)
    assert_status(renamed, 200)
    followed = body(client.get("/api/people/%s/" % grace_contact_id, headers=ada))
    assert followed["name"] == "Grace Hopper"
    assert followed["linked_user_id"] == grace_id

    not_friends = client.delete("/api/friends/9999/", headers=ada)
    assert_status(not_friends, 404)
    removed = client.delete("/api/friends/%s/" % grace_id, headers=ada)
    assert_status(removed, 200)
    assert body(removed) == {"message": "Friend removed"}
    assert body(client.get("/api/friends/", headers=ada))["friends"] == []
    assert body(client.get("/api/friends/", headers=grace))["friends"] == []

    contact = body(client.get("/api/people/%s/" % grace_contact_id, headers=ada))
    assert contact["linked_user_id"] is None
    assert contact["name"] == "Grace Hopper"
    assert contact["budget"] == 25
    assert [item["name"] for item in contact["gifts"]] == ["Tea"]

    # Claims are released: after they reconnect, both items are free again.
    become_friends(client, ada, grace)
    ada_view = body(client.get("/api/users/%s/wishlist/" % grace_id, headers=ada))
    grace_view = body(client.get("/api/users/%s/wishlist/" % ada_id, headers=grace))
    assert [item["claim"] for item in ada_view["items"]] == [None]
    assert [item["claim"] for item in grace_view["items"]] == [None]


def test_friends_list_is_sorted_by_name(client, register_and_login):
    """
    The friend list is alphabetical, ignoring capitals
    """
    ada = register_and_login(name="Ada")
    mia = register_and_login(name="mia")
    bea = register_and_login(name="Bea")
    become_friends(client, ada, mia)
    become_friends(client, ada, bea)
    names = [friend["name"] for friend in body(client.get("/api/friends/", headers=ada))["friends"]]
    assert names == ["Bea", "mia"]

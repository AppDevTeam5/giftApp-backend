"""
Wishlists and claims. The owner never sees who claimed an item.
"""

import datetime

from db import WishlistItem, db
from helpers import assert_status, become_friends, body, me


def test_owner_wishlist_crud_hides_claims(client, register_and_login):
    """
    The owner can edit their list and the JSON never includes a claim
    """
    ada = register_and_login()
    grace = register_and_login()
    become_friends(client, ada, grace)

    missing = client.post("/api/wishlist/", json={}, headers=ada)
    assert_status(missing, 400)
    bad_price = client.post("/api/wishlist/", json={"name": "Pen", "price": -1}, headers=ada)
    assert_status(bad_price, 400)
    bool_price = client.post("/api/wishlist/", json={"name": "Pen", "price": True}, headers=ada)
    assert_status(bool_price, 400)
    text_price = client.post("/api/wishlist/", json={"name": "Pen", "price": "10"}, headers=ada)
    assert_status(text_price, 400)

    older = client.post(
        "/api/wishlist/",
        json={"name": "Older", "url": "https://example.com/pen", "price": 10, "note": "Blue"},
        headers=ada,
    )
    assert_status(older, 201)
    newer = client.post("/api/wishlist/", json={"name": "Newer", "price": None}, headers=ada)
    assert_status(newer, 201)
    older_id = body(older)["id"]
    newer_id = body(newer)["id"]
    assert "claim" not in body(older)

    # Give the rows a known order so the test does not depend on the clock.
    with client.application.app_context():
        db.session.get(WishlistItem, older_id).created_at = datetime.datetime(2026, 1, 1)
        db.session.get(WishlistItem, newer_id).created_at = datetime.datetime(2026, 1, 2)
        db.session.commit()

    items = body(client.get("/api/wishlist/", headers=ada))["items"]
    assert [item["name"] for item in items] == ["Newer", "Older"]
    assert "claim" not in items[0]
    assert items[1]["url"] == "https://example.com/pen"
    assert items[1]["price"] == 10
    assert items[1]["note"] == "Blue"

    empty = client.patch("/api/wishlist/%s/" % older_id, json={"name": ""}, headers=ada)
    assert_status(empty, 400)
    edited = client.patch(
        "/api/wishlist/%s/" % older_id,
        json={"name": "Fountain pen", "price": 12},
        headers=ada,
    )
    assert_status(edited, 200)
    assert body(edited)["name"] == "Fountain pen"
    assert body(edited)["note"] == "Blue"
    assert "claim" not in body(edited)

    forbidden = client.patch("/api/wishlist/%s/" % older_id, json={"name": "Mine"}, headers=grace)
    assert_status(forbidden, 403)
    assert_status(client.delete("/api/wishlist/%s/" % older_id, headers=grace), 403)

    deleted = client.delete("/api/wishlist/%s/" % older_id, headers=ada)
    assert_status(deleted, 200)
    assert body(deleted)["name"] == "Fountain pen"
    gone = client.patch("/api/wishlist/%s/" % older_id, json={"note": "gone"}, headers=ada)
    assert_status(gone, 404)


def test_wishlist_text_fields_must_be_strings(client, register_and_login):
    """
    url and note have to be strings
    """
    headers = register_and_login()
    response = client.post(
        "/api/wishlist/",
        json={"name": "Pen", "url": 12, "note": ["blue"]},
        headers=headers,
    )
    assert_status(response, 400)
    assert body(client.get("/api/wishlist/", headers=headers))["items"] == []


def test_claim_visibility_and_double_claim(client, register_and_login):
    """
    Friends see by_you or by_someone; a second claim is a 409; the owner sees neither
    """
    ada = register_and_login(name="Ada")
    grace = register_and_login(name="Grace")
    mia = register_and_login(name="Mia")
    stranger = register_and_login(name="Lin")
    become_friends(client, ada, grace)
    become_friends(client, ada, mia)
    ada_id = me(client, ada)["id"]

    created = client.post("/api/wishlist/", json={"name": "Camera"}, headers=ada)
    assert_status(created, 201)
    item_id = body(created)["id"]

    own_claim = client.post("/api/wishlist/%s/claim/" % item_id, headers=ada)
    assert_status(own_claim, 400)
    stranger_claim = client.post("/api/wishlist/%s/claim/" % item_id, headers=stranger)
    assert_status(stranger_claim, 403)
    stranger_list = client.get("/api/users/%s/wishlist/" % ada_id, headers=stranger)
    assert_status(stranger_list, 403)
    missing_user = client.get("/api/users/9999/wishlist/", headers=grace)
    assert_status(missing_user, 404)
    missing_item = client.post("/api/wishlist/9999/claim/", headers=grace)
    assert_status(missing_item, 404)

    before = body(client.get("/api/users/%s/wishlist/" % ada_id, headers=grace))
    assert set(before) == {"items"}
    assert before["items"][0]["claim"] is None
    # The owner still has no claim field, including through the friend URL.
    own_list = body(client.get("/api/users/%s/wishlist/" % ada_id, headers=ada))
    assert "claim" not in own_list["items"][0]

    claimed = client.post("/api/wishlist/%s/claim/" % item_id, headers=grace)
    assert_status(claimed, 200)
    assert body(claimed)["claim"] == "by_you"
    grace_people = body(client.get("/api/people/", headers=grace))["people"]
    contact = body(client.get("/api/people/%s/" % grace_people[0]["id"], headers=grace))
    bought = [gift for gift in contact["gifts"] if gift["name"] == "Camera"]
    assert len(bought) == 1
    assert bought[0]["status"] == "bought"
    assert bought[0]["date"] == datetime.date.today().isoformat()

    grace_view = body(client.get("/api/users/%s/wishlist/" % ada_id, headers=grace))
    mia_view = body(client.get("/api/users/%s/wishlist/" % ada_id, headers=mia))
    ada_view = body(client.get("/api/wishlist/", headers=ada))
    assert grace_view["items"][0]["claim"] == "by_you"
    assert mia_view["items"][0]["claim"] == "by_someone"
    assert "claim" not in ada_view["items"][0]

    again = client.post("/api/wishlist/%s/claim/" % item_id, headers=grace)
    assert_status(again, 409)
    assert body(again)["error"] == "You already claimed this item"
    second = client.post("/api/wishlist/%s/claim/" % item_id, headers=mia)
    assert_status(second, 409)
    assert body(second)["error"] == "Someone already claimed this item"

    not_mine = client.delete("/api/wishlist/%s/claim/" % item_id, headers=mia)
    assert_status(not_mine, 403)
    released = client.delete("/api/wishlist/%s/claim/" % item_id, headers=grace)
    assert_status(released, 200)
    assert body(released)["claim"] is None

    taken = client.post("/api/wishlist/%s/claim/" % item_id, headers=mia)
    assert_status(taken, 200)
    assert body(taken)["claim"] == "by_you"
    assert body(client.get("/api/users/%s/wishlist/" % ada_id, headers=grace))["items"][0]["claim"] == "by_someone"

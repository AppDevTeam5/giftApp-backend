"""
Home feed, milestones, wishlist kinds, and the two plan pages.
"""

import datetime

from db import Person, SpecialDay, WishlistItem, db
from helpers import assert_status, body


def register(client, email, name):
    """
    Registers a user and returns auth headers plus the user id
    """
    response = client.post(
        "/api/register/",
        json={
            "email": email,
            "password": "password123",
            "name": name,
            "birth_month": 3,
            "birth_day": 14,
        },
    )
    assert_status(response, 201)
    data = body(response)
    return {"Authorization": "Bearer " + data["session_token"]}, data["user"]["id"]


def befriend(client, ada, grace):
    """
    Makes two logged-in users friends
    """
    sent = client.post("/api/friends/requests/", json={"user_id": grace["id"]}, headers=ada["headers"])
    assert_status(sent, 201)
    accepted = client.post(
        "/api/friends/requests/%s/accept/" % body(sent)["id"], headers=grace["headers"]
    )
    assert_status(accepted, 200)


def user(headers, user_id):
    """
    The pair the friend helpers expect
    """
    return {"headers": headers, "id": user_id}


def test_new_routes_require_login(client):
    """
    Every new route rejects a missing session
    """
    urls = [
        ("GET", "/api/days/"),
        ("GET", "/api/special-days/1/"),
        ("PATCH", "/api/special-days/1/"),
        ("POST", "/api/special-days/1/milestones/"),
        ("GET", "/api/plans/surprise/?person_id=1"),
        ("POST", "/api/checklist/"),
        ("GET", "/api/events/1/plan/"),
        ("POST", "/api/events/1/tasks/"),
        ("PATCH", "/api/tasks/1/"),
        ("DELETE", "/api/tasks/1/"),
        ("GET", "/api/events/1/votes/"),
        ("POST", "/api/events/1/votes/"),
        ("POST", "/api/vote-options/1/vote/"),
        ("DELETE", "/api/vote-options/1/"),
        ("GET", "/api/events/1/moments/"),
        ("POST", "/api/events/1/moments/"),
        ("PATCH", "/api/moments/1/"),
        ("DELETE", "/api/moments/1/"),
        ("POST", "/api/events/1/share-link/"),
        ("POST", "/api/events/join/"),
        ("POST", "/api/special-days/1/plan-together/"),
        ("PATCH", "/api/checklist/1/"),
        ("DELETE", "/api/checklist/1/"),
        ("PATCH", "/api/events/1/invitations/1/"),
    ]
    for method, url in urls:
        response = client.open(url, method=method, json={})
        assert_status(response, 401)


def test_feed_sort_and_day_math(client):
    """
    Pinned cards come first, countdowns by soonest, count-ups by the longest stretch
    """
    headers, _ada = register(client, "ada@example.com", "Ada")
    today = datetime.date.today()
    soon = client.post(
        "/api/special-days/",
        json={"name": "Soon", "date": (today + datetime.timedelta(days=2)).isoformat(), "recurring": False},
        headers=headers,
    )
    assert_status(soon, 201)
    later = client.post(
        "/api/special-days/",
        json={
            "name": "Later",
            "date": (today + datetime.timedelta(days=40)).isoformat(),
            "count_type": "countdown",
            "pinned": True,
            "color": "#F28B82",
        },
        headers=headers,
    )
    assert_status(later, 201)
    started = today - datetime.timedelta(days=987)
    countup = client.post(
        "/api/special-days/",
        json={"name": "Together", "date": started.isoformat(), "count_type": "countup"},
        headers=headers,
    )
    assert_status(countup, 201)
    leap = client.post(
        "/api/special-days/",
        json={"name": "Leap", "date": "2024-02-29", "count_type": "yearly"},
        headers=headers,
    )
    assert_status(leap, 201)

    with client.application.app_context():
        festival = SpecialDay(user_id=None, name="Lunar New Year", date=datetime.date(2026, 2, 17), recurring=True)
        db.session.add(festival)
        db.session.commit()

    data = body(client.get("/api/days/", headers=headers))["days"]
    names = [item["name"] for item in data]
    assert names.index("Later") < names.index("Soon")
    assert names.index("Soon") < names.index("Together")
    together = next(item for item in data if item["name"] == "Together")
    assert together["direction"] == "since"
    assert together["days"] == 987
    assert together["next_milestone"]["day"] == 1000
    assert together["next_milestone"]["days_left"] == 13
    leap_card = next(item for item in data if item["name"] == "Leap")
    leap_when = datetime.date.fromisoformat(leap_card["date"])
    assert leap_when.month == 2
    assert leap_when.day == (29 if leap_when.year % 4 == 0 and (leap_when.year % 100 != 0 or leap_when.year % 400 == 0) else 28)
    assert leap_card["direction"] == "until"
    lunar = next(item for item in data if item["name"] == "Lunar New Year")
    assert lunar["kind"] == "festival"
    assert lunar["color"]
    assert lunar["image_url"] == "asset:festival"

    pinned = body(client.get("/api/days/?filter=pinned", headers=headers))["days"]
    assert [item["name"] for item in pinned] == ["Later"]
    countups = body(client.get("/api/days/?filter=countup", headers=headers))["days"]
    assert [item["name"] for item in countups] == ["Together"]
    bad = client.get("/api/days/?filter=nope", headers=headers)
    assert_status(bad, 400)


def test_other_users_day_is_hidden(client):
    """
    Another user's day, and a festival, are 404 on the detail routes
    """
    ada, _ada_id = register(client, "ada@example.com", "Ada")
    grace, _grace_id = register(client, "grace@example.com", "Grace")
    created = client.post(
        "/api/special-days/",
        json={"name": "Secret", "date": "2026-08-01", "recurring": False},
        headers=ada,
    )
    assert_status(created, 201)
    day_id = body(created)["id"]
    for method, url in (
        ("GET", "/api/special-days/%s/" % day_id),
        ("PATCH", "/api/special-days/%s/" % day_id),
        ("POST", "/api/special-days/%s/milestones/" % day_id),
    ):
        response = client.open(url, method=method, json={"day_number": 42, "name": "X"}, headers=grace)
        assert_status(response, 404)

    with client.application.app_context():
        festival = SpecialDay(user_id=None, name="Shared", date=datetime.date(2026, 6, 1), recurring=True)
        db.session.add(festival)
        db.session.commit()
        festival_id = festival.id
    assert_status(client.get("/api/special-days/%s/" % festival_id, headers=ada), 404)


def test_day_validation_and_milestones(client):
    """
    Bad colors and reminders are 400. Custom milestones can be added and removed.
    """
    headers, _user_id = register(client, "ada@example.com", "Ada")
    bad_both = client.post(
        "/api/special-days/",
        json={"name": "Nope", "date": "2026-08-01", "count_type": "yearly", "recurring": False},
        headers=headers,
    )
    assert_status(bad_both, 400)
    created = client.post(
        "/api/special-days/",
        json={"name": "Day", "date": "2020-01-01", "count_type": "countup"},
        headers=headers,
    )
    assert_status(created, 201)
    day_id = body(created)["id"]
    bad_color = client.patch("/api/special-days/%s/" % day_id, json={"color": "#000000"}, headers=headers)
    assert_status(bad_color, 400)
    bad_reminder = client.patch(
        "/api/special-days/%s/" % day_id, json={"reminder_days_before": 31}, headers=headers
    )
    assert_status(bad_reminder, 400)
    bad_image = client.patch(
        "/api/special-days/%s/" % day_id, json={"image_url": "http://example.com/a.png"}, headers=headers
    )
    assert_status(bad_image, 400)
    bad_target = client.post("/api/checklist/", json={"text": "Cake", "target": {}}, headers=headers)
    assert_status(bad_target, 400)
    added = client.post(
        "/api/checklist/",
        json={"text": "Cake", "target": {"special_day_id": day_id}},
        headers=headers,
    )
    assert_status(added, 201)
    grace, _grace_id = register(client, "grace@example.com", "Grace")
    hidden = client.patch("/api/checklist/%s/" % body(added)["id"], json={"done": True}, headers=grace)
    assert_status(hidden, 404)

    default = client.post(
        "/api/special-days/%s/milestones/" % day_id, json={"day_number": 100}, headers=headers
    )
    assert_status(default, 409)
    custom = client.post(
        "/api/special-days/%s/milestones/" % day_id, json={"day_number": 42}, headers=headers
    )
    assert_status(custom, 201)
    again = client.post(
        "/api/special-days/%s/milestones/" % day_id, json={"day_number": 42}, headers=headers
    )
    assert_status(again, 409)
    checked = client.patch(
        "/api/special-days/%s/milestones/100/" % day_id, json={"done": True}, headers=headers
    )
    assert_status(checked, 200)
    missing = client.patch(
        "/api/special-days/%s/milestones/42/" % day_id, json={"done": "yes"}, headers=headers
    )
    assert_status(missing, 400)
    unknown = client.patch(
        "/api/special-days/%s/milestones/77/" % day_id, json={"done": True}, headers=headers
    )
    assert_status(unknown, 404)
    removed = client.delete("/api/special-days/%s/milestones/42/" % day_id, headers=headers)
    assert_status(removed, 200)
    not_custom = client.delete("/api/special-days/%s/milestones/100/" % day_id, headers=headers)
    assert_status(not_custom, 404)


def test_gift_status_and_hidden_claims(client):
    """
    Gift status walks none, idea, bought, and reserved. The owner never sees a claim.
    """
    ada_headers, ada_id = register(client, "ada@example.com", "Ada")
    grace_headers, grace_id = register(client, "grace@example.com", "Grace")
    befriend(client, user(ada_headers, ada_id), user(grace_headers, grace_id))
    friends = body(client.get("/api/friends/", headers=ada_headers))["friends"]
    person_id = next(friend["person_id"] for friend in friends if friend["id"] == grace_id)

    day = client.post(
        "/api/special-days/",
        json={
            "name": "Grace day",
            "date": datetime.date.today().isoformat(),
            "count_type": "yearly",
            "person_id": person_id,
        },
        headers=ada_headers,
    )
    assert_status(day, 201)
    day_id = body(day)["id"]

    def status():
        cards = body(client.get("/api/days/?filter=all", headers=ada_headers))["days"]
        return next(card["gift_status"] for card in cards if card["id"] == day_id and card["kind"] == "special_day")

    assert status() == "none"
    idea = client.post(
        "/api/people/%s/gifts/" % person_id,
        json={"name": "Mug", "status": "idea"},
        headers=ada_headers,
    )
    assert_status(idea, 201)
    assert status() == "idea"
    bought = client.patch(
        "/api/gifts/%s/" % body(idea)["id"],
        json={"status": "bought", "price": 12, "date": datetime.date.today().isoformat()},
        headers=ada_headers,
    )
    assert_status(bought, 200)
    assert status() == "bought"

    wish = client.post(
        "/api/wishlist/",
        json={"name": "Book", "url": "https://www.amazon.com/book", "kind": "gift"},
        headers=grace_headers,
    )
    assert_status(wish, 201)
    assert body(wish)["kind"] == "gift"
    assert body(wish)["source"] == "amazon.com"
    assert "claim" not in body(wish)
    activity = client.post(
        "/api/wishlist/",
        json={"name": "Picnic", "kind": "activity"},
        headers=grace_headers,
    )
    assert_status(activity, 201)
    claimed_activity = client.post(
        "/api/wishlist/%s/claim/" % body(activity)["id"], headers=ada_headers
    )
    assert_status(claimed_activity, 400)
    claimed = client.post("/api/wishlist/%s/claim/" % body(wish)["id"], headers=ada_headers)
    assert_status(claimed, 200)
    assert claimed.get_data(as_text=True).find("by_you") != -1
    assert status() == "reserved"

    surprise = body(client.get("/api/plans/surprise/?special_day_id=%s" % day_id, headers=ada_headers))
    assert all("claim" not in item or item.get("claim") in (None, "by_you", "by_someone") for item in surprise["gifts"])
    assert any(item.get("name") == "Book" and item.get("claim") == "by_you" for item in surprise["gifts"])
    assert any(item.get("name") == "Picnic" for item in surprise["moments"])

    with client.application.app_context():
        own = Person.query.filter_by(id=person_id).first()
        own.linked_user_id = ada_id
        WishlistItem.query.filter_by(id=body(wish)["id"]).update({"user_id": ada_id, "claimed_by_id": grace_id})
        db.session.commit()
    own_surprise = body(client.get("/api/plans/surprise/?person_id=%s" % person_id, headers=ada_headers))
    assert all("claim" not in item for item in own_surprise["gifts"] if item.get("name") == "Book")


def test_wishlist_kind_filter_and_done(client):
    """
    New items are gifts. Activities can be marked done. A gift cannot.
    """
    headers, _user_id = register(client, "ada@example.com", "Ada")
    gift = client.post("/api/wishlist/", json={"name": "Pen"}, headers=headers)
    assert_status(gift, 201)
    assert body(gift)["kind"] == "gift"
    done_gift = client.patch("/api/wishlist/%s/" % body(gift)["id"], json={"done": True}, headers=headers)
    assert_status(done_gift, 400)
    activity = client.post("/api/wishlist/", json={"name": "Hike", "kind": "activity", "done": True}, headers=headers)
    assert_status(activity, 201)
    listed = body(client.get("/api/wishlist/?kind=activity", headers=headers))["items"]
    assert [item["name"] for item in listed] == ["Hike"]
    bad = client.get("/api/wishlist/?kind=trip", headers=headers)
    assert_status(bad, 400)


def test_plan_together_permissions(client):
    """
    A co-host can edit the event but cannot delete it or change roles.
    Each user has one vote per event, and a stranger cannot join.
    """
    ada_headers, ada_id = register(client, "ada@example.com", "Ada")
    grace_headers, grace_id = register(client, "grace@example.com", "Grace")
    stranger_headers, _stranger = register(client, "sam@example.com", "Sam")
    befriend(client, user(ada_headers, ada_id), user(grace_headers, grace_id))
    started = datetime.date.today() - datetime.timedelta(days=10)
    day = client.post(
        "/api/special-days/",
        json={"name": "Dinner", "date": started.isoformat(), "count_type": "countup"},
        headers=ada_headers,
    )
    assert_status(day, 201)
    day_id = body(day)["id"]
    blocked = client.post(
        "/api/special-days/%s/plan-together/" % day_id,
        json={"user_ids": [grace_id, _stranger]},
        headers=ada_headers,
    )
    assert_status(blocked, 400)
    assert body(client.get("/api/special-days/%s/" % day_id, headers=ada_headers))["event_id"] is None

    planned = client.post(
        "/api/special-days/%s/plan-together/" % day_id,
        json={"user_ids": [grace_id]},
        headers=ada_headers,
    )
    assert_status(planned, 201)
    event_id = body(planned)["id"]
    again = client.post(
        "/api/special-days/%s/plan-together/" % day_id, json={"user_ids": []}, headers=ada_headers
    )
    assert_status(again, 409)

    invites = body(client.get("/api/invitations/", headers=grace_headers))["invitations"]
    invite_id = invites[0]["id"]
    accepted = client.post("/api/invitations/%s/accept/" % invite_id, headers=grace_headers)
    assert_status(accepted, 200)
    role = client.patch(
        "/api/events/%s/invitations/%s/" % (event_id, grace_id),
        json={"role": "cohost"},
        headers=ada_headers,
    )
    assert_status(role, 200)
    edited = client.patch("/api/events/%s/" % event_id, json={"location": "Park"}, headers=grace_headers)
    assert_status(edited, 200)
    cannot_delete = client.delete("/api/events/%s/" % event_id, headers=grace_headers)
    assert_status(cannot_delete, 403)
    cannot_role = client.patch(
        "/api/events/%s/invitations/%s/" % (event_id, grace_id),
        json={"role": "guest"},
        headers=grace_headers,
    )
    assert_status(cannot_role, 403)

    task = client.post("/api/events/%s/tasks/" % event_id, json={"title": "Cake"}, headers=grace_headers)
    assert_status(task, 201)
    task_id = body(task)["id"]
    ticked = client.patch("/api/tasks/%s/" % task_id, json={"done": True}, headers=ada_headers)
    assert_status(ticked, 200)
    guest_delete = client.delete("/api/tasks/%s/" % task_id, headers=ada_headers)
    assert_status(guest_delete, 200)

    option = client.post("/api/events/%s/votes/" % event_id, json={"text": "Saturday"}, headers=ada_headers)
    assert_status(option, 201)
    other = client.post("/api/events/%s/votes/" % event_id, json={"text": "Sunday"}, headers=grace_headers)
    assert_status(other, 201)
    first = client.post("/api/vote-options/%s/vote/" % body(option)["id"], headers=ada_headers)
    assert_status(first, 200)
    moved = client.post("/api/vote-options/%s/vote/" % body(other)["id"], headers=ada_headers)
    assert_status(moved, 200)
    options = {row["text"]: row for row in body(moved)["options"]}
    assert options["Saturday"]["voted_by_me"] is False
    assert options["Saturday"]["votes"] == 0
    assert options["Sunday"]["voted_by_me"] is True
    assert options["Sunday"]["votes"] == 1
    cleared = client.post("/api/vote-options/%s/vote/" % body(other)["id"], headers=ada_headers)
    assert_status(cleared, 200)
    assert all(row["voted_by_me"] is False for row in body(cleared)["options"])

    moment = client.post(
        "/api/events/%s/moments/" % event_id, json={"title": "Toast"}, headers=grace_headers
    )
    assert_status(moment, 201)
    link = client.post("/api/events/%s/share-link/" % event_id, headers=grace_headers)
    assert_status(link, 200)
    joined = client.post("/api/events/join/", json={"code": body(link)["code"]}, headers=stranger_headers)
    assert_status(joined, 403)
    plan = body(client.get("/api/events/%s/plan/" % event_id, headers=grace_headers))
    assert plan["tasks"] == []
    assert any(item["title"] == "Toast" for item in plan["moments"])
    assert "join_code" in plan
    pending = client.get("/api/events/%s/plan/" % event_id, headers=stranger_headers)
    assert_status(pending, 403)
    missing = client.get("/api/events/99999/plan/", headers=ada_headers)
    assert_status(missing, 404)

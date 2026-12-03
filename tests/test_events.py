"""
Events, invitations and RSVP. Host-only edits, and invites limited to friends.
"""

import pytest

from helpers import assert_status, become_friends, body, me


def test_host_creates_lists_and_edits_events(client, register_and_login):
    """
    Times are UTC with a Z. The list is hosting and invited, soonest first.
    """
    headers = register_and_login(name="Ada")
    missing = client.post("/api/events/", json={"title": "Party"}, headers=headers)
    assert_status(missing, 400)
    invalid = client.post(
        "/api/events/",
        json={"title": "Party", "starts_at": "tomorrow"},
        headers=headers,
    )
    assert_status(invalid, 400)
    assert "starts_at" in body(invalid)["error"]

    later = client.post(
        "/api/events/",
        json={
            "title": "Later",
            "starts_at": "2027-08-01T18:30:00Z",
            "ends_at": "2027-08-01T21:00:00Z",
            "location": "Park",
            "description": "Bring a blanket",
        },
        headers=headers,
    )
    assert_status(later, 201)
    sooner = client.post(
        "/api/events/",
        json={"title": "Sooner", "starts_at": "2027-07-01T09:00:00Z"},
        headers=headers,
    )
    assert_status(sooner, 201)
    created = body(later)
    assert created["title"] == "Later"
    assert created["starts_at"] == "2027-08-01T18:30:00Z"
    assert created["ends_at"] == "2027-08-01T21:00:00Z"
    assert created["location"] == "Park"
    assert created["description"] == "Bring a blanket"
    assert created["honoree"] is None
    assert created["host"] == {"id": me(client, headers)["id"], "name": "Ada"}
    assert created["invitations"] == []

    listed = body(client.get("/api/events/", headers=headers))
    assert listed["invited"] == []
    assert [event["title"] for event in listed["hosting"]] == ["Sooner", "Later"]
    assert listed["hosting"][0]["starts_at"] == "2027-07-01T09:00:00Z"

    empty = client.patch("/api/events/%s/" % created["id"], json={"title": ""}, headers=headers)
    assert_status(empty, 400)
    still = body(client.get("/api/events/%s/" % created["id"], headers=headers))
    assert still["title"] == "Later"

    edited = client.patch(
        "/api/events/%s/" % created["id"],
        json={"location": None, "description": "Indoors if it rains", "ends_at": None},
        headers=headers,
    )
    assert_status(edited, 200)
    assert body(edited)["location"] is None
    assert body(edited)["ends_at"] is None
    assert body(edited)["description"] == "Indoors if it rains"

    rejected = client.patch(
        "/api/events/%s/" % created["id"],
        json={"starts_at": "not-a-time"},
        headers=headers,
    )
    assert_status(rejected, 400)
    assert body(client.get("/api/events/%s/" % created["id"], headers=headers))["starts_at"] == "2027-08-01T18:30:00Z"

    missing_event = client.get("/api/events/9999/", headers=headers)
    assert_status(missing_event, 404)


def test_only_the_host_can_change_an_event_and_only_friends_are_invited(client, register_and_login):
    """
    Invites take a list of friend ids. Guests RSVP going, maybe or declined.
    """
    host = register_and_login(name="Ada")
    guest = register_and_login(name="Grace")
    stranger = register_and_login(name="Lin")
    become_friends(client, host, guest)
    host_id = me(client, host)["id"]
    guest_id = me(client, guest)["id"]
    stranger_id = me(client, stranger)["id"]

    created = client.post(
        "/api/events/",
        json={"title": "Dinner", "starts_at": "2027-09-01T19:00:00Z", "location": "Ada's"},
        headers=host,
    )
    assert_status(created, 201)
    event_id = body(created)["id"]

    for headers in (guest, stranger):
        assert_status(client.get("/api/events/%s/" % event_id, headers=headers), 403)
        assert_status(client.patch("/api/events/%s/" % event_id, json={"title": "Nope"}, headers=headers), 403)
        assert_status(client.delete("/api/events/%s/" % event_id, headers=headers), 403)

    not_a_friend = client.post(
        "/api/events/%s/invitations/" % event_id,
        json={"user_ids": [stranger_id]},
        headers=host,
    )
    assert_status(not_a_friend, 400)
    assert body(not_a_friend)["error"] == "You can only invite your friends"
    yourself = client.post(
        "/api/events/%s/invitations/" % event_id,
        json={"user_ids": [host_id]},
        headers=host,
    )
    assert_status(yourself, 400)
    missing_user = client.post(
        "/api/events/%s/invitations/" % event_id,
        json={"user_ids": [9999]},
        headers=host,
    )
    assert_status(missing_user, 404)
    missing_list = client.post(
        "/api/events/%s/invitations/" % event_id,
        json={"user_id": guest_id},
        headers=host,
    )
    assert_status(missing_list, 400)

    invited = client.post(
        "/api/events/%s/invitations/" % event_id,
        json={"user_ids": [guest_id]},
        headers=host,
    )
    assert_status(invited, 201)
    invitation = body(invited)["invitations"][0]
    assert invitation == {"user": {"id": guest_id, "name": "Grace"}, "status": "pending"}

    again = client.post(
        "/api/events/%s/invitations/" % event_id,
        json={"user_ids": [guest_id]},
        headers=host,
    )
    assert_status(again, 409)

    visible = body(client.get("/api/events/%s/" % event_id, headers=guest))
    assert visible["title"] == "Dinner"
    assert "honoree" not in visible
    assert visible["host"]["id"] == host_id

    assert body(client.get("/api/events/", headers=guest))["invited"][0]["id"] == event_id
    bad_rsvp = client.post(
        "/api/events/%s/rsvp/" % event_id,
        json={"status": "accepted"},
        headers=guest,
    )
    assert_status(bad_rsvp, 400)

    going = client.post(
        "/api/events/%s/rsvp/" % event_id,
        json={"status": "going"},
        headers=guest,
    )
    assert_status(going, 200)
    assert body(going)["status"] == "going"
    assert body(going)["user"]["id"] == guest_id
    maybe = client.post(
        "/api/events/%s/rsvp/" % event_id,
        json={"status": "maybe"},
        headers=guest,
    )
    assert_status(maybe, 200)
    assert body(maybe)["status"] == "maybe"

    not_invited = client.post(
        "/api/events/%s/rsvp/" % event_id,
        json={"status": "going"},
        headers=stranger,
    )
    assert_status(not_invited, 403)

    left = client.post(
        "/api/events/%s/rsvp/" % event_id,
        json={"status": "declined"},
        headers=guest,
    )
    assert_status(left, 200)
    assert body(left)["status"] == "declined"
    assert body(client.get("/api/events/", headers=guest))["invited"] == []
    closed = client.get("/api/events/%s/" % event_id, headers=guest)
    assert_status(closed, 403)
    assert body(closed)["error"] == "You are not part of this event"

    reinvited = client.post(
        "/api/events/%s/invitations/" % event_id,
        json={"user_ids": [guest_id]},
        headers=host,
    )
    assert_status(reinvited, 201)
    assert body(reinvited)["invitations"][0]["status"] == "pending"

    removed = client.delete(
        "/api/events/%s/invitations/%s/" % (event_id, guest_id),
        headers=host,
    )
    assert_status(removed, 200)
    assert body(removed)["invitations"] == []
    assert body(removed)["title"] == "Dinner"

    missing_guest = client.delete(
        "/api/events/%s/invitations/%s/" % (event_id, stranger_id),
        headers=host,
    )
    assert_status(missing_guest, 404)

    deleted = client.delete("/api/events/%s/" % event_id, headers=host)
    assert_status(deleted, 200)
    assert body(deleted)["title"] == "Dinner"
    assert_status(client.get("/api/events/%s/" % event_id, headers=host), 404)


def test_a_linked_honoree_never_sees_the_surprise(client, register_and_login):
    """
    When the honoree is an app friend, that friend cannot see the event
    """
    host = register_and_login(name="Ada")
    guest = register_and_login(name="Grace")
    become_friends(client, host, guest)
    guest_id = me(client, guest)["id"]
    person_id = body(client.get("/api/people/", headers=host))["people"][0]["id"]

    created = client.post(
        "/api/events/",
        json={
            "title": "Surprise",
            "starts_at": "2027-04-01T18:00:00Z",
            "honoree_person_id": person_id,
        },
        headers=host,
    )
    assert_status(created, 201)
    event_id = body(created)["id"]
    assert body(created)["honoree"] == {"id": person_id, "name": "Grace"}

    invited = client.post(
        "/api/events/%s/invitations/" % event_id,
        json={"user_ids": [guest_id]},
        headers=host,
    )
    assert_status(invited, 201)
    hidden = client.get("/api/events/%s/" % event_id, headers=guest)
    assert_status(hidden, 404)
    assert body(client.get("/api/events/", headers=guest))["invited"] == []
    rsvp = client.post(
        "/api/events/%s/rsvp/" % event_id,
        json={"status": "going"},
        headers=guest,
    )
    assert_status(rsvp, 404)

    other = register_and_login(name="Lin")
    missing_contact = client.post(
        "/api/events/",
        json={"title": "Nope", "starts_at": "2027-04-02T18:00:00Z", "honoree_person_id": 9999},
        headers=other,
    )
    assert_status(missing_contact, 404)


def test_removing_a_friend_removes_invitations(client, register_and_login):
    """
    Ending a friendship deletes pending, going and maybe invitations both ways
    """
    host = register_and_login(name="Ada")
    guest = register_and_login(name="Grace")
    become_friends(client, host, guest)
    host_id = me(client, host)["id"]
    guest_id = me(client, guest)["id"]

    created = client.post(
        "/api/events/",
        json={"title": "Picnic", "starts_at": "2027-05-01T12:00:00Z"},
        headers=host,
    )
    event_id = body(created)["id"]
    assert_status(client.post(
        "/api/events/%s/invitations/" % event_id,
        json={"user_ids": [guest_id]},
        headers=host,
    ), 201)
    assert_status(client.post(
        "/api/events/%s/rsvp/" % event_id,
        json={"status": "going"},
        headers=guest,
    ), 200)

    other = client.post(
        "/api/events/",
        json={"title": "Grace's dinner", "starts_at": "2027-05-02T18:00:00Z"},
        headers=guest,
    )
    assert_status(client.post(
        "/api/events/%s/invitations/" % body(other)["id"],
        json={"user_ids": [host_id]},
        headers=guest,
    ), 201)

    removed = client.delete("/api/friends/%s/" % guest_id, headers=host)
    assert_status(removed, 200)
    assert body(removed)["message"] == "Removed"
    picnic = body(client.get("/api/events/%s/" % event_id, headers=host))
    assert picnic["invitations"] == []
    assert body(client.get("/api/events/", headers=guest))["invited"] == []
    again = client.post(
        "/api/events/%s/invitations/" % event_id,
        json={"user_ids": [guest_id]},
        headers=host,
    )
    assert_status(again, 400)
    assert body(again)["error"] == "You can only invite your friends"


def test_event_text_fields_must_be_strings(client, register_and_login):
    """
    title, location and description have to be strings
    """
    headers = register_and_login()
    response = client.post(
        "/api/events/",
        json={"title": ["Party"], "starts_at": "2027-06-01T18:00:00Z"},
        headers=headers,
    )
    assert_status(response, 400)
    assert "string" in body(response)["error"]


@pytest.mark.parametrize(
    "starts_at",
    ["2027-06-01T18:00:00", "2027-06-01T18:00:00+00:00", "2027-06-01"],
)
def test_starts_at_requires_a_utc_z_suffix(client, register_and_login, starts_at):
    """
    starts_at must be YYYY-MM-DDTHH:MM:SSZ
    """
    headers = register_and_login()
    response = client.post(
        "/api/events/",
        json={"title": "Party", "starts_at": starts_at},
        headers=headers,
    )
    assert_status(response, 400)

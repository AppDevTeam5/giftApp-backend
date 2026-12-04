"""
Events and invitations. Host-only actions, and invites limited to friends.
"""

import pytest

from helpers import assert_status, become_friends, body, days_from_today, me


def test_host_creates_lists_and_edits_events(client, register_and_login):
    """
    The host gets a full event back, and the list is the short form, soonest first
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
            "starts_at": "2027-08-01T18:30:00",
            "location": "Park",
            "description": "Bring a blanket",
        },
        headers=headers,
    )
    assert_status(later, 201)
    sooner = client.post(
        "/api/events/",
        json={"title": "Sooner", "starts_at": "2027-07-01T09:00:00"},
        headers=headers,
    )
    assert_status(sooner, 201)
    created = body(later)
    assert created["title"] == "Later"
    assert created["starts_at"] == "2027-08-01T18:30:00"
    assert created["location"] == "Park"
    assert created["description"] == "Bring a blanket"
    assert created["host"] == {"id": me(client, headers)["id"], "name": "Ada"}
    assert created["invitations"] == []

    listed = body(client.get("/api/events/", headers=headers))
    assert listed["going"] == []
    assert listed["hosting"] == [
        {"id": body(sooner)["id"], "title": "Sooner", "starts_at": "2027-07-01T09:00:00"},
        {"id": created["id"], "title": "Later", "starts_at": "2027-08-01T18:30:00"},
    ]

    empty = client.patch("/api/events/%s/" % created["id"], json={"title": ""}, headers=headers)
    assert_status(empty, 400)
    still = body(client.get("/api/events/%s/" % created["id"], headers=headers))
    assert still["title"] == "Later"

    edited = client.patch(
        "/api/events/%s/" % created["id"],
        json={"location": None, "description": "Indoors if it rains"},
        headers=headers,
    )
    assert_status(edited, 200)
    assert body(edited)["location"] is None
    assert body(edited)["description"] == "Indoors if it rains"
    assert body(edited)["title"] == "Later"

    rejected = client.patch(
        "/api/events/%s/" % created["id"],
        json={"starts_at": "not-a-time"},
        headers=headers,
    )
    assert_status(rejected, 400)
    assert body(client.get("/api/events/%s/" % created["id"], headers=headers))["starts_at"] == "2027-08-01T18:30:00"

    missing_event = client.get("/api/events/9999/", headers=headers)
    assert_status(missing_event, 404)


def test_only_the_host_can_change_an_event_and_only_friends_are_invited(client, register_and_login):
    """
    Guests can read an event they were invited to. They cannot edit, delete or invite.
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
        json={"title": "Dinner", "starts_at": "2027-09-01T19:00:00", "location": "Ada's"},
        headers=host,
    )
    assert_status(created, 201)
    event_id = body(created)["id"]

    for headers in (guest, stranger):
        assert_status(client.get("/api/events/%s/" % event_id, headers=headers), 403)
        assert_status(client.patch("/api/events/%s/" % event_id, json={"title": "Nope"}, headers=headers), 403)
        assert_status(client.delete("/api/events/%s/" % event_id, headers=headers), 403)
        invited = client.post(
            "/api/events/%s/invitations/" % event_id,
            json={"user_id": stranger_id},
            headers=headers,
        )
        assert_status(invited, 403)

    not_a_friend = client.post(
        "/api/events/%s/invitations/" % event_id,
        json={"user_id": stranger_id},
        headers=host,
    )
    assert_status(not_a_friend, 403)
    assert body(not_a_friend)["error"] == "You can only invite your friends"
    yourself = client.post(
        "/api/events/%s/invitations/" % event_id,
        json={"user_id": host_id},
        headers=host,
    )
    assert_status(yourself, 400)
    missing_user = client.post(
        "/api/events/%s/invitations/" % event_id,
        json={"user_id": 9999},
        headers=host,
    )
    assert_status(missing_user, 404)

    invited = client.post(
        "/api/events/%s/invitations/" % event_id,
        json={"user_id": guest_id},
        headers=host,
    )
    assert_status(invited, 201)
    invitation = body(invited)
    assert invitation["status"] == "pending"
    assert invitation["receiver"] == {"id": guest_id, "name": "Grace"}

    again = client.post(
        "/api/events/%s/invitations/" % event_id,
        json={"user_id": guest_id},
        headers=host,
    )
    assert_status(again, 409)

    visible = body(client.get("/api/events/%s/" % event_id, headers=guest))
    assert visible["title"] == "Dinner"
    assert visible["host"]["id"] == host_id
    assert len(visible["invitations"]) == 1

    # A pending guest is not "going", and cannot invite someone else.
    assert body(client.get("/api/events/", headers=guest))["going"] == []
    assert_status(client.post(
        "/api/events/%s/invitations/" % event_id,
        json={"user_id": stranger_id},
        headers=guest,
    ), 403)

    accepted = client.post("/api/invitations/%s/accept/" % invitation["id"], headers=guest)
    assert_status(accepted, 200)
    assert body(accepted)["status"] == "accepted"
    assert body(accepted)["event"]["title"] == "Dinner"
    going = body(client.get("/api/events/", headers=guest))["going"]
    assert [event["id"] for event in going] == [event_id]

    # The host still cannot be edited by the guest after they accept.
    assert_status(client.patch("/api/events/%s/" % event_id, json={"title": "Mine"}, headers=guest), 403)
    assert body(client.get("/api/events/%s/" % event_id, headers=host))["title"] == "Dinner"

    left = client.post("/api/invitations/%s/decline/" % invitation["id"], headers=guest)
    assert_status(left, 200)
    assert body(left)["status"] == "declined"
    assert body(client.get("/api/events/", headers=guest))["going"] == []
    # A declined guest is no longer part of the event.
    closed = client.get("/api/events/%s/" % event_id, headers=guest)
    assert_status(closed, 403)
    assert body(closed)["error"] == "You are not part of this event"

    reinvited = client.post(
        "/api/events/%s/invitations/" % event_id,
        json={"user_id": guest_id},
        headers=host,
    )
    assert_status(reinvited, 200)
    assert body(reinvited)["status"] == "pending"

    removed = client.delete(
        "/api/events/%s/invitations/%s/" % (event_id, guest_id),
        headers=host,
    )
    assert_status(removed, 200)
    assert body(removed)["receiver"]["id"] == guest_id
    assert_status(client.get("/api/events/%s/" % event_id, headers=guest), 403)
    missing_invite = client.delete(
        "/api/events/%s/invitations/%s/" % (event_id, stranger_id),
        headers=host,
    )
    assert_status(missing_invite, 404)

    # Only the host deletes the event. A guest who is not invited gets 403,
    # and once it is gone everyone gets 404.
    assert_status(client.delete("/api/events/%s/" % event_id, headers=guest), 403)
    deleted = client.delete("/api/events/%s/" % event_id, headers=host)
    assert_status(deleted, 200)
    assert body(deleted)["title"] == "Dinner"
    assert_status(client.get("/api/events/%s/" % event_id, headers=host), 404)


def test_invitation_list_filters_and_orders_by_start_time(client, register_and_login):
    """
    A user can list the invitations they received.

    The route comment says "newest event first", but the code sorts by
    starts_at ascending, so the soonest event is first.
    """
    host = register_and_login(name="Ada")
    guest = register_and_login(name="Grace")
    other = register_and_login(name="Lin")
    become_friends(client, host, guest)
    guest_id = me(client, guest)["id"]

    def invite(title, day):
        """
        Hosts an event and invites Grace. Returns the invitation id.
        """
        event = client.post(
            "/api/events/",
            json={"title": title, "starts_at": "%sT12:00:00" % day.isoformat()},
            headers=host,
        )
        assert_status(event, 201)
        invited = client.post(
            "/api/events/%s/invitations/" % body(event)["id"],
            json={"user_id": guest_id},
            headers=host,
        )
        assert_status(invited, 201)
        return body(invited)["id"]

    later_id = invite("Later", days_from_today(10))
    sooner_id = invite("Sooner", days_from_today(2))
    assert_status(
        client.post("/api/invitations/%s/accept/" % sooner_id, headers=guest),
        200,
    )

    listed = body(client.get("/api/invitations/", headers=guest))["invitations"]
    assert [item["id"] for item in listed] == [sooner_id, later_id]
    assert [item["event"]["title"] for item in listed] == ["Sooner", "Later"]
    assert [item["status"] for item in listed] == ["accepted", "pending"]

    pending = body(client.get("/api/invitations/?status=pending", headers=guest))["invitations"]
    assert [item["id"] for item in pending] == [later_id]
    accepted = body(client.get("/api/invitations/?status=accepted", headers=guest))["invitations"]
    assert [item["id"] for item in accepted] == [sooner_id]

    bad_status = client.get("/api/invitations/?status=maybe", headers=guest)
    assert_status(bad_status, 400)

    # Someone else cannot answer Grace's invitation.
    stolen = client.post("/api/invitations/%s/accept/" % later_id, headers=other)
    assert_status(stolen, 403)
    missing = client.post("/api/invitations/9999/decline/", headers=guest)
    assert_status(missing, 404)
    assert body(client.get("/api/invitations/", headers=host))["invitations"] == []


def test_removing_a_friend_removes_invitations(client, register_and_login):
    """
    Ending a friendship deletes pending and accepted invitations in both directions
    """
    host = register_and_login(name="Ada")
    guest = register_and_login(name="Grace")
    become_friends(client, host, guest)
    guest_id = me(client, guest)["id"]
    host_id = me(client, host)["id"]

    event = client.post(
        "/api/events/",
        json={"title": "Picnic", "starts_at": "2027-05-01T12:00:00"},
        headers=host,
    )
    assert_status(event, 201)
    event_id = body(event)["id"]
    invited = client.post(
        "/api/events/%s/invitations/" % event_id,
        json={"user_id": guest_id},
        headers=host,
    )
    assert_status(invited, 201)
    assert_status(
        client.post("/api/invitations/%s/accept/" % body(invited)["id"], headers=guest),
        200,
    )

    other = client.post(
        "/api/events/",
        json={"title": "Grace's dinner", "starts_at": "2027-05-02T18:00:00"},
        headers=guest,
    )
    assert_status(other, 201)
    pending = client.post(
        "/api/events/%s/invitations/" % body(other)["id"],
        json={"user_id": host_id},
        headers=guest,
    )
    assert_status(pending, 201)

    removed = client.delete("/api/friends/%s/" % guest_id, headers=host)
    assert_status(removed, 200)
    closed = client.get("/api/events/%s/" % event_id, headers=guest)
    assert_status(closed, 403)
    assert body(client.get("/api/events/", headers=guest))["going"] == []
    assert body(client.get("/api/invitations/", headers=guest))["invitations"] == []
    assert body(client.get("/api/invitations/", headers=host))["invitations"] == []

    again = client.post(
        "/api/events/%s/invitations/" % event_id,
        json={"user_id": guest_id},
        headers=host,
    )
    assert_status(again, 403)
    assert body(again)["error"] == "You can only invite your friends"


def test_event_text_fields_must_be_strings(client, register_and_login):
    """
    title, location and description have to be strings
    """
    headers = register_and_login()
    response = client.post(
        "/api/events/",
        json={"title": ["Party"], "starts_at": "2027-06-01T18:00:00"},
        headers=headers,
    )
    assert_status(response, 400)
    assert "string" in body(response)["error"]


@pytest.mark.parametrize(
    "starts_at",
    ["2027-06-01T18:00:00Z", "2027-06-01T18:00:00+00:00", "2027-06-01"],
)
def test_starts_at_rejects_zones_and_date_only(client, register_and_login, starts_at):
    """
    starts_at must be YYYY-MM-DDTHH:MM:SS with no time-zone suffix
    """
    headers = register_and_login()
    response = client.post(
        "/api/events/",
        json={"title": "Party", "starts_at": starts_at},
        headers=headers,
    )
    assert_status(response, 400)

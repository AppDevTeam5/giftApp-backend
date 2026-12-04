"""
Upcoming reminders and personal special days.
"""

import datetime

import pytest

from db import SpecialDay, db
from helpers import assert_status, become_friends, body, days_from_today, me


def _event(client, headers, title, day):
    """
    Creates an event on `day` and returns its id
    """
    response = client.post(
        "/api/events/",
        json={"title": title, "starts_at": "%sT12:00:00" % day.isoformat()},
        headers=headers,
    )
    assert_status(response, 201)
    return body(response)["id"]


def test_upcoming_window(client, register_and_login, app):
    """
    The default window is 30 days and includes birthdays, special days,
    festivals, hosted events and accepted invitations only
    """
    grace_birthday = days_from_today(50)
    ada = register_and_login(name="Ada")
    grace = register_and_login(
        name="Grace",
        birth_month=grace_birthday.month,
        birth_day=grace_birthday.day,
    )
    become_friends(client, ada, grace)
    ada_id = me(client, ada)["id"]

    soon_birthday = days_from_today(5)
    far_birthday = days_from_today(40)
    assert_status(client.post(
        "/api/people/",
        json={"name": "Sam", "birth_month": soon_birthday.month, "birth_day": soon_birthday.day},
        headers=ada,
    ), 201)
    assert_status(client.post(
        "/api/people/",
        json={"name": "Far", "birth_month": far_birthday.month, "birth_day": far_birthday.day},
        headers=ada,
    ), 201)

    anniversary = days_from_today(2)
    created = client.post(
        "/api/special-days/",
        json={"name": "Anniversary", "date": anniversary.isoformat(), "recurring": True},
        headers=ada,
    )
    assert_status(created, 201)
    anniversary_id = body(created)["id"]
    assert_status(client.post(
        "/api/special-days/",
        json={"name": "Grace only", "date": anniversary.isoformat()},
        headers=grace,
    ), 201)

    festival_day = days_from_today(3)
    with app.app_context():
        festival = SpecialDay(
            user_id=None,
            name="Test Festival",
            date=festival_day,
            recurring=True,
        )
        db.session.add(festival)
        db.session.commit()
        festival_id = festival.id

    hosted_id = _event(client, ada, "Hosted soon", days_from_today(1))
    edge_id = _event(client, ada, "Hosted edge", days_from_today(30))
    _event(client, ada, "Hosted later", days_from_today(31))
    _event(client, ada, "Hosted past", days_from_today(-1))
    pending_id = _event(client, grace, "Pending party", days_from_today(6))
    accepted_id = _event(client, grace, "Accepted party", days_from_today(4))
    declined_id = _event(client, grace, "Declined party", days_from_today(7))

    invitations = {}
    for event_id in (pending_id, accepted_id, declined_id):
        invited = client.post(
            "/api/events/%s/invitations/" % event_id,
            json={"user_id": ada_id},
            headers=grace,
        )
        assert_status(invited, 201)
        invitations[event_id] = body(invited)["id"]
    assert_status(
        client.post("/api/invitations/%s/accept/" % invitations[accepted_id], headers=ada),
        200,
    )
    assert_status(
        client.post("/api/invitations/%s/decline/" % invitations[declined_id], headers=ada),
        200,
    )

    upcoming = body(client.get("/api/upcoming/", headers=ada))["upcoming"]
    expected = [
        ("event", "Hosted soon", days_from_today(1), hosted_id),
        ("special_day", "Anniversary", anniversary, anniversary_id),
        ("festival", "Test Festival", festival_day, festival_id),
        ("event", "Accepted party", days_from_today(4), accepted_id),
        ("birthday", "Sam's birthday", soon_birthday, None),
        ("event", "Hosted edge", days_from_today(30), edge_id),
    ]
    assert [(item["kind"], item["name"], item["date"]) for item in upcoming] == [
        (kind, name, when.isoformat()) for kind, name, when, _event_id in expected
    ]
    assert upcoming[0]["days_left"] == 1
    assert upcoming[0]["event_id"] == hosted_id
    assert upcoming[1]["special_day_id"] == anniversary_id
    assert upcoming[2]["special_day_id"] == festival_id
    assert "person_id" in upcoming[4]

    shorter = body(client.get("/api/upcoming/?days=4", headers=ada))["upcoming"]
    assert [item["name"] for item in shorter] == [
        "Hosted soon",
        "Anniversary",
        "Test Festival",
        "Accepted party",
    ]


def test_upcoming_day_bounds(client, register_and_login):
    """
    days=0 is today only; 366 is allowed; negative and 367 are 400
    """
    headers = register_and_login()
    today = client.post(
        "/api/special-days/",
        json={"name": "Today", "date": datetime.date.today().isoformat(), "recurring": False},
        headers=headers,
    )
    assert_status(today, 201)
    tomorrow = days_from_today(1)
    assert_status(client.post(
        "/api/special-days/",
        json={"name": "Tomorrow", "date": tomorrow.isoformat(), "recurring": False},
        headers=headers,
    ), 201)

    only_today = body(client.get("/api/upcoming/?days=0", headers=headers))["upcoming"]
    assert [item["name"] for item in only_today] == ["Today"]
    assert only_today[0]["days_left"] == 0

    assert_status(client.get("/api/upcoming/?days=366", headers=headers), 200)
    too_wide = client.get("/api/upcoming/?days=367", headers=headers)
    assert_status(too_wide, 400)
    negative = client.get("/api/upcoming/?days=-1", headers=headers)
    assert_status(negative, 400)
    assert body(negative)["error"] == "days must be a number from 0 to 366"


def test_upcoming_can_browse_an_earlier_month(client, register_and_login, app):
    year = datetime.date.today().year - 1
    owner = register_and_login(name="Ada")
    friend = register_and_login(name="Riley", birth_month=12, birth_day=9)
    outsider = register_and_login(name="Morgan")
    become_friends(client, owner, friend)
    with app.app_context():
        db.session.add(SpecialDay(name="Christmas", date=datetime.date(year, 12, 25), recurring=True))
        db.session.commit()

    for headers, name, day in [
        (owner, "Pancake party", "06"),
        (outsider, "Private occasion", "07"),
    ]:
        response = client.post(
            "/api/special-days/", headers=headers,
            json={"name": name, "date": f"{year}-12-{day}", "recurring": False},
        )
        assert_status(response, 201)
    response = client.get(f"/api/upcoming/?start={year}-12-01&days=30", headers=owner)
    assert_status(response, 200)
    data = body(response)
    assert data["start"] == f"{year}-12-01"
    assert [(entry["kind"], entry["date"]) for entry in data["upcoming"]] == [
        ("special_day", f"{year}-12-06"),
        ("birthday", f"{year}-12-09"),
        ("festival", f"{year}-12-25"),
    ]


@pytest.mark.parametrize("start", ["", "2026-02-30", "20261201", "9999-12-31"])
def test_upcoming_rejects_invalid_start(client, register_and_login, start):
    response = client.get("/api/upcoming/", query_string={"start": start}, headers=register_and_login())
    assert_status(response, 400)


@pytest.mark.parametrize("value", ["abc", "", "3.5"])
def test_upcoming_rejects_invalid_days(client, register_and_login, value):
    """
    A days value that is not a whole number is a 400
    """
    headers = register_and_login()
    response = client.get("/api/upcoming/?days=%s" % value, headers=headers)
    assert_status(response, 400)


def test_feb29_birthday_moves_to_feb28_in_a_common_year(client, register_and_login):
    """
    A Feb 29 birthday is shown on Feb 28 when that year is not a leap year
    """
    headers = register_and_login()
    assert_status(client.post(
        "/api/people/",
        json={"name": "Leap", "birth_month": 2, "birth_day": 29},
        headers=headers,
    ), 201)

    def on(year):
        """
        Feb 29 in a leap year, otherwise Feb 28
        """
        leap = year % 4 == 0 and (year % 100 != 0 or year % 400 == 0)
        return datetime.date(year, 2, 29 if leap else 28)

    today = datetime.date.today()
    expected = on(today.year)
    if expected < today:
        expected = on(today.year + 1)

    upcoming = body(client.get("/api/upcoming/?days=366", headers=headers))["upcoming"]
    match = [item for item in upcoming if item["name"] == "Leap's birthday"]
    assert len(match) == 1
    assert match[0]["date"] == expected.isoformat()
    assert match[0]["kind"] == "birthday"


def test_special_day_occurrences_and_ownership(client, register_and_login, app):
    """
    Recurring days repeat by month and day. Users only delete their own rows,
    and shared festivals are visible but not deletable.
    """
    ada = register_and_login()
    grace = register_and_login()
    soon = days_from_today(2)
    if soon.month == 2 and soon.day == 29:
        soon = days_from_today(3)
    last_year = datetime.date(soon.year - 1, soon.month, soon.day)
    recurring = client.post(
        "/api/special-days/",
        json={"name": "Repeats", "date": last_year.isoformat(), "recurring": True},
        headers=ada,
    )
    assert_status(recurring, 201)
    past = client.post(
        "/api/special-days/",
        json={"name": "Already happened", "date": days_from_today(-1).isoformat(), "recurring": False},
        headers=ada,
    )
    assert_status(past, 201)

    upcoming = body(client.get("/api/upcoming/?days=30", headers=ada))["upcoming"]
    assert [item["name"] for item in upcoming] == ["Repeats"]
    assert upcoming[0]["date"] == soon.isoformat()

    missing = client.post("/api/special-days/", json={"name": "No date"}, headers=ada)
    assert_status(missing, 400)
    bad_date = client.post(
        "/api/special-days/",
        json={"name": "Nope", "date": "2026-02-31"},
        headers=ada,
    )
    assert_status(bad_date, 400)
    bad_flag = client.post(
        "/api/special-days/",
        json={"name": "Nope", "date": "2026-04-01", "recurring": "yes"},
        headers=ada,
    )
    assert_status(bad_flag, 400)

    kickoff = client.post(
        "/api/special-days/",
        json={"name": "Kickoff", "date": "2027-01-15", "recurring": False},
        headers=ada,
    )
    assert_status(kickoff, 201)
    assert body(kickoff)["recurring"] is False
    assert body(kickoff)["shared"] is False
    spring = client.post(
        "/api/special-days/",
        json={"name": "Spring", "date": "2020-03-01"},
        headers=ada,
    )
    assert_status(spring, 201)
    assert body(spring)["recurring"] is True
    secret = client.post(
        "/api/special-days/",
        json={"name": "Secret", "date": "2026-04-01"},
        headers=grace,
    )
    assert_status(secret, 201)

    with app.app_context():
        festival = SpecialDay(
            user_id=None,
            name="Shared June",
            date=datetime.date(2026, 6, 1),
            recurring=True,
        )
        db.session.add(festival)
        db.session.commit()
        festival_id = festival.id

    listed = body(client.get("/api/special-days/", headers=ada))["special_days"]
    # Sorted by month and day of the stored date, not by the calendar year.
    month_day = [day["date"][5:10] for day in listed]
    assert month_day == sorted(month_day)
    by_name = {day["name"]: day for day in listed}
    assert "Secret" not in by_name
    assert by_name["Shared June"]["shared"] is True
    assert by_name["Shared June"]["date"] == "2026-06-01"
    assert by_name["Kickoff"]["shared"] is False
    assert by_name["Kickoff"]["date"] == "2027-01-15"
    assert by_name["Spring"]["date"] == "2020-03-01"
    # January is listed before March even though the March row is from 2020.
    assert listed.index(by_name["Kickoff"]) < listed.index(by_name["Spring"])
    assert listed.index(by_name["Spring"]) < listed.index(by_name["Shared June"])

    forbidden = client.delete("/api/special-days/%s/" % body(secret)["id"], headers=ada)
    assert_status(forbidden, 404)
    festival_delete = client.delete("/api/special-days/%s/" % festival_id, headers=ada)
    assert_status(festival_delete, 404)
    missing_day = client.delete("/api/special-days/9999/", headers=ada)
    assert_status(missing_day, 404)

    removed = client.delete("/api/special-days/%s/" % body(spring)["id"], headers=ada)
    assert_status(removed, 200)
    assert body(removed)["name"] == "Spring"
    left = [day["name"] for day in body(client.get("/api/special-days/", headers=ada))["special_days"]]
    assert "Spring" not in left
    assert "Shared June" in left
    grace_list = [day["name"] for day in body(client.get("/api/special-days/", headers=grace))["special_days"]]
    assert "Secret" in grace_list
    assert "Kickoff" not in grace_list
    assert "Shared June" in grace_list

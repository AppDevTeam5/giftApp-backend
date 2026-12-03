"""
Gifts and the yearly budget summary.
"""

import datetime

from helpers import assert_status, body


def test_budget_totals_per_person_and_over_budget_flags(client, register_and_login):
    """
    Bought and given gifts count toward this year's totals; ideas and other years do not
    """
    headers = register_and_login()
    assert_status(client.patch("/api/me/", json={"yearly_budget": 100}, headers=headers), 200)
    today = datetime.date.today()
    this_year = today.isoformat()
    last_year = datetime.date(today.year - 1, 6, 1).isoformat()

    def add_person(name, budget):
        """
        Creates a contact and returns its id
        """
        payload = {"name": name, "birth_month": 4, "birth_day": 4}
        if budget is not None:
            payload["budget"] = budget
        response = client.post("/api/people/", json=payload, headers=headers)
        assert_status(response, 201)
        return body(response)["id"]

    alex = add_person("Alex", 40)
    blake = add_person("Blake", None)
    cam = add_person("Cam", 20)

    def add_gift(person_id, name, price, status, date):
        """
        Adds a gift and returns the response JSON
        """
        payload = {"name": name, "price": price, "status": status}
        if date is not None:
            payload["date"] = date
        response = client.post("/api/people/%s/gifts/" % person_id, json=payload, headers=headers)
        assert_status(response, 201)
        return body(response)

    idea = add_gift(alex, "Someday", 999, "idea", None)
    assert "person_over_budget" not in idea
    assert idea["date"] is None

    # Spent equal to the budget is not over budget.
    exact = add_gift(alex, "Scarf", 40, "bought", this_year)
    assert exact["person_over_budget"] is False
    assert exact["over_yearly_budget"] is False
    assert exact["person"]["name"] == "Alex"

    over_person = add_gift(alex, "Book", 10, "given", this_year)
    assert over_person["person_over_budget"] is True
    assert over_person["over_yearly_budget"] is False

    over_year = add_gift(blake, "Tickets", 60, "bought", this_year)
    assert over_year["person_over_budget"] is False
    assert over_year["over_yearly_budget"] is True

    summary = body(client.get("/api/budget/", headers=headers))
    assert summary["year"] == today.year
    assert summary["yearly_budget"] == 100
    assert summary["spent"] == 110
    assert summary["remaining"] == -10
    assert summary["over_budget"] is True
    assert [row["person"]["name"] for row in summary["people"]] == ["Blake", "Alex", "Cam"]

    by_name = {row["person"]["name"]: row for row in summary["people"]}
    assert by_name["Alex"]["budget"] == 40
    assert by_name["Alex"]["spent"] == 50
    assert by_name["Alex"]["remaining"] == -10
    assert by_name["Alex"]["over_budget"] is True
    assert by_name["Blake"]["budget"] is None
    assert by_name["Blake"]["spent"] == 60
    assert by_name["Blake"]["remaining"] is None
    assert by_name["Blake"]["over_budget"] is False
    assert by_name["Cam"]["spent"] == 0
    assert by_name["Cam"]["remaining"] == 20
    assert by_name["Cam"]["over_budget"] is False

    old = add_gift(alex, "Last year", 70, "bought", last_year)
    assert old["over_yearly_budget"] is False
    unchanged = body(client.get("/api/budget/?year=%s" % today.year, headers=headers))
    assert unchanged["spent"] == 110

    previous = body(client.get("/api/budget/?year=%s" % (today.year - 1), headers=headers))
    assert previous["spent"] == 70
    assert previous["remaining"] == 30
    assert previous["over_budget"] is False
    previous_names = [row["person"]["name"] for row in previous["people"]]
    assert previous_names == ["Alex", "Cam"]
    assert previous["people"][0]["over_budget"] is True

    deleted = client.delete("/api/gifts/%s/" % over_year["id"], headers=headers)
    assert_status(deleted, 200)
    after = body(client.get("/api/budget/", headers=headers))
    assert after["spent"] == 50
    assert after["remaining"] == 50
    assert after["over_budget"] is False
    assert [row["person"]["name"] for row in after["people"]] == ["Alex", "Cam"]


def test_bought_gift_without_a_date_counts_today(client, register_and_login):
    """
    Marking a gift bought with no date uses today, so it counts this year
    """
    headers = register_and_login()
    client.patch("/api/me/", json={"yearly_budget": 10}, headers=headers)
    person = body(client.post(
        "/api/people/",
        json={"name": "Alex", "birth_month": 4, "birth_day": 4, "budget": 10},
        headers=headers,
    ))
    created = client.post(
        "/api/people/%s/gifts/" % person["id"],
        json={"name": "Mug", "price": 12, "status": "bought"},
        headers=headers,
    )
    assert_status(created, 201)
    gift = body(created)
    assert gift["date"] == datetime.date.today().isoformat()
    assert gift["person_over_budget"] is True
    assert gift["over_yearly_budget"] is True

    idea = body(client.post(
        "/api/people/%s/gifts/" % person["id"],
        json={"name": "Hat", "price": 4, "status": "idea"},
        headers=headers,
    ))
    bought = client.patch("/api/gifts/%s/" % idea["id"], json={"status": "bought"}, headers=headers)
    assert_status(bought, 200)
    assert body(bought)["date"] == datetime.date.today().isoformat()
    assert body(bought)["status"] == "bought"


def test_gift_and_year_validation(client, register_and_login):
    """
    Bad gift fields and a bad year are 400; another user's gift is hidden
    """
    ada = register_and_login()
    grace = register_and_login()
    person = body(client.post(
        "/api/people/",
        json={"name": "Alex", "birth_month": 4, "birth_day": 4},
        headers=ada,
    ))
    missing = client.post("/api/people/%s/gifts/" % person["id"], json={}, headers=ada)
    assert_status(missing, 400)
    bad_price = client.post(
        "/api/people/%s/gifts/" % person["id"],
        json={"name": "Mug", "price": -1},
        headers=ada,
    )
    assert_status(bad_price, 400)
    bad_status = client.post(
        "/api/people/%s/gifts/" % person["id"],
        json={"name": "Mug", "status": "wrapped"},
        headers=ada,
    )
    assert_status(bad_status, 400)
    assert "idea, bought, given" in body(bad_status)["error"]
    bad_date = client.post(
        "/api/people/%s/gifts/" % person["id"],
        json={"name": "Mug", "date": "March 1"},
        headers=ada,
    )
    assert_status(bad_date, 400)

    created = client.post(
        "/api/people/%s/gifts/" % person["id"],
        json={"name": "Mug", "price": 5, "status": "idea"},
        headers=ada,
    )
    assert_status(created, 201)
    gift_id = body(created)["id"]
    assert_status(client.patch("/api/gifts/%s/" % gift_id, json={"price": 6}, headers=grace), 404)
    assert_status(client.delete("/api/gifts/%s/" % gift_id, headers=grace), 404)
    assert_status(client.post("/api/people/%s/gifts/" % person["id"], json={"name": "X"}, headers=grace), 404)
    assert_status(client.post("/api/people/9999/gifts/", json={"name": "X"}, headers=ada), 404)

    bad_year = client.get("/api/budget/?year=abc", headers=ada)
    assert_status(bad_year, 400)
    negative = client.get("/api/budget/?year=-1", headers=ada)
    assert_status(negative, 400)
    default = body(client.get("/api/budget/", headers=ada))
    assert default["year"] == datetime.date.today().year
    assert default["spent"] == 0
    assert default["over_budget"] is False

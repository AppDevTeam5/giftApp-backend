"""
Home feed, day detail, milestones, and "plan together".

The original special-day list, create, and delete stay in dates.py.
"""

import datetime

from flask import Blueprint, request

from db import COLORS, Event, Invitation, Milestone, SpecialDay, db
from dayfields import (
    apply_appearance,
    apply_day_links,
    contact_for_honoree,
    gift_status,
    is_default_day_number,
    milestone_payload,
    next_yearly,
    people_pair,
    previous_for_gift,
    resolve_count,
    safe_date,
)
from routes.friends import are_friends
from utils import (
    check_strings,
    failure_response,
    get_body,
    get_current_user,
    success_response,
)

days_bp = Blueprint("days", __name__)

FILTERS = ["all", "pinned", "birthdays", "events", "countdown", "countup"]
BIRTHDAY_COLOR = COLORS[1]
EVENT_COLOR = COLORS[2]
FESTIVAL_COLOR = COLORS[3]
FESTIVAL_IMAGE = "asset:festival"
BIRTHDAY_IMAGE = "asset:birthday"
EVENT_IMAGE = "asset:event"


def my_day(user, day_id):
    """
    One of this user's special days, or a 404 response
    """
    day = SpecialDay.query.filter_by(id=day_id, user_id=user.id).first()
    if day is None:
        return None, failure_response("Special day not found")
    return day, None


def feed_item(**fields):
    """
    One home card. Missing optional links stay null.
    """
    fields.setdefault("person_id", None)
    fields.setdefault("event_id", None)
    fields.setdefault("next_milestone", None)
    fields.setdefault("gift_status", None)
    fields.setdefault("people", [])
    fields.setdefault("image_url", None)
    return fields


def build_feed(user, today):
    """
    Every card this user can see, not limited to a window
    """
    items = []
    for day in SpecialDay.query.filter(
        (SpecialDay.user_id == user.id) | (SpecialDay.user_id.is_(None))
    ).all():
        count_type = day.resolved_count_type()
        if count_type == "countup":
            when = day.date
            direction = "since"
            days = max(0, (today - when).days)
            _, nxt = milestone_payload(day, today)
        elif count_type == "yearly":
            when = next_yearly(day.date.month, day.date.day, today)
            direction = "until"
            days = (when - today).days
            nxt = None
        else:
            when = day.date
            direction = "until"
            days = max(0, (when - today).days)
            nxt = None
        festival = day.user_id is None
        person = None if festival else day.person
        previous = None if person is None else previous_for_gift(count_type, day.date, today)
        items.append(feed_item(
            kind="festival" if festival else "special_day",
            id=day.id,
            name=day.name,
            date=when.isoformat() if count_type != "countup" else day.date.isoformat(),
            count_type=count_type,
            direction=direction,
            days=days,
            color=FESTIVAL_COLOR if festival else (day.color or COLORS[0]),
            image_url=(day.image_url or FESTIVAL_IMAGE) if festival else day.image_url,
            pinned=False if festival else bool(day.pinned),
            person_id=None if person is None else person.id,
            event_id=day.event_id,
            next_milestone=nxt if count_type == "countup" else None,
            gift_status=gift_status(user, person, previous),
            people=people_pair(person),
        ))

    for person in user.people:
        info = person.profile()
        when = next_yearly(info["birth_month"], info["birth_day"], today)
        previous = previous_for_gift(
            "yearly",
            safe_date(today.year, info["birth_month"], info["birth_day"]),
            today,
        )
        items.append(feed_item(
            kind="birthday",
            id=person.id,
            name="%s's birthday" % info["name"],
            date=when.isoformat(),
            count_type="yearly",
            direction="until",
            days=(when - today).days,
            color=person.color or BIRTHDAY_COLOR,
            image_url=person.image_url or BIRTHDAY_IMAGE,
            pinned=bool(person.pinned),
            person_id=person.id,
            gift_status=gift_status(user, person, previous),
            people=[{"id": person.id, "name": info["name"]}],
        ))

    accepted = [
        invitation.event
        for invitation in user.invitations
        if invitation.status == "accepted"
    ]
    seen = set()
    for event in list(user.hosted_events) + accepted:
        if event.id in seen:
            continue
        seen.add(event.id)
        when = event.starts_at.date()
        person = contact_for_honoree(user, event.honoree_user_id)
        previous = previous_for_gift("countdown", when, today)
        people = [{"id": member["id"], "name": member["name"]} for member in event.crew()]
        items.append(feed_item(
            kind="event",
            id=event.id,
            name=event.title,
            date=when.isoformat(),
            count_type="countdown",
            direction="until",
            days=max(0, (when - today).days),
            color=event.color or EVENT_COLOR,
            image_url=event.image_url or EVENT_IMAGE,
            pinned=bool(event.pinned),
            person_id=None if person is None else person.id,
            event_id=event.id,
            gift_status=gift_status(user, person, previous),
            people=people,
        ))
    return items


def sort_feed(items):
    """
    Pinned first. Countdowns by soonest. Count-ups by the longest stretch.
    """
    def key(item):
        pinned = 0 if item["pinned"] else 1
        if item["direction"] == "since":
            return (pinned, 1, -item["days"], item["name"].lower())
        return (pinned, 0, item["days"], item["name"].lower())

    return sorted(items, key=key)


@days_bp.route("/api/days/")
def get_days():
    """
    The home feed. filter is all, pinned, birthdays, events, countdown, or countup.
    """
    user = get_current_user()
    if user is None:
        return failure_response("Invalid or expired session token", 401)
    choice = request.args.get("filter", "all")
    if choice not in FILTERS:
        return failure_response(
            "filter must be all, pinned, birthdays, events, countdown or countup", 400
        )
    items = build_feed(user, datetime.date.today())
    if choice == "pinned":
        items = [item for item in items if item["pinned"]]
    elif choice == "birthdays":
        items = [item for item in items if item["kind"] == "birthday"]
    elif choice == "events":
        items = [item for item in items if item["kind"] == "event"]
    elif choice == "countdown":
        items = [item for item in items if item["count_type"] == "countdown"]
    elif choice == "countup":
        items = [item for item in items if item["count_type"] == "countup"]
    return success_response({"days": sort_feed(items)})


@days_bp.route("/api/special-days/<int:day_id>/")
def get_special_day(day_id):
    """
    One of my days, with milestones and the next one
    """
    user = get_current_user()
    if user is None:
        return failure_response("Invalid or expired session token", 401)
    day, error = my_day(user, day_id)
    if error:
        return error
    today = datetime.date.today()
    milestones, nxt = milestone_payload(day, today)
    data = day.serialize()
    data["milestones"] = milestones
    data["next_milestone"] = nxt if day.resolved_count_type() == "countup" else None
    data["people"] = people_pair(day.person)
    return success_response(data)


@days_bp.route("/api/special-days/<int:day_id>/", methods=["PATCH"])
def update_special_day(day_id):
    """
    Edits one of my days. Festivals and other users' days are 404.
    """
    user = get_current_user()
    if user is None:
        return failure_response("Invalid or expired session token", 401)
    day, error = my_day(user, day_id)
    if error:
        return error
    body = get_body()
    string_error = check_strings(body, ["name"])
    if string_error:
        return failure_response(string_error, 400)
    if "name" in body:
        if not isinstance(body["name"], str) or not body["name"].strip():
            return failure_response("name cannot be empty", 400)
        day.name = body["name"]
    if "date" in body:
        try:
            day.date = datetime.date.fromisoformat(body["date"])
        except (TypeError, ValueError):
            return failure_response("date must be YYYY-MM-DD", 400)
    count_type, recurring, count_error = resolve_count(
        body, day.resolved_count_type(), day.resolved_count_type() == "yearly", False
    )
    if count_error:
        return failure_response(count_error, 400)
    if "count_type" in body or "recurring" in body:
        day.count_type = count_type
        day.recurring = recurring
    appearance = apply_appearance(day, body)
    if appearance:
        return failure_response(appearance, 400)
    link_error = apply_day_links(user, day, body)
    if link_error:
        return link_error
    db.session.commit()
    return success_response(day.serialize())


@days_bp.route("/api/special-days/<int:day_id>/milestones/", methods=["POST"])
def add_milestone(day_id):
    """
    Adds a custom milestone. Default day numbers are rejected.
    """
    user = get_current_user()
    if user is None:
        return failure_response("Invalid or expired session token", 401)
    day, error = my_day(user, day_id)
    if error:
        return error
    from dayfields import as_int

    number, message = as_int(get_body().get("day_number"), "day_number")
    if message or number is None or number < 1:
        return failure_response("day_number must be an integer of 1 or more", 400)
    if is_default_day_number(day.date, number):
        return failure_response("That milestone is already on this day", 409)
    existing = Milestone.query.filter_by(special_day_id=day.id, day_number=number).first()
    if existing is not None:
        return failure_response("That milestone is already on this day", 409)
    row = Milestone(special_day_id=day.id, day_number=number, done=False, custom=True)
    db.session.add(row)
    db.session.commit()
    return success_response({"day_number": number, "custom": True, "done": False}, 201)


@days_bp.route("/api/special-days/<int:day_id>/milestones/<int:day_number>/", methods=["PATCH"])
def update_milestone(day_id, day_number):
    """
    Checks or unchecks a milestone, including the default ones
    """
    user = get_current_user()
    if user is None:
        return failure_response("Invalid or expired session token", 401)
    day, error = my_day(user, day_id)
    if error:
        return error
    body = get_body()
    if "done" not in body or not isinstance(body["done"], bool):
        return failure_response("done must be true or false", 400)
    row = Milestone.query.filter_by(special_day_id=day.id, day_number=day_number).first()
    if row is None and not is_default_day_number(day.date, day_number):
        return failure_response("Milestone not found")
    if row is None:
        row = Milestone(
            special_day_id=day.id, day_number=day_number, done=body["done"], custom=False
        )
        db.session.add(row)
    else:
        row.done = body["done"]
    db.session.commit()
    return success_response({
        "day_number": day_number,
        "done": bool(row.done),
        "custom": bool(row.custom),
    })


@days_bp.route("/api/special-days/<int:day_id>/milestones/<int:day_number>/", methods=["DELETE"])
def delete_milestone(day_id, day_number):
    """
    Removes a custom milestone. Default ones stay.
    """
    user = get_current_user()
    if user is None:
        return failure_response("Invalid or expired session token", 401)
    day, error = my_day(user, day_id)
    if error:
        return error
    row = Milestone.query.filter_by(special_day_id=day.id, day_number=day_number).first()
    if row is None or not row.custom:
        return failure_response("Milestone not found")
    db.session.delete(row)
    db.session.commit()
    return success_response({"day_number": day_number, "custom": True})


@days_bp.route("/api/special-days/<int:day_id>/plan-together/", methods=["POST"])
def plan_together(day_id):
    """
    Creates an event for this day and invites the given friends
    """
    user = get_current_user()
    if user is None:
        return failure_response("Invalid or expired session token", 401)
    day, error = my_day(user, day_id)
    if error:
        return error
    if day.event_id is not None:
        return failure_response("This day already has a plan", 409)
    body = get_body()
    user_ids = body.get("user_ids")
    if not isinstance(user_ids, list):
        return failure_response("user_ids must be a list of user ids", 400)
    from db import User
    from dayfields import as_int

    invitees = []
    seen = set()
    for raw in user_ids:
        number, message = as_int(raw, "user_ids")
        if message:
            return failure_response("user_ids must be a list of user ids", 400)
        if number in seen:
            continue
        seen.add(number)
        if number == user.id:
            return failure_response("You are already the host", 400)
        other = db.session.get(User, number)
        if other is None:
            return failure_response("User not found")
        if not are_friends(user, other):
            return failure_response("You can only invite your friends", 400)
        invitees.append(other)

    today = datetime.date.today()
    count_type = day.resolved_count_type()
    if count_type == "countup":
        _, nxt = milestone_payload(day, today)
        if nxt is None:
            when = today
        else:
            when = datetime.date.fromisoformat(nxt["date"])
    elif count_type == "yearly":
        when = next_yearly(day.date.month, day.date.day, today)
    else:
        when = day.date if day.date >= today else today
    event = Event(
        host_id=user.id,
        title=day.name,
        starts_at=datetime.datetime.combine(when, datetime.time(18, 0)),
        color=day.color,
        image_url=day.image_url,
    )
    db.session.add(event)
    db.session.flush()
    for other in invitees:
        db.session.add(Invitation(event_id=event.id, receiver_id=other.id, status="pending"))
    day.event_id = event.id
    db.session.commit()
    return success_response(event.serialize(), 201)

"""
Birthday and festival reminders.  Owner: Alya

Routes:
  GET    /api/upcoming/?days=30     birthdays (friends + saved people), special days
                                    and events I'm going to, soonest first
  GET    /api/special-days/         festivals + my personal dates
  POST   /api/special-days/         add a personal date {name, date, recurring}
  DELETE /api/special-days/<id>/    delete one of my dates

Festivals are added ahead of time by scripts/seed_festivals.py.
"""

import datetime

from flask import Blueprint, request
from sqlalchemy import or_

from db import SpecialDay, db
from dayfields import apply_appearance, apply_day_links, contact_for_honoree, resolve_count
from utils import check_strings, failure_response, get_body, get_current_user, success_response

dates_bp = Blueprint("dates", __name__)


# ---------- helper functions ----------


def safe_date(year, month, day):
    """
    Builds a date, moving Feb 29 to Feb 28 in years that are not leap years
    """
    try:
        return datetime.date(year, month, day)
    except ValueError:
        return datetime.date(year, 2, 28)


def next_yearly(month, day, today):
    """
    The next time a yearly date (birthday, anniversary...) happens,
    today included
    """
    this_year = safe_date(today.year, month, day)
    if this_year >= today:
        return this_year
    return safe_date(today.year + 1, month, day)


def next_occurrence(special_day, today):
    """
    When a special day happens next. Recurring days repeat every year;
    the others happen only on their exact date.
    """
    if special_day.recurring:
        return next_yearly(special_day.date.month, special_day.date.day, today)
    return special_day.date


def visible_special_days(user):
    """
    The user's own special days plus the shared festivals (user_id is None)
    """
    return SpecialDay.query.filter(
        or_(SpecialDay.user_id == user.id, SpecialDay.user_id.is_(None))
    ).all()


# ---------- routes ----------


@dates_bp.route("/api/upcoming/")
def get_upcoming():
    """
    Dates in a `days`-day window starting today or on the supplied `start` date:
    contacts' birthdays, special days and festivals, and events I host or
    accepted an invitation to
    """
    # Logged in?
    user = get_current_user()
    if user is None:
        return failure_response("Invalid or expired session token", 401)

    # Read ?days=. Do not use type=int: a bad value would silently become the default.
    raw_days = request.args.get("days")
    if raw_days is None:
        days = 30
    else:
        try:
            days = int(raw_days)
        except (TypeError, ValueError):
            return failure_response("days must be a number from 0 to 366", 400)
    if days < 0 or days > 366:
        return failure_response("days must be a number from 0 to 366", 400)

    today = datetime.date.today()
    start = today
    raw_start = request.args.get("start")
    if raw_start is not None:
        try:
            start = datetime.date.fromisoformat(raw_start)
            if start.isoformat() != raw_start or start.year == datetime.MAXYEAR:
                raise ValueError
        except ValueError:
            return failure_response("start must be a valid YYYY-MM-DD date", 400)
    last_day = start + datetime.timedelta(days=days)
    items = []

    def add(kind, name, when, **extra):
        """Adds one item to the list if it falls inside the window"""
        if start <= when <= last_day:
            extra.setdefault("person_id", None)
            items.append(
                {
                    "kind": kind,
                    "name": name,
                    "date": when.isoformat(),
                    "days_left": (when - today).days,
                    **extra,
                }
            )

    # Birthdays of my contacts (friends on the app are contacts too)
    for person in user.people:
        info = person.profile()
        when = next_yearly(info["birth_month"], info["birth_day"], start)
        add("birthday", "%s's birthday" % info["name"], when, person_id=person.id)

    # My special days and the shared festivals
    for special_day in visible_special_days(user):
        kind = "festival" if special_day.user_id is None else "special_day"
        add(kind, special_day.name, next_occurrence(special_day, start),
            special_day_id=special_day.id, person_id=special_day.person_id)

    # Events I host or said yes to
    accepted = [
        invitation.event
        for invitation in user.invitations
        if invitation.status == "accepted"
    ]
    for event in user.hosted_events + accepted:
        person = contact_for_honoree(user, event.honoree_user_id)
        add(
            "event",
            event.title,
            event.starts_at.date(),
            event_id=event.id,
            person_id=None if person is None else person.id,
        )

    items.sort(key=lambda item: item["date"])
    response = {"upcoming": items}
    if raw_start is not None:
        response["start"] = start.isoformat()
    return success_response(response)


@dates_bp.route("/api/special-days/")
def get_special_days():
    """
    Returns the shared festivals and the logged-in user's own special days
    """
    # Logged in?
    user = get_current_user()
    if user is None:
        return failure_response("Invalid or expired session token", 401)

    days = visible_special_days(user)
    days.sort(key=lambda day: (day.date.month, day.date.day))
    return success_response({"special_days": [day.serialize() for day in days]})


@dates_bp.route("/api/special-days/", methods=["POST"])
def create_special_day():
    """
    Adds a personal date for the logged-in user.
    name and date ("YYYY-MM-DD") are required; recurring defaults to true.
    """
    # Logged in?
    user = get_current_user()
    if user is None:
        return failure_response("Invalid or expired session token", 401)

    # Read the body
    body = get_body()
    name = body.get("name")
    date_text = body.get("date")
    string_error = check_strings(body, ["name"])
    if string_error:
        return failure_response(string_error, 400)
    if not name or (isinstance(name, str) and not name.strip()) or date_text is None:
        return failure_response("Missing name or date", 400)

    # Check the date and recurring values
    try:
        date = datetime.date.fromisoformat(date_text)
    except (TypeError, ValueError):
        return failure_response("date must be YYYY-MM-DD", 400)
    count_type, recurring, count_error = resolve_count(body, "yearly", True, True)
    if count_error:
        return failure_response(count_error, 400)

    # All checks passed --> create the row
    special_day = SpecialDay(
        user_id=user.id, name=name, date=date, recurring=recurring, count_type=count_type
    )
    appearance = apply_appearance(special_day, body)
    if appearance:
        return failure_response(appearance, 400)
    db.session.add(special_day)
    link_error = apply_day_links(user, special_day, body)
    if link_error:
        db.session.rollback()
        return link_error
    db.session.commit()
    return success_response(special_day.serialize(), 201)


@dates_bp.route("/api/special-days/<int:day_id>/", methods=["DELETE"])
def delete_special_day(day_id):
    """
    Deletes one of the logged-in user's own special days.
    Shared festivals cannot be deleted here.
    """
    # Logged in?
    user = get_current_user()
    if user is None:
        return failure_response("Invalid or expired session token", 401)

    # Own rows only; someone else's day (or a festival) counts as not found
    special_day = SpecialDay.query.filter_by(id=day_id, user_id=user.id).first()
    if special_day is None:
        return failure_response("Special day not found")

    data = special_day.serialize()
    db.session.delete(special_day)
    db.session.commit()
    return success_response(data)

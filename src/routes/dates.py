"""
Birthday and festival reminders.  Owner: Alya

Routes:
  GET    /api/upcoming/?days=30          entries from today, soonest first
  GET    /api/calendar/?start=&end=      entries in a date range
  GET    /api/special-days/              festivals + my personal dates
  POST   /api/special-days/              add a personal date {name, date, repeats_yearly}
  DELETE /api/special-days/<id>/         delete one of my dates

Festivals are added ahead of time by scripts/seed_festivals.py.
"""

import datetime

from flask import Blueprint, request
from sqlalchemy import or_

from db import SpecialDay, db, format_utc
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


def my_events(user):
    """
    Events this user hosts, plus events they marked going or maybe.

    A surprise whose honoree is this user is left out.
    """
    invited = [
        invitation.event
        for invitation in user.invitations
        if invitation.status in ("going", "maybe") and not invitation.event.hidden_from(user)
    ]
    return list(user.hosted_events) + invited


def entry(kind, title, when, days_left=None, **extra):
    """
    One calendar row. days_left is included only for /api/upcoming/.
    """
    data = {
        "type": kind,
        "date": when.isoformat(),
        "title": title,
    }
    if days_left is not None:
        data["days_left"] = days_left
    data.update(extra)
    return data


def birthday_entry(person, when, today, include_days_left):
    """
    A contact's birthday. turning is null when the birth year is unknown.
    """
    info = person.profile()
    turning = None
    if info["birth_year"] is not None:
        turning = when.year - info["birth_year"]
    days_left = (when - today).days if include_days_left else None
    return entry(
        "birthday",
        "%s's birthday" % info["name"],
        when,
        days_left,
        person_id=person.id,
        turning=turning,
    )


def special_day_entry(special_day, when, today, include_days_left):
    """
    A festival or a personal special day
    """
    kind = "festival" if special_day.user_id is None else "special_day"
    days_left = (when - today).days if include_days_left else None
    return entry(
        kind,
        special_day.name,
        when,
        days_left,
        special_day_id=special_day.id,
    )


def event_entry(event, today, include_days_left):
    """
    An event on the date of its UTC start time
    """
    when = event.starts_at.date()
    days_left = (when - today).days if include_days_left else None
    return entry(
        "event",
        event.title,
        when,
        days_left,
        event_id=event.id,
        starts_at=format_utc(event.starts_at),
    )


def collect_entries(user, start, end, include_days_left):
    """
    Birthdays, special days, festivals and events whose date is inside
    start..end, sorted by date
    """
    today = datetime.date.today()
    items = []

    for person in user.people:
        info = person.profile()
        if include_days_left:
            when = next_yearly(info["birth_month"], info["birth_day"], today)
            if start <= when <= end:
                items.append(birthday_entry(person, when, today, True))
        else:
            year = start.year
            while year <= end.year:
                when = safe_date(year, info["birth_month"], info["birth_day"])
                if start <= when <= end:
                    items.append(birthday_entry(person, when, today, False))
                year += 1

    for special_day in visible_special_days(user):
        if include_days_left:
            when = next_occurrence(special_day, today)
            if start <= when <= end:
                items.append(special_day_entry(special_day, when, today, True))
        elif special_day.recurring:
            year = start.year
            while year <= end.year:
                when = safe_date(year, special_day.date.month, special_day.date.day)
                if start <= when <= end:
                    items.append(special_day_entry(special_day, when, today, False))
                year += 1
        elif start <= special_day.date <= end:
            items.append(special_day_entry(special_day, special_day.date, today, False))

    for event in my_events(user):
        when = event.starts_at.date()
        if start <= when <= end:
            items.append(event_entry(event, today, include_days_left))

    items.sort(key=lambda item: (item["date"], item["title"]))
    return items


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
    Everything coming up in the next `days` days (default 30), soonest first:
    contacts' birthdays, special days and festivals, and events I host or
    RSVPed going or maybe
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
    last_day = today + datetime.timedelta(days=days)
    return success_response(
        {"entries": collect_entries(user, today, last_day, include_days_left=True)}
    )


@dates_bp.route("/api/calendar/")
def get_calendar():
    """
    The same entries as upcoming, for an inclusive start and end date.
    days_left is not included.
    """
    user = get_current_user()
    if user is None:
        return failure_response("Invalid or expired session token", 401)

    start_text = request.args.get("start")
    end_text = request.args.get("end")
    if not start_text or not end_text:
        return failure_response("Missing start or end", 400)
    try:
        start = datetime.date.fromisoformat(start_text)
        end = datetime.date.fromisoformat(end_text)
    except (TypeError, ValueError):
        return failure_response("start and end must be YYYY-MM-DD", 400)
    if start > end:
        return failure_response("start must be on or before end", 400)
    return success_response(
        {"entries": collect_entries(user, start, end, include_days_left=False)}
    )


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
    name and date ("YYYY-MM-DD") are required; repeats_yearly defaults to true.
    """
    # Logged in?
    user = get_current_user()
    if user is None:
        return failure_response("Invalid or expired session token", 401)

    # Read the body
    body = get_body()
    name = body.get("name")
    date_text = body.get("date")
    recurring = body.get("repeats_yearly", True)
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
    if not isinstance(recurring, bool):
        return failure_response("repeats_yearly must be true or false", 400)

    # All checks passed --> create the row
    special_day = SpecialDay(user_id=user.id, name=name, date=date, recurring=recurring)
    db.session.add(special_day)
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

    # Does it exist?
    special_day = SpecialDay.query.filter_by(id=day_id).first()
    if special_day is None:
        return failure_response("Special day not found")

    # Only the owner can delete it (festivals have no owner)
    if special_day.user_id != user.id:
        return failure_response("You can only delete your own special days", 403)

    data = special_day.serialize()
    db.session.delete(special_day)
    db.session.commit()
    return success_response(data)

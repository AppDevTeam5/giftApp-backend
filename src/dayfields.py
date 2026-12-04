"""
Shared checks and date math for days, milestones, and gift status.

dates.py keeps the original upcoming window. This module is what the new
home feed and day detail use.
"""

import datetime

from db import COLORS, COUNT_TYPES, Person, WishlistItem
from routes.friends import are_friends
from utils import check_image_url, failure_response


def safe_date(year, month, day):
    """
    Builds a date, moving Feb 29 to Feb 28 in years that are not leap years
    """
    try:
        return datetime.date(year, month, day)
    except ValueError:
        return datetime.date(year, 2, 28)


def add_years(start, years):
    """
    The same month and day, `years` later. Feb 29 lands on Feb 28.
    """
    return safe_date(start.year + years, start.month, start.day)


def next_yearly(month, day, today):
    """
    The next time a yearly date happens, today included
    """
    this_year = safe_date(today.year, month, day)
    if this_year >= today:
        return this_year
    return safe_date(today.year + 1, month, day)


def previous_yearly(month, day, today):
    """
    The most recent time a yearly date happened, today included
    """
    this_year = safe_date(today.year, month, day)
    if this_year <= today:
        return this_year
    return safe_date(today.year - 1, month, day)


def as_int(value, label):
    """
    Returns (int, None) or (None, error message). Booleans are rejected.
    """
    if isinstance(value, bool) or not isinstance(value, int):
        return None, "%s must be an integer" % label
    return value, None


def require_bool(value, label):
    """
    An error message when `value` is not a JSON boolean
    """
    if not isinstance(value, bool):
        return "%s must be true or false" % label
    return None


def resolve_count(body, current_type, current_recurring, keys_required):
    """
    Returns (count_type, recurring, error).

    recurring in JSON is true only for yearly. Sending both and disagreeing is 400.
    When neither key is sent, the current values stay.
    """
    has_type = "count_type" in body
    has_recurring = "recurring" in body
    if not has_type and not has_recurring:
        if keys_required:
            count_type = "yearly" if current_recurring else "countdown"
            return count_type, count_type == "yearly", None
        return current_type, current_recurring, None
    if has_recurring and not isinstance(body["recurring"], bool):
        return None, None, "recurring must be true or false"
    if has_type and body["count_type"] not in COUNT_TYPES:
        return None, None, "count_type must be countdown, countup or yearly"
    if has_type and has_recurring and ((body["count_type"] == "yearly") != body["recurring"]):
        return None, None, "recurring must match count_type"
    if has_type:
        count_type = body["count_type"]
    else:
        count_type = "yearly" if body["recurring"] else current_type
        if count_type == "yearly" and body["recurring"] is False:
            count_type = "countdown" if current_type == "yearly" else current_type
        if body["recurring"] is True:
            count_type = "yearly"
    return count_type, count_type == "yearly", None


def owned_person(user, person_id):
    """
    The contact if it belongs to `user`, else an error response
    """
    number, message = as_int(person_id, "person_id")
    if message:
        return None, failure_response(message, 400)
    person = Person.query.filter_by(id=number, user_id=user.id).first()
    if person is None:
        return None, failure_response("Contact not found")
    return person, None


def hosted_or_accepted(user, event_id):
    """
    An event the user hosts or has accepted. Anything else is 404.
    """
    from db import Event, Invitation

    number, message = as_int(event_id, "event_id")
    if message:
        return None, failure_response(message, 400)
    event = Event.query.filter_by(id=number).first()
    if event is None or event.host_id != user.id:
        invitation = None
        if event is not None:
            invitation = Invitation.query.filter_by(
                event_id=event.id, receiver_id=user.id, status="accepted"
            ).first()
        if invitation is None:
            return None, failure_response("Event not found")
    return event, None


def apply_appearance(row, body):
    """
    Sets color, image_url, and pinned when those keys are present.
    Returns an error message, or None.
    """
    if "color" in body:
        if body["color"] not in COLORS:
            return "color must be one of: " + ", ".join(COLORS)
        row.color = body["color"]
    if "image_url" in body:
        image_error = check_image_url(body["image_url"])
        if image_error:
            return image_error
        row.image_url = body["image_url"]
    if "pinned" in body:
        flag_error = require_bool(body["pinned"], "pinned")
        if flag_error:
            return flag_error
        row.pinned = body["pinned"]
    return None


def apply_day_links(user, day, body):
    """
    Sets person_id, event_id, and reminder_days_before when present.
    Returns an error response, or None.
    """
    if "reminder_days_before" in body:
        reminder = body["reminder_days_before"]
        if reminder is not None:
            number, message = as_int(reminder, "reminder_days_before")
            if message or number < 0 or number > 30:
                return failure_response("reminder_days_before must be an integer from 0 to 30", 400)
            day.reminder_days_before = number
        else:
            day.reminder_days_before = None
    if "person_id" in body:
        if body["person_id"] is None:
            day.person_id = None
        else:
            person, error = owned_person(user, body["person_id"])
            if error:
                return error
            day.person_id = person.id
    if "event_id" in body:
        if body["event_id"] is None:
            day.event_id = None
        else:
            event, error = hosted_or_accepted(user, body["event_id"])
            if error:
                return error
            day.event_id = event.id
    return None


def is_default_day_number(start, day_number):
    """
    True for 100, 365, 500, every 1000, and each yearly anniversary
    """
    if day_number in (100, 365, 500):
        return True
    if day_number >= 1000 and day_number % 1000 == 0:
        return True
    for year in range(1, 81):
        anniversary = add_years(start, year)
        elapsed = (anniversary - start).days
        if elapsed == day_number:
            return True
        if elapsed > day_number:
            return False
    return False


def milestone_numbers(start, today):
    """
    Default milestone day-numbers, far enough past today to show the next ones
    """
    elapsed = max(0, (today - start).days)
    numbers = {100, 365, 500, 1000}
    cap = max(elapsed + 4000, 5000)
    step = 2000
    while step <= cap:
        numbers.add(step)
        step += 1000
    year = 1
    while year <= 80:
        elapsed_year = (add_years(start, year) - start).days
        if elapsed_year > cap:
            break
        numbers.add(elapsed_year)
        year += 1
    return numbers


def milestone_payload(day, today):
    """
    Reached milestones newest first, then the next three, plus next_milestone
    """
    start = day.date
    elapsed = max(0, (today - start).days)
    stored = {row.day_number: row for row in day.milestones}
    numbers = set(milestone_numbers(start, today))
    numbers.update(stored.keys())
    reached = []
    upcoming = []
    for number in numbers:
        if number <= 0:
            continue
        when = start + datetime.timedelta(days=number)
        row = stored.get(number)
        item = {
            "day_number": number,
            "date": when.isoformat(),
            "reached": number <= elapsed,
            "done": bool(row.done) if row is not None else False,
            "custom": bool(row.custom) if row is not None else False,
        }
        if number <= elapsed:
            reached.append(item)
        else:
            upcoming.append(item)
    reached.sort(key=lambda item: item["day_number"], reverse=True)
    upcoming.sort(key=lambda item: item["day_number"])
    shown = reached + upcoming[:3]
    nxt = None
    if upcoming:
        first = upcoming[0]
        nxt = {
            "day": first["day_number"],
            "date": first["date"],
            "days_left": first["day_number"] - elapsed,
        }
    return shown, nxt


def previous_for_gift(count_type, when, today):
    """
    Gifts dated on or after this date count as bought for the current round.

    A one-off date still in the future has no previous occurrence.
    """
    if count_type == "countup":
        return when
    if count_type == "yearly":
        return previous_yearly(when.month, when.day, today)
    if when <= today:
        return when
    return None


def gift_status(viewer, person, previous):
    """
    reserved, bought, idea, none, or null when there is no contact
    """
    if person is None:
        return None
    linked = person.linked_user
    if linked is not None and (linked.id == viewer.id or are_friends(viewer, linked)):
        claimed = WishlistItem.query.filter_by(
            user_id=linked.id, claimed_by_id=viewer.id
        ).all()
        if any((item.kind or "gift") == "gift" for item in claimed):
            return "reserved"
    bought = False
    idea = False
    for gift in person.gifts:
        if gift.status in ("bought", "given") and gift.date is not None:
            if previous is None or gift.date >= previous:
                bought = True
        elif gift.status == "idea":
            idea = True
    if bought:
        return "bought"
    if idea:
        return "idea"
    return "none"


def contact_for_honoree(viewer, honoree_user_id):
    """
    The viewer's contact linked to that user, if they saved one
    """
    if honoree_user_id is None:
        return None
    return Person.query.filter_by(
        user_id=viewer.id, linked_user_id=honoree_user_id
    ).first()


def people_pair(person):
    """
    The one contact shown on a day card
    """
    if person is None:
        return []
    info = person.profile()
    return [{"id": person.id, "name": info["name"]}]

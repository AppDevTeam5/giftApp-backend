"""
Plan Surprise (private) and Plan Together (the shared event plan).
"""

import secrets

from flask import Blueprint

from db import (
    ChecklistItem,
    Event,
    EventMoment,
    EventTask,
    Invitation,
    Vote,
    VoteOption,
    WishlistItem,
    db,
)
from dayfields import as_int, contact_for_honoree, owned_person, require_bool
from routes.events import find_invitation, get_my_event
from routes.friends import are_friends
from utils import check_strings, failure_response, get_body, get_current_user, success_response

plans_bp = Blueprint("plans", __name__)

TARGET_KEYS = ("special_day_id", "person_id", "event_id")


def crew_status(user, event):
    """
    "host", "cohost", "guest" for an accepted guest, or None
    """
    if event.host_id == user.id:
        return "host"
    invitation = find_invitation(event, user)
    if invitation is None or invitation.status != "accepted":
        return None
    if invitation.role == "cohost":
        return "cohost"
    return "guest"


def require_crew(user, event_id):
    """
    The event if this user is the host or an accepted guest
    """
    event = Event.query.filter_by(id=event_id).first()
    if event is None:
        return None, failure_response("Event not found")
    if crew_status(user, event) is None:
        return None, failure_response("Only the crew can do this", 403)
    return event, None


def can_delete(user, event, created_by):
    """
    The host, a co-host, or the person who created the row
    """
    role = crew_status(user, event)
    return role in ("host", "cohost") or created_by == user.id


def assignee_ok(event, assignee_id):
    """
    True when the id is the host or an accepted guest
    """
    if assignee_id == event.host_id:
        return True
    invitation = Invitation.query.filter_by(
        event_id=event.id, receiver_id=assignee_id, status="accepted"
    ).first()
    return invitation is not None


def vote_payload(event, user):
    """
    Options with a vote count and whether this user picked each one
    """
    mine = (
        Vote.query.join(VoteOption)
        .filter(VoteOption.event_id == event.id, Vote.user_id == user.id)
        .first()
    )
    options = []
    for option in event.vote_options:
        options.append({
            "id": option.id,
            "text": option.text,
            "votes": len(option.votes),
            "voted_by_me": mine is not None and mine.option_id == option.id,
            "created_by": option.created_by,
        })
    return options


def checklist_rows(user, **target):
    """
    This user's checklist rows for one target
    """
    return ChecklistItem.query.filter_by(user_id=user.id, **target).all()


@plans_bp.route("/api/plans/surprise/")
def get_surprise():
    """
    Private gifts, moments, and checklist for one day, contact, or event
    """
    user = get_current_user()
    if user is None:
        return failure_response("Invalid or expired session token", 401)
    present = [key for key in TARGET_KEYS if request_arg(key) is not None]
    if len(present) != 1:
        return failure_response(
            "Set exactly one of special_day_id, person_id or event_id", 400
        )
    key = present[0]
    from dayfields import hosted_or_accepted
    from db import SpecialDay

    if key == "special_day_id":
        number, message = as_int(request_arg(key), key)
        if message:
            return failure_response(message, 400)
        day = SpecialDay.query.filter_by(id=number, user_id=user.id).first()
        if day is None:
            return failure_response("Special day not found")
        person = day.person
        target = {"special_day_id": day.id, "person_id": None, "event_id": None}
    elif key == "person_id":
        person, error = owned_person(user, request_arg(key))
        if error:
            return error
        target = {"special_day_id": None, "person_id": person.id, "event_id": None}
    else:
        event, error = hosted_or_accepted(user, request_arg(key))
        if error:
            return error
        person = contact_for_honoree(user, event.honoree_user_id)
        target = {"special_day_id": None, "person_id": None, "event_id": event.id}

    gifts = []
    moments = []
    if person is not None and person.linked_user is not None and (
        person.linked_user.id == user.id or are_friends(user, person.linked_user)
    ):
        for item in person.linked_user.wishlist_items:
            if (item.kind or "gift") == "gift":
                gifts.append(item.serialize_for(user))
            elif item.kind == "activity":
                moments.append(item.serialize_for(user))
    if person is not None:
        gifts.extend(gift.serialize() for gift in person.gifts)
    checklist = [row.serialize() for row in checklist_rows(user, **target)]
    return success_response({
        "person": None if person is None else person.simple_serialize(),
        "gifts": gifts,
        "moments": moments,
        "checklist": checklist,
    })


def request_arg(key):
    """
    The query value, or None when it was left off
    """
    from flask import request
    raw = request.args.get(key)
    if raw is None or raw == "":
        return None
    try:
        return int(raw)
    except ValueError:
        return raw


@plans_bp.route("/api/checklist/", methods=["POST"])
def add_checklist_item():
    """
    Adds a private to-do. target has exactly one id.
    """
    user = get_current_user()
    if user is None:
        return failure_response("Invalid or expired session token", 401)
    body = get_body()
    string_error = check_strings(body, ["text"])
    if string_error:
        return failure_response(string_error, 400)
    text = body.get("text")
    if not isinstance(text, str) or not text.strip():
        return failure_response("Missing text", 400)
    if len(text) > 500:
        return failure_response("text must be at most 500 characters", 400)
    target = body.get("target")
    if not isinstance(target, dict):
        return failure_response(
            "target must set exactly one of special_day_id, person_id or event_id", 400
        )
    keys = [key for key in TARGET_KEYS if key in target and target[key] is not None]
    if len(keys) != 1 or any(key in target and key not in keys for key in target):
        return failure_response(
            "target must set exactly one of special_day_id, person_id or event_id", 400
        )
    key = keys[0]
    row = ChecklistItem(user_id=user.id, text=text.strip(), done=False)
    if key == "person_id":
        person, error = owned_person(user, target[key])
        if error:
            return error
        row.person_id = person.id
    elif key == "special_day_id":
        from db import SpecialDay
        number, message = as_int(target[key], key)
        if message:
            return failure_response(message, 400)
        day = SpecialDay.query.filter_by(id=number, user_id=user.id).first()
        if day is None:
            return failure_response("Special day not found")
        row.special_day_id = day.id
    else:
        from dayfields import hosted_or_accepted
        event, error = hosted_or_accepted(user, target[key])
        if error:
            return error
        row.event_id = event.id
    db.session.add(row)
    db.session.commit()
    return success_response(row.serialize(), 201)


def my_checklist(user, item_id):
    """
    A checklist row this user owns
    """
    row = ChecklistItem.query.filter_by(id=item_id, user_id=user.id).first()
    if row is None:
        return None, failure_response("Checklist item not found")
    return row, None


@plans_bp.route("/api/checklist/<int:item_id>/", methods=["PATCH"])
def update_checklist_item(item_id):
    """
    Edits the text or the checkbox on one of my to-dos
    """
    user = get_current_user()
    if user is None:
        return failure_response("Invalid or expired session token", 401)
    row, error = my_checklist(user, item_id)
    if error:
        return error
    body = get_body()
    if "text" in body:
        if not isinstance(body["text"], str) or not body["text"].strip():
            return failure_response("text cannot be empty", 400)
        if len(body["text"]) > 500:
            return failure_response("text must be at most 500 characters", 400)
        row.text = body["text"].strip()
    if "done" in body:
        flag = require_bool(body["done"], "done")
        if flag:
            return failure_response(flag, 400)
        row.done = body["done"]
    db.session.commit()
    return success_response(row.serialize())


@plans_bp.route("/api/checklist/<int:item_id>/", methods=["DELETE"])
def delete_checklist_item(item_id):
    """
    Deletes one of my to-dos
    """
    user = get_current_user()
    if user is None:
        return failure_response("Invalid or expired session token", 401)
    row, error = my_checklist(user, item_id)
    if error:
        return error
    data = row.serialize()
    db.session.delete(row)
    db.session.commit()
    return success_response(data)


@plans_bp.route("/api/events/<int:event_id>/tasks/", methods=["GET"])
def list_tasks(event_id):
    """
    The shared to-dos. Crew only.
    """
    user = get_current_user()
    if user is None:
        return failure_response("Invalid or expired session token", 401)
    event, error = require_crew(user, event_id)
    if error:
        return error
    return success_response({"tasks": [task.serialize() for task in event.tasks]})


@plans_bp.route("/api/events/<int:event_id>/tasks/", methods=["POST"])
def add_task(event_id):
    """
    Adds a to-do. Any crew member can add one.
    """
    user = get_current_user()
    if user is None:
        return failure_response("Invalid or expired session token", 401)
    event, error = require_crew(user, event_id)
    if error:
        return error
    body = get_body()
    title = body.get("title")
    if not isinstance(title, str) or not title.strip():
        return failure_response("Missing title", 400)
    assignee_id = None
    if "assignee_id" in body and body["assignee_id"] is not None:
        number, message = as_int(body["assignee_id"], "assignee_id")
        if message:
            return failure_response(message, 400)
        if not assignee_ok(event, number):
            return failure_response("Assignee must be the host or an accepted guest", 400)
        assignee_id = number
    task = EventTask(
        event_id=event.id, title=title.strip(), assignee_id=assignee_id,
        done=False, created_by=user.id,
    )
    db.session.add(task)
    db.session.commit()
    return success_response(task.serialize(), 201)


def load_task(user, task_id):
    """
    A task on an event this user is crew for
    """
    task = EventTask.query.filter_by(id=task_id).first()
    if task is None:
        return None, None, failure_response("Task not found")
    if crew_status(user, task.event) is None:
        return None, None, failure_response("Only the crew can do this", 403)
    return task, task.event, None


@plans_bp.route("/api/tasks/<int:task_id>/", methods=["PATCH"])
def update_task(task_id):
    """
    Ticks, retitles, or reassigns a to-do
    """
    user = get_current_user()
    if user is None:
        return failure_response("Invalid or expired session token", 401)
    task, event, error = load_task(user, task_id)
    if error:
        return error
    body = get_body()
    if "title" in body:
        if not isinstance(body["title"], str) or not body["title"].strip():
            return failure_response("title cannot be empty", 400)
        task.title = body["title"].strip()
    if "done" in body:
        flag = require_bool(body["done"], "done")
        if flag:
            return failure_response(flag, 400)
        task.done = body["done"]
    if "assignee_id" in body:
        if body["assignee_id"] is None:
            task.assignee_id = None
        else:
            number, message = as_int(body["assignee_id"], "assignee_id")
            if message:
                return failure_response(message, 400)
            if not assignee_ok(event, number):
                return failure_response("Assignee must be the host or an accepted guest", 400)
            task.assignee_id = number
    db.session.commit()
    return success_response(task.serialize())


@plans_bp.route("/api/tasks/<int:task_id>/", methods=["DELETE"])
def delete_task(task_id):
    """
    Deletes a to-do. The creator, host, or co-host can do this.
    """
    user = get_current_user()
    if user is None:
        return failure_response("Invalid or expired session token", 401)
    task, event, error = load_task(user, task_id)
    if error:
        return error
    if not can_delete(user, event, task.created_by):
        return failure_response("Only the creator, host, or co-host can delete this", 403)
    data = task.serialize()
    db.session.delete(task)
    db.session.commit()
    return success_response(data)


@plans_bp.route("/api/events/<int:event_id>/votes/")
def list_votes(event_id):
    """
    The poll. Crew only.
    """
    user = get_current_user()
    if user is None:
        return failure_response("Invalid or expired session token", 401)
    event, error = require_crew(user, event_id)
    if error:
        return error
    return success_response({"options": vote_payload(event, user)})


@plans_bp.route("/api/events/<int:event_id>/votes/", methods=["POST"])
def add_vote_option(event_id):
    """
    Adds a poll option
    """
    user = get_current_user()
    if user is None:
        return failure_response("Invalid or expired session token", 401)
    event, error = require_crew(user, event_id)
    if error:
        return error
    text = get_body().get("text")
    if not isinstance(text, str) or not text.strip():
        return failure_response("Missing text", 400)
    option = VoteOption(event_id=event.id, text=text.strip(), created_by=user.id)
    db.session.add(option)
    db.session.commit()
    return success_response({"id": option.id, "text": option.text, "votes": 0, "voted_by_me": False}, 201)


@plans_bp.route("/api/vote-options/<int:option_id>/vote/", methods=["POST"])
def cast_vote(option_id):
    """
    Votes for an option. Voting again moves the vote. The same option removes it.
    """
    user = get_current_user()
    if user is None:
        return failure_response("Invalid or expired session token", 401)
    option = VoteOption.query.filter_by(id=option_id).first()
    if option is None:
        return failure_response("Vote option not found")
    if crew_status(user, option.event) is None:
        return failure_response("Only the crew can do this", 403)
    current = (
        Vote.query.join(VoteOption)
        .filter(VoteOption.event_id == option.event_id, Vote.user_id == user.id)
        .first()
    )
    if current is not None and current.option_id == option.id:
        db.session.delete(current)
    else:
        if current is not None:
            db.session.delete(current)
            db.session.flush()
        db.session.add(Vote(option_id=option.id, user_id=user.id))
    db.session.commit()
    return success_response({"options": vote_payload(option.event, user)})


@plans_bp.route("/api/vote-options/<int:option_id>/", methods=["DELETE"])
def delete_vote_option(option_id):
    """
    Removes a poll option. The creator, host, or co-host can do this.
    """
    user = get_current_user()
    if user is None:
        return failure_response("Invalid or expired session token", 401)
    option = VoteOption.query.filter_by(id=option_id).first()
    if option is None:
        return failure_response("Vote option not found")
    if crew_status(user, option.event) is None:
        return failure_response("Only the crew can do this", 403)
    if not can_delete(user, option.event, option.created_by):
        return failure_response("Only the creator, host, or co-host can delete this", 403)
    db.session.delete(option)
    db.session.commit()
    return success_response({"id": option_id})


@plans_bp.route("/api/events/<int:event_id>/moments/", methods=["GET"])
def list_moments(event_id):
    """
    Shared moments. Crew only.
    """
    user = get_current_user()
    if user is None:
        return failure_response("Invalid or expired session token", 401)
    event, error = require_crew(user, event_id)
    if error:
        return error
    return success_response({"moments": [moment.serialize() for moment in event.moments]})


@plans_bp.route("/api/events/<int:event_id>/moments/", methods=["POST"])
def add_moment(event_id):
    """
    Adds a moment, or copies one from a crew member's activity wishlist
    """
    user = get_current_user()
    if user is None:
        return failure_response("Invalid or expired session token", 401)
    event, error = require_crew(user, event_id)
    if error:
        return error
    body = get_body()
    title = body.get("title")
    note = body.get("note")
    if "wishlist_item_id" in body and body["wishlist_item_id"] is not None:
        number, message = as_int(body["wishlist_item_id"], "wishlist_item_id")
        if message:
            return failure_response(message, 400)
        item = WishlistItem.query.filter_by(id=number).first()
        if item is None or (item.kind or "gift") != "activity":
            return failure_response("Wishlist item not found")
        if item.user_id != user.id and not are_friends(user, item.owner):
            return failure_response("Wishlist item not found")
        crew_ids = {member["id"] for member in event.crew()}
        if item.user_id not in crew_ids:
            return failure_response("Wishlist item not found")
        title = item.name
        note = item.note
    if not isinstance(title, str) or not title.strip():
        return failure_response("Missing title", 400)
    if note is not None and not isinstance(note, str):
        return failure_response("note must be a string", 400)
    moment = EventMoment(
        event_id=event.id, title=title.strip(), note=note, done=False, created_by=user.id
    )
    db.session.add(moment)
    db.session.commit()
    return success_response(moment.serialize(), 201)


def load_moment(user, moment_id):
    """
    A moment on an event this user is crew for
    """
    moment = EventMoment.query.filter_by(id=moment_id).first()
    if moment is None:
        return None, None, failure_response("Moment not found")
    if crew_status(user, moment.event) is None:
        return None, None, failure_response("Only the crew can do this", 403)
    return moment, moment.event, None


@plans_bp.route("/api/moments/<int:moment_id>/", methods=["PATCH"])
def update_moment(moment_id):
    """
    Edits a shared moment
    """
    user = get_current_user()
    if user is None:
        return failure_response("Invalid or expired session token", 401)
    moment, _event, error = load_moment(user, moment_id)
    if error:
        return error
    body = get_body()
    if "title" in body:
        if not isinstance(body["title"], str) or not body["title"].strip():
            return failure_response("title cannot be empty", 400)
        moment.title = body["title"].strip()
    if "note" in body:
        if body["note"] is not None and not isinstance(body["note"], str):
            return failure_response("note must be a string", 400)
        moment.note = body["note"]
    if "done" in body:
        flag = require_bool(body["done"], "done")
        if flag:
            return failure_response(flag, 400)
        moment.done = body["done"]
    db.session.commit()
    return success_response(moment.serialize())


@plans_bp.route("/api/moments/<int:moment_id>/", methods=["DELETE"])
def delete_moment(moment_id):
    """
    Deletes a moment. The creator, host, or co-host can do this.
    """
    user = get_current_user()
    if user is None:
        return failure_response("Invalid or expired session token", 401)
    moment, event, error = load_moment(user, moment_id)
    if error:
        return error
    if not can_delete(user, event, moment.created_by):
        return failure_response("Only the creator, host, or co-host can delete this", 403)
    data = moment.serialize()
    db.session.delete(moment)
    db.session.commit()
    return success_response(data)


@plans_bp.route("/api/events/<int:event_id>/share-link/", methods=["POST"])
def share_link(event_id):
    """
    Mints a join code. Host or co-host only.
    """
    user = get_current_user()
    if user is None:
        return failure_response("Invalid or expired session token", 401)
    event, error = get_my_event(user, event_id, cohost=True)
    if error:
        return error
    for _attempt in range(5):
        code = secrets.token_hex(4)
        if Event.query.filter_by(join_code=code).first() is None:
            event.join_code = code
            db.session.commit()
            return success_response({"code": code})
    return failure_response("Could not create a join code", 500)


@plans_bp.route("/api/events/join/", methods=["POST"])
def join_event():
    """
    Accepts a join code. The user must already be friends with the host.
    """
    user = get_current_user()
    if user is None:
        return failure_response("Invalid or expired session token", 401)
    code = get_body().get("code")
    if not isinstance(code, str) or not code.strip():
        return failure_response("Missing code", 400)
    event = Event.query.filter_by(join_code=code.strip()).first()
    if event is None:
        return failure_response("Event not found")
    if event.host_id == user.id:
        return success_response(event.serialize())
    if not are_friends(user, event.host):
        return failure_response("You can only join a friend's event", 403)
    invitation = find_invitation(event, user)
    if invitation is None:
        invitation = Invitation(event_id=event.id, receiver_id=user.id, status="accepted")
        db.session.add(invitation)
    else:
        invitation.status = "accepted"
    db.session.commit()
    return success_response(event.serialize())


@plans_bp.route("/api/events/<int:event_id>/plan/")
def get_plan(event_id):
    """
    The Plan Together page. Host or accepted guest only.
    """
    user = get_current_user()
    if user is None:
        return failure_response("Invalid or expired session token", 401)
    event, error = require_crew(user, event_id)
    if error:
        return error
    role = crew_status(user, event)
    data = {
        "event": event.serialize(),
        "crew": event.crew(),
        "tasks": [task.serialize() for task in event.tasks],
        "votes": vote_payload(event, user),
        "moments": [moment.serialize() for moment in event.moments],
    }
    if role in ("host", "cohost"):
        data["join_code"] = event.join_code
    return success_response(data)

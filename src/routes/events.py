"""
Group celebration events and invitations.  Owner: Alya

Routes:
  GET    /api/events/                         events I host, and events I am invited to
  POST   /api/events/                         create an event
  GET    /api/events/<id>/                    one event (host, and guests who have not declined)
  PATCH  /api/events/<id>/                    edit (host only)
  DELETE /api/events/<id>/                    delete (host only)
  POST   /api/events/<id>/invitations/        invite friends {user_ids} (host only)
  DELETE /api/events/<id>/invitations/<uid>/  cancel an invitation (host only)
  POST   /api/events/<id>/rsvp/               {status: going, maybe, or declined}

Times are UTC, "YYYY-MM-DDTHH:MM:SSZ".
If the honoree is linked to an app user, that user never sees the event.
"""

import datetime

from flask import Blueprint

from db import RSVP_STATUSES, Event, Invitation, Person, User, db
from routes.friends import are_friends
from utils import check_strings, failure_response, get_body, get_current_user, success_response

events_bp = Blueprint("events", __name__)

EVENT_TIME_FORMAT = "%Y-%m-%dT%H:%M:%SZ"
SEEING_STATUSES = ["pending", "going", "maybe"]


# ---------- helper functions ----------


def parse_event_time(value):
    """
    Turns "YYYY-MM-DDTHH:MM:SSZ" into a naive UTC datetime, or None.

    The Z is required. An offset or a time with no zone is rejected.
    """
    if not isinstance(value, str):
        return None
    try:
        return datetime.datetime.strptime(value, EVENT_TIME_FORMAT)
    except ValueError:
        return None


def event_json(event, user):
    """
    The event as `user` may see it. The honoree is included for the host only.
    """
    return event.serialize(for_host=event.host_id == user.id)


def find_invitation(event, user):
    """
    Returns `user`'s invitation to `event`, or None
    """
    return Invitation.query.filter_by(event_id=event.id, receiver_id=user.id).first()


def get_visible_event(user, event_id):
    """
    Finds an event that `user` may see: they host it or were invited.
    Returns (event, None) if allowed, or (None, error_response) if not.
    """
    event = Event.query.filter_by(id=event_id).first()
    # A surprise honoree gets the same answer as a missing event.
    if event is None or event.hidden_from(user):
        return None, failure_response("Event not found")
    invitation = find_invitation(event, user)
    if event.host_id != user.id and (
        invitation is None or invitation.status not in SEEING_STATUSES
    ):
        return None, failure_response("You are not part of this event", 403)
    return event, None


def get_my_event(user, event_id):
    """
    Finds an event that `user` hosts.
    Returns (event, None) if allowed, or (None, error_response) if not.
    """
    event = Event.query.filter_by(id=event_id).first()
    if event is None:
        return None, failure_response("Event not found")
    if event.host_id != user.id:
        return None, failure_response("Only the host can do this", 403)
    return event, None


def check_honoree(user, person_id):
    """
    Returns (person, None) when `person_id` is one of `user`'s contacts.
    None means the field was not sent. An error response means it is invalid.
    """
    if person_id is None:
        return None, None
    if isinstance(person_id, bool) or not isinstance(person_id, int):
        return None, failure_response("honoree_person_id must be a contact id", 400)
    person = Person.query.filter_by(id=person_id, user_id=user.id).first()
    if person is None:
        return None, failure_response("Contact not found")
    return person, None


# ---------- events ----------


@events_bp.route("/api/events/")
def get_events():
    """
    Returns the events the logged-in user hosts and the ones they are invited to
    """
    # Logged in?
    user = get_current_user()
    if user is None:
        return failure_response("Invalid or expired session token", 401)

    invited = [
        invitation.event
        for invitation in user.invitations
        if invitation.status in SEEING_STATUSES and not invitation.event.hidden_from(user)
    ]
    hosting = sorted(user.hosted_events, key=lambda event: event.starts_at)
    invited.sort(key=lambda event: event.starts_at)
    return success_response(
        {
            "hosting": [event_json(event, user) for event in hosting],
            "invited": [event_json(event, user) for event in invited],
        }
    )


@events_bp.route("/api/events/", methods=["POST"])
def create_event():
    """
    Creates an event hosted by the logged-in user.
    title and starts_at are required; location and description are optional.
    """
    # Logged in?
    user = get_current_user()
    if user is None:
        return failure_response("Invalid or expired session token", 401)

    # Read the body
    body = get_body()
    title = body.get("title")
    string_error = check_strings(body, ["title", "location", "description"])
    if string_error:
        return failure_response(string_error, 400)
    if not title or (isinstance(title, str) and not title.strip()) or body.get("starts_at") is None:
        return failure_response("Missing title or starts_at", 400)

    starts_at = parse_event_time(body.get("starts_at"))
    if starts_at is None:
        return failure_response("starts_at must be YYYY-MM-DDTHH:MM:SSZ", 400)
    ends_at = None
    if body.get("ends_at") is not None:
        ends_at = parse_event_time(body.get("ends_at"))
        if ends_at is None:
            return failure_response("ends_at must be YYYY-MM-DDTHH:MM:SSZ", 400)
    honoree, error = check_honoree(user, body.get("honoree_person_id"))
    if error:
        return error

    event = Event(
        host_id=user.id,
        title=title,
        starts_at=starts_at,
        ends_at=ends_at,
        location=body.get("location"),
        description=body.get("description"),
        honoree_person_id=None if honoree is None else honoree.id,
    )
    db.session.add(event)
    db.session.commit()
    return success_response(event_json(event, user), 201)


@events_bp.route("/api/events/<int:event_id>/")
def get_event(event_id):
    """
    Returns one event with its invitations (host and invited users only)
    """
    # Logged in?
    user = get_current_user()
    if user is None:
        return failure_response("Invalid or expired session token", 401)

    # Can this user see it?
    event, error = get_visible_event(user, event_id)
    if error is not None:
        return error
    return success_response(event_json(event, user))


@events_bp.route("/api/events/<int:event_id>/", methods=["PATCH"])
def update_event(event_id):
    """
    Edits an event. Only the fields that are sent are changed (host only).
    """
    # Logged in?
    user = get_current_user()
    if user is None:
        return failure_response("Invalid or expired session token", 401)

    # Is this user the host?
    event, error = get_my_event(user, event_id)
    if error is not None:
        return error

    # Check the new values before changing anything
    body = get_body()
    string_error = check_strings(body, ["title", "location", "description"])
    if string_error:
        return failure_response(string_error, 400)
    if "title" in body and isinstance(body["title"], str) and not body["title"].strip():
        return failure_response("title cannot be empty", 400)
    if "starts_at" in body:
        starts_at = parse_event_time(body["starts_at"])
        if starts_at is None:
            return failure_response("starts_at must be YYYY-MM-DDTHH:MM:SSZ", 400)
        event.starts_at = starts_at
    if "ends_at" in body:
        if body["ends_at"] is None:
            event.ends_at = None
        else:
            ends_at = parse_event_time(body["ends_at"])
            if ends_at is None:
                return failure_response("ends_at must be YYYY-MM-DDTHH:MM:SSZ", 400)
            event.ends_at = ends_at
    if "honoree_person_id" in body:
        if body["honoree_person_id"] is None:
            event.honoree_person_id = None
        else:
            honoree, error = check_honoree(user, body["honoree_person_id"])
            if error:
                return error
            event.honoree_person_id = honoree.id
    for field in ("title", "location", "description"):
        if field in body:
            setattr(event, field, body[field])
    db.session.commit()
    return success_response(event_json(event, user))


@events_bp.route("/api/events/<int:event_id>/", methods=["DELETE"])
def delete_event(event_id):
    """
    Deletes an event and its invitations (host only)
    """
    # Logged in?
    user = get_current_user()
    if user is None:
        return failure_response("Invalid or expired session token", 401)

    # Is this user the host?
    event, error = get_my_event(user, event_id)
    if error is not None:
        return error

    data = event_json(event, user)
    db.session.delete(event)
    db.session.commit()
    return success_response(data)


# ---------- invitations ----------


@events_bp.route("/api/events/<int:event_id>/invitations/", methods=["POST"])
def invite_to_event(event_id):
    """
    The host invites one of their friends to the event.
    Inviting someone who declined before sends the invitation again.
    """
    # Logged in?
    user = get_current_user()
    if user is None:
        return failure_response("Invalid or expired session token", 401)

    # Is this user the host?
    event, error = get_my_event(user, event_id)
    if error is not None:
        return error

    body = get_body()
    user_ids = body.get("user_ids")
    if not isinstance(user_ids, list) or not user_ids:
        return failure_response("Missing user_ids", 400)
    if any(isinstance(user_id, bool) or not isinstance(user_id, int) for user_id in user_ids):
        return failure_response("user_ids must be a list of user ids", 400)

    # Check every id before writing, so a bad id does not invite the others.
    invites = []
    for other_id in dict.fromkeys(user_ids):
        if other_id == user.id:
            return failure_response("You are already the host", 400)
        other = User.query.filter_by(id=other_id).first()
        if other is None:
            return failure_response("User not found")
        if not are_friends(user, other):
            return failure_response("You can only invite your friends", 400)
        invitation = find_invitation(event, other)
        if invitation is not None and invitation.status != "declined":
            return failure_response("This user is already invited", 409)
        invites.append((other, invitation))

    for other, invitation in invites:
        if invitation is None:
            db.session.add(Invitation(event_id=event.id, receiver_id=other.id))
        else:
            invitation.status = "pending"
    db.session.commit()
    return success_response(event_json(event, user), 201)


@events_bp.route("/api/events/<int:event_id>/invitations/<int:other_id>/", methods=["DELETE"])
def remove_invitation(event_id, other_id):
    """
    The host cancels someone's invitation (removes them as a guest if they accepted)
    """
    # Logged in?
    user = get_current_user()
    if user is None:
        return failure_response("Invalid or expired session token", 401)

    # Is this user the host?
    event, error = get_my_event(user, event_id)
    if error is not None:
        return error

    # Was this user invited?
    invitation = Invitation.query.filter_by(event_id=event.id, receiver_id=other_id).first()
    if invitation is None:
        return failure_response("This user is not invited")

    db.session.delete(invitation)
    db.session.commit()
    return success_response(event_json(event, user))


@events_bp.route("/api/events/<int:event_id>/rsvp/", methods=["POST"])
def rsvp(event_id):
    """
    Sets my invitation to going, maybe, or declined
    """
    user = get_current_user()
    if user is None:
        return failure_response("Invalid or expired session token", 401)

    event = Event.query.filter_by(id=event_id).first()
    if event is None or event.hidden_from(user):
        return failure_response("Event not found")
    invitation = find_invitation(event, user)
    if invitation is None:
        return failure_response("You are not invited to this event", 403)

    status = get_body().get("status")
    if status not in RSVP_STATUSES:
        return failure_response("status must be going, maybe or declined", 400)
    invitation.status = status
    db.session.commit()
    return success_response(invitation.simple_serialize())

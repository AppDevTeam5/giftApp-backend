"""
Accounts and login.  Owner: Ziyu

Routes:
  POST /api/register/   create an account; returns user + tokens
  POST /api/login/      log in; returns user + tokens
  POST /api/session/    send the update token as Bearer; returns fresh tokens
  POST /api/logout/     end the current session

Every protected route elsewhere uses utils.get_current_user().
The app sends the session token as:  Authorization: Bearer <session_token>

The database stores sha256 digests of the session and update tokens.
Five failed logins for one email in 15 minutes return 429, including
for an email that has no account. A later success clears that counter.
"""

import datetime

from flask import Blueprint, request

from db import LoginAttempt, User, db, hash_token
from utils import (
    check_strings,
    failure_response,
    get_body,
    get_current_user,
    normalize_email,
    success_response,
)

auth_bp = Blueprint("auth", __name__)

LOGIN_FAILURE_LIMIT = 5
LOGIN_WINDOW = datetime.timedelta(minutes=15)
LOGIN_LIMIT_ERROR = "Too many failed login attempts. Try again later"


def tokens(user):
    """
    The raw token fields the client keeps after register, login or refresh.

    These are not the digests stored on the user row.
    """
    return {
        "session_token": user._raw_session_token,
        "session_expiration": user.session_expiration.isoformat(),
        "update_token": user._raw_update_token,
    }


def login_is_limited(email):
    """
    True when this email already has 5 failed logins in the current window
    """
    row = LoginAttempt.query.filter_by(email=email).first()
    if row is None:
        return False
    if datetime.datetime.now() - row.window_start >= LOGIN_WINDOW:
        return False
    return row.failures >= LOGIN_FAILURE_LIMIT


def record_login_failure(email):
    """
    Counts one failed login. Returns True when this failure reaches the limit.
    """
    now = datetime.datetime.now()
    row = LoginAttempt.query.filter_by(email=email).first()
    if row is None:
        row = LoginAttempt(email=email, failures=0, window_start=now)
        db.session.add(row)
    elif now - row.window_start >= LOGIN_WINDOW:
        row.failures = 0
        row.window_start = now
    row.failures += 1
    db.session.commit()
    return row.failures >= LOGIN_FAILURE_LIMIT


def clear_login_failures(email):
    """
    Forgets failed logins for this email after a successful login
    """
    row = LoginAttempt.query.filter_by(email=email).first()
    if row is not None:
        db.session.delete(row)


def is_valid_birthday(month, day, year=None):
    """
    True if month/day (and year, if given) form a real date.
    Uses 2000 (a leap year) when there is no year, so Feb 29 is allowed.
    """
    try:
        datetime.date(year if year is not None else 2000, month, day)
        return True
    except (TypeError, ValueError):
        return False


@auth_bp.route("/api/register/", methods=["POST"])
def register():
    """
    Creates an account and logs the user in
    """
    body = get_body()
    email = body.get("email")
    password = body.get("password")
    name = body.get("name")
    birth_month = body.get("birth_month")
    birth_day = body.get("birth_day")
    birth_year = body.get("birth_year")

    if not email or not password or not name or birth_month is None or birth_day is None:
        return failure_response(
            "Missing email, password, name, birth_month or birth_day", 400
        )
    string_error = check_strings(body, ["email", "password", "name"])
    if string_error:
        return failure_response(string_error, 400)
    email, email_error = normalize_email(email)
    if email_error:
        return failure_response(email_error, 400)
    if not name.strip():
        return failure_response(
            "Missing email, password, name, birth_month or birth_day", 400
        )
    if not is_valid_birthday(birth_month, birth_day, birth_year):
        return failure_response("Invalid birthday", 400)
    if User.query.filter_by(email=email).first() is not None:
        return failure_response("An account with this email already exists", 409)

    user = User(
        email=email,
        password=password,
        name=name,
        birth_month=birth_month,
        birth_day=birth_day,
        birth_year=birth_year,
    )
    db.session.add(user)
    db.session.commit()
    return success_response({"user": user.serialize(), **tokens(user)}, 201)


@auth_bp.route("/api/login/", methods=["POST"])
def login():
    """
    Logs in with email and password; returns fresh tokens
    """
    body = get_body()
    email = body.get("email")
    password = body.get("password")
    if not email or not password:
        return failure_response("Missing email or password", 400)
    string_error = check_strings(body, ["email", "password"])
    if string_error:
        return failure_response(string_error, 400)
    email, email_error = normalize_email(email)
    if email_error:
        return failure_response(email_error, 400)
    if login_is_limited(email):
        return failure_response(LOGIN_LIMIT_ERROR, 429)

    user = User.query.filter_by(email=email).first()
    if user is None or not user.verify_password(password):
        if record_login_failure(email):
            return failure_response(LOGIN_LIMIT_ERROR, 429)
        return failure_response("Incorrect email or password", 401)

    clear_login_failures(email)
    user.renew_session()
    db.session.commit()
    return success_response({"user": user.serialize(), **tokens(user)})


@auth_bp.route("/api/session/", methods=["POST"])
def refresh_session():
    """
    Exchanges the update token (sent as Bearer) for fresh tokens
    """
    header = request.headers.get("Authorization", "")
    update_token = header.replace("Bearer ", "", 1).strip()
    if not update_token:
        return failure_response("Missing update token", 401)

    user = User.query.filter_by(update_token=hash_token(update_token)).first()
    if user is None:
        return failure_response("Invalid update token", 401)

    user.renew_session()
    db.session.commit()
    return success_response(tokens(user))


@auth_bp.route("/api/logout/", methods=["POST"])
def logout():
    """
    Ends the current session by expiring the session token now
    """
    user = get_current_user()
    if user is None:
        return failure_response("Invalid or expired session token", 401)

    user.session_expiration = datetime.datetime.now()
    db.session.commit()
    return success_response({"message": "Logged out"})

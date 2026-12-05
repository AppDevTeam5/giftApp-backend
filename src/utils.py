"""
Shared helpers used by every route file.
"""

import json
import re
import urllib.parse

from flask import request

from db import User, hash_token

# One @, no spaces, and a dot in the domain. Good enough to catch typos.
EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def success_response(data, code=200):
    """
    Returns a JSON success response with the given data and status code
    """
    return json.dumps(data), code


def failure_response(message, code=404):
    """
    Returns a JSON error response with the given message and status code
    """
    return json.dumps({"error": message}), code


def check_strings(body, fields):
    """
    Returns an error message if any of `fields` was sent and is not a string.
    A missing field or JSON null is allowed, so optional text can be cleared.
    """
    for field in fields:
        if field not in body or body[field] is None:
            continue
        if not isinstance(body[field], str):
            return "%s must be a string" % field
    return None


def normalize_email(value):
    """
    Returns (lowercase trimmed email, None), or (None, error message).
    """
    if not isinstance(value, str):
        return None, "email must be a string"
    email = value.strip().lower()
    if EMAIL_PATTERN.fullmatch(email) is None:
        return None, "email must look like an email address"
    return email, None


IMAGE_PATTERN = re.compile(r"^asset:[A-Za-z0-9_-]{1,64}$")


def check_image_url(value):
    """
    An https URL, an asset: name, or null. Returns an error message otherwise.
    """
    if value is None:
        return None
    if not isinstance(value, str):
        return "image_url must be a string"
    if len(value) > 500:
        return "image_url must be at most 500 characters"
    if IMAGE_PATTERN.fullmatch(value):
        return None
    parsed = urllib.parse.urlparse(value)
    if parsed.scheme == "https" and parsed.hostname:
        return None
    return "image_url must be an https URL or an asset: name"


def get_body():
    """
    Parses the JSON request body, returning an empty dict if it is
    missing or not valid JSON. Reads the raw body, so it works even if the
    app forgets the "Content-Type: application/json" header.
    """
    try:
        body = json.loads(request.get_data(as_text=True))
    except (TypeError, ValueError):
        return {}
    if not isinstance(body, dict):
        return {}
    return body


def get_current_user():
    """
    Reads the "Authorization: Bearer <session_token>" header and returns
    the logged-in User, or None if the token is missing, unknown or expired.

    Start every protected route with:

        user = get_current_user()
        if user is None:
            return failure_response("Invalid or expired session token", 401)
    """
    header = request.headers.get("Authorization", "")
    if not header.startswith("Bearer "):
        return None
    token = header[len("Bearer "):].strip()
    if not token:
        return None
    user = User.query.filter_by(session_token=hash_token(token)).first()
    if user is None or not user.verify_session_token(token):
        return None
    return user

"""Admin login and form protection.

There is one admin account: ADMIN_ID and ADMIN_PASSWORD in .env.
After login, the admin's id is kept in Flask's signed session cookie (signed with SECRET_KEY).

Every admin form also sends a hidden csrf_token, so other websites cannot submit
forms in the admin's name.
"""

import hmac
import secrets

from flask import abort, current_app, request, session

ADMIN_KEY = "admin_id"
CSRF_KEY = "csrf_token"


def is_configured() -> bool:
    return bool(current_app.config["ADMIN_ID"] and current_app.config["ADMIN_PASSWORD"])


def check_credentials(admin_id: str, password: str) -> bool:
    if not is_configured():
        return False
    # compare_digest takes the same time whether the first or the last character is wrong.
    id_ok = hmac.compare_digest(admin_id.encode(), current_app.config["ADMIN_ID"].encode())
    password_ok = hmac.compare_digest(password.encode(), current_app.config["ADMIN_PASSWORD"].encode())
    return id_ok and password_ok


def log_in(admin_id: str) -> None:
    session.clear()            # a fresh session on every login
    session.permanent = True   # expires after PERMANENT_SESSION_LIFETIME
    session[ADMIN_KEY] = admin_id


def log_out() -> None:
    session.clear()


def current_admin() -> str | None:
    return session.get(ADMIN_KEY)


def csrf_token() -> str:
    """The token to put in every admin form (created once per session)."""
    if CSRF_KEY not in session:
        session[CSRF_KEY] = secrets.token_urlsafe(32)
    return session[CSRF_KEY]


def check_csrf() -> None:
    expected = session.get(CSRF_KEY)
    sent = request.form.get(CSRF_KEY, "")
    if not expected or not hmac.compare_digest(sent.encode(), expected.encode()):
        abort(400, "This form has expired. Please go back, reload the page and try again.")

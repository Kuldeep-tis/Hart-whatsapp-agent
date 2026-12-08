"""JSON API used by the chat widget.

POST /api/chat                            send a message, get the agent's reply
GET  /api/sessions/<session_id>/messages  a session's chat history
"""

import re
import uuid

from flask import Blueprint, current_app, jsonify, request

from core import chat_service
from core.chat_service import ChatError
from database import repository

api_bp = Blueprint("api", __name__, url_prefix="/api")

GUEST_ID_PATTERN = re.compile(r"[A-Za-z0-9_.:@+-]{1,64}")   # browser id or phone number
HISTORY_PAGE_SIZE = 100


@api_bp.errorhandler(ChatError)
def chat_error(exc: ChatError):
    headers = {"Retry-After": "60"} if exc.status_code == 429 else {}
    return jsonify(error=exc.message), exc.status_code, headers


@api_bp.post("/chat")
def chat():
    if not current_app.extensions["rate_limiter"].allow(request.remote_addr or "unknown"):
        raise ChatError("You are sending messages too fast. Please wait a minute.", 429)

    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        raise ChatError("Send a JSON body.")

    result = chat_service.handle_message(
        agent_id=_agent_id(data.get("agent_id")),
        message=_message(data.get("message")),
        session_id=_optional_session_id(data.get("session_id")),
        guest_id=_optional_guest_id(data.get("guest_id")),
    )
    return jsonify(session_id=result.session_id, reply=result.reply)


@api_bp.get("/sessions/<session_id>/messages")
def session_messages(session_id: str):
    if not _is_uuid(session_id) or repository.get_session(session_id) is None:
        raise ChatError("Chat session not found.", 404)
    messages = repository.get_recent_messages(session_id, HISTORY_PAGE_SIZE)
    return jsonify(session_id=session_id, messages=[dict(row) for row in messages])


# ---------- Input validation ----------

def _agent_id(value) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= repository.MAX_ID:
        raise ChatError("agent_id must be a positive number.")
    return value


def _message(value) -> str:
    text = value.strip() if isinstance(value, str) else ""
    if not text:
        raise ChatError("Please type a message.")
    max_chars = current_app.config["CHAT_MAX_MESSAGE_CHARS"]
    if len(text) > max_chars:
        raise ChatError(f"Your message is too long (max {max_chars} characters).")
    try:
        text.encode("utf-8")   # JSON can carry broken characters (like a lone "\ud800") that can't be saved
    except UnicodeEncodeError:
        raise ChatError("Your message has characters that can't be read. Please type it again.") from None
    return text


def _optional_session_id(value) -> str | None:
    if value in (None, ""):
        return None
    if not isinstance(value, str) or not _is_uuid(value):
        raise ChatError("session_id is not valid.")
    return value


def _optional_guest_id(value) -> str | None:
    if value in (None, ""):
        return None
    if not isinstance(value, str) or not GUEST_ID_PATTERN.fullmatch(value):
        raise ChatError("guest_id is not valid.")
    return value


def _is_uuid(value: str) -> bool:
    try:
        return str(uuid.UUID(value)) == value
    except ValueError:
        return False

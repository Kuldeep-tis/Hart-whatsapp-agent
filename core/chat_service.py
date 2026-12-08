"""One chat turn: the guest's message in, the agent's reply out.

    1. Hide card numbers, CVVs and OTPs in the message (core/privacy.py).
    2. Load the agent and its hotel knowledge base, and the session's recent history.
    3. Send system instruction + recent history + new message + the hotel's tools to Gemini.
       Gemini decides whether it needs a tool (room types, availability, prices).
    4. Save the message and the reply (in a new session if needed), and return the reply.

The web chat API uses handle_message() today; a WhatsApp webhook can call it the same way
(with the guest's phone number as guest_id).
"""

import logging
from dataclasses import dataclass
from datetime import date

from flask import current_app

from core.gemini_client import GeminiClient, LLMError
from core.privacy import mask_payment_details
from core.prompts import build_system_instruction
from core.tools import build_tools
from database import repository

logger = logging.getLogger(__name__)


class ChatError(Exception):
    """A problem we can show to the guest. status_code is the HTTP status to answer with."""

    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


@dataclass(frozen=True)
class ChatReply:
    session_id: str
    reply: str


def handle_message(agent_id: int, message: str, session_id: str | None = None,
                   guest_id: str | None = None) -> ChatReply:
    gemini = _gemini()
    message = mask_payment_details(message)
    agent = repository.get_active_agent(agent_id)
    if agent is None:
        raise ChatError("This chat agent does not exist or is not active.", 404)

    session = repository.get_session(session_id) if session_id else None
    if session is not None and session["agent_id"] == agent["id"]:
        history = repository.get_recent_messages(session_id, current_app.config["CHAT_HISTORY_LIMIT"])
    else:
        # No session yet, or an unknown / other agent's session: a new one is made below.
        session_id, history = None, []

    try:
        result = gemini.generate(
            build_system_instruction(agent, date.today()), history, message, tools=build_tools(agent["id"])
        )
    except LLMError as exc:
        logger.error("No reply for agent %s, session %s: %s", agent["id"], session_id or "(new)", exc)
        raise ChatError("Sorry, I can't reply right now. Please try again in a moment.", 503) from None

    if session_id is None:   # created only now, so a failed reply leaves no empty session
        session_id = repository.create_session(agent["id"], guest_id)
    repository.save_exchange(session_id, message, result.text, result.model)
    return ChatReply(session_id=session_id, reply=result.text)


def _gemini() -> GeminiClient:
    client = current_app.extensions.get("gemini")
    if client is None:
        logger.error("GEMINI_API_KEY is not set, so chats cannot be answered.")
        raise ChatError("The assistant is not available right now. Please try again later.", 503)
    return client

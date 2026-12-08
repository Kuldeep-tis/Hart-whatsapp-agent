"""Every SQL query the app runs, in one place.

Rows are sqlite3.Row objects: read them like dicts (row["name"]).
"""

import sqlite3
import uuid

from database.connection import get_db


# ---------- Chat agents ----------

def list_active_agents() -> list[sqlite3.Row]:
    return get_db().execute(
        "SELECT id, name, hotel_name FROM chat_agents WHERE is_active = 1 ORDER BY id"
    ).fetchall()


def get_active_agent(agent_id: int) -> sqlite3.Row | None:
    return get_db().execute(
        "SELECT id, name, hotel_name, knowledge_base FROM chat_agents WHERE id = ? AND is_active = 1",
        (agent_id,),
    ).fetchone()


# ---------- Chat agents: admin panel ----------

def list_all_agents() -> list[sqlite3.Row]:
    """Every agent, active or not, with how many chats it has had."""
    return get_db().execute(
        """
        SELECT a.id, a.name, a.hotel_name, a.is_active, a.updated_at,
               (SELECT COUNT(*) FROM chat_sessions s WHERE s.agent_id = a.id) AS chat_count
        FROM chat_agents a
        ORDER BY a.hotel_name, a.name
        """
    ).fetchall()


def get_agent(agent_id: int) -> sqlite3.Row | None:
    return get_db().execute(
        "SELECT id, name, hotel_name, knowledge_base, is_active FROM chat_agents WHERE id = ?", (agent_id,)
    ).fetchone()


def create_agent(name: str, hotel_name: str, knowledge_base: str, is_active: bool) -> int:
    """Raises sqlite3.IntegrityError if this hotel already has an agent with this name."""
    db = get_db()
    with db:
        cursor = db.execute(
            "INSERT INTO chat_agents (name, hotel_name, knowledge_base, is_active) VALUES (?, ?, ?, ?)",
            (name, hotel_name, knowledge_base, int(is_active)),
        )
    return cursor.lastrowid


def update_agent(agent_id: int, name: str, hotel_name: str, knowledge_base: str, is_active: bool) -> None:
    """Raises sqlite3.IntegrityError if this hotel already has another agent with this name."""
    db = get_db()
    with db:
        db.execute(
            """
            UPDATE chat_agents
            SET name = ?, hotel_name = ?, knowledge_base = ?, is_active = ?, updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
            """,
            (name, hotel_name, knowledge_base, int(is_active), agent_id),
        )


def set_agent_active(agent_id: int, is_active: bool) -> None:
    db = get_db()
    with db:
        db.execute(
            "UPDATE chat_agents SET is_active = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
            (int(is_active), agent_id),
        )


# ---------- Chat sessions ----------

def get_session(session_id: str) -> sqlite3.Row | None:
    return get_db().execute(
        "SELECT id, agent_id, guest_id FROM chat_sessions WHERE id = ?", (session_id,)
    ).fetchone()


def create_session(agent_id: int, guest_id: str | None) -> str:
    session_id = str(uuid.uuid4())
    db = get_db()
    with db:
        db.execute(
            "INSERT INTO chat_sessions (id, agent_id, guest_id) VALUES (?, ?, ?)",
            (session_id, agent_id, guest_id),
        )
    return session_id


# ---------- Chat messages ----------

def get_recent_messages(session_id: str, limit: int) -> list[sqlite3.Row]:
    """The last `limit` messages of a session, oldest first."""
    return get_db().execute(
        """
        SELECT role, content, created_at FROM (
            SELECT id, role, content, created_at FROM chat_messages
            WHERE session_id = ? ORDER BY id DESC LIMIT ?
        ) ORDER BY id
        """,
        (session_id, limit),
    ).fetchall()


def save_exchange(session_id: str, user_message: str, reply: str, model: str) -> None:
    """Save the guest's message and the agent's reply together (both or neither)."""
    db = get_db()
    with db:
        db.executemany(
            "INSERT INTO chat_messages (session_id, role, content, model) VALUES (?, ?, ?, ?)",
            [(session_id, "user", user_message, None), (session_id, "assistant", reply, model)],
        )
        db.execute("UPDATE chat_sessions SET updated_at = CURRENT_TIMESTAMP WHERE id = ?", (session_id,))

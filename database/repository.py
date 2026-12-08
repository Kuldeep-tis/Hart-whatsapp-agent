"""Every SQL query the app runs, in one place.

Rows are sqlite3.Row objects: read them like dicts (row["name"]).
"""

import sqlite3
import uuid

from database.connection import get_db

MAX_ID = 2**63 - 1   # the largest id SQLite can store; a bigger number can never match a row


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
               (SELECT COUNT(*) FROM chat_sessions s WHERE s.agent_id = a.id) AS chat_count,
               (SELECT COUNT(*) FROM room_types r WHERE r.agent_id = a.id) AS room_type_count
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


# ---------- Rooms ----------

ROOM_TYPE_FIELDS = ("name", "description", "bed_type", "max_adults", "max_children", "total_rooms", "base_price")


def list_room_types(agent_id: int) -> list[sqlite3.Row]:
    return get_db().execute(
        f"SELECT id, agent_id, {', '.join(ROOM_TYPE_FIELDS)} FROM room_types WHERE agent_id = ? ORDER BY base_price, name",
        (agent_id,),
    ).fetchall()


def get_room_type(room_type_id: int) -> sqlite3.Row | None:
    return get_db().execute(
        f"SELECT id, agent_id, {', '.join(ROOM_TYPE_FIELDS)} FROM room_types WHERE id = ?", (room_type_id,)
    ).fetchone()


def create_room_type(agent_id: int, **fields) -> int:
    """Raises sqlite3.IntegrityError if the hotel already has a room type with this name."""
    db = get_db()
    with db:
        cursor = db.execute(
            f"INSERT INTO room_types (agent_id, {', '.join(ROOM_TYPE_FIELDS)}) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (agent_id, *(fields[name] for name in ROOM_TYPE_FIELDS)),
        )
    return cursor.lastrowid


def update_room_type(room_type_id: int, **fields) -> None:
    """Raises sqlite3.IntegrityError if the hotel already has another room type with this name."""
    db = get_db()
    with db:
        db.execute(
            f"UPDATE room_types SET {', '.join(f'{name} = ?' for name in ROOM_TYPE_FIELDS)},"
            " updated_at = CURRENT_TIMESTAMP WHERE id = ?",
            (*(fields[name] for name in ROOM_TYPE_FIELDS), room_type_id),
        )


def delete_room_type(room_type_id: int) -> None:
    """Also deletes its date prices and availability (ON DELETE CASCADE)."""
    db = get_db()
    with db:
        db.execute("DELETE FROM room_types WHERE id = ?", (room_type_id,))


def list_date_overrides(agent_id: int, first_night: str, last_night: str) -> tuple[list, list]:
    """(prices, availability) set for specific nights between two dates, for all of a hotel's room types."""
    db = get_db()
    params = (agent_id, first_night, last_night)
    rates = db.execute(
        """
        SELECT r.room_type_id, r.stay_date, r.price FROM room_rates r
        JOIN room_types t ON t.id = r.room_type_id
        WHERE t.agent_id = ? AND r.stay_date BETWEEN ? AND ?
        """,
        params,
    ).fetchall()
    availability = db.execute(
        """
        SELECT a.room_type_id, a.stay_date, a.available_rooms FROM room_availability a
        JOIN room_types t ON t.id = a.room_type_id
        WHERE t.agent_id = ? AND a.stay_date BETWEEN ? AND ?
        """,
        params,
    ).fetchall()
    return rates, availability


def save_date_overrides(room_type_id: int, nights: list[str], price: float | None, rooms: int | None) -> None:
    """Set the price and/or free rooms of a room type for each of the given nights (YYYY-MM-DD)."""
    db = get_db()
    with db:
        if price is not None:
            db.executemany(
                "INSERT INTO room_rates (room_type_id, stay_date, price) VALUES (?, ?, ?)"
                " ON CONFLICT (room_type_id, stay_date) DO UPDATE SET price = excluded.price",
                [(room_type_id, night, price) for night in nights],
            )
        if rooms is not None:
            db.executemany(
                "INSERT INTO room_availability (room_type_id, stay_date, available_rooms) VALUES (?, ?, ?)"
                " ON CONFLICT (room_type_id, stay_date) DO UPDATE SET available_rooms = excluded.available_rooms",
                [(room_type_id, night, rooms) for night in nights],
            )


def clear_date_overrides(room_type_id: int, first_night: str, last_night: str) -> None:
    """Back to the room type's default price and rooms for these nights."""
    db = get_db()
    with db:
        for table in ("room_rates", "room_availability"):
            db.execute(
                f"DELETE FROM {table} WHERE room_type_id = ? AND stay_date BETWEEN ? AND ?",
                (room_type_id, first_night, last_night),
            )

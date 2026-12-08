"""Load chat agents (and their hotel knowledge base) from a JSON file into the database.

File format (database/seed_agents.json):
    [
      {
        "name": "Aria",
        "hotel_name": "The Grand Horizon Hotel",
        "is_active": true,
        "knowledge_base": { ...any JSON... }   or   "plain text"
      }
    ]
An agent is identified by (name, hotel_name).
"""

import json
import sqlite3
from pathlib import Path

INSERT_AGENT = """
    INSERT INTO chat_agents (name, hotel_name, knowledge_base, is_active)
    VALUES (?, ?, ?, ?)
    ON CONFLICT (name, hotel_name) DO {on_conflict}
"""
UPDATE_EXISTING = """UPDATE SET knowledge_base = excluded.knowledge_base,
                                is_active      = excluded.is_active,
                                updated_at     = CURRENT_TIMESTAMP"""


def seed_agents(conn: sqlite3.Connection, path: Path, update_existing: bool) -> int:
    """Insert the agents from `path`. Existing agents are updated only if `update_existing`."""
    agents = json.loads(Path(path).read_text(encoding="utf-8"))
    rows = [
        (
            agent["name"].strip(),
            agent["hotel_name"].strip(),
            _to_text(agent["knowledge_base"]),
            int(agent.get("is_active", True)),
        )
        for agent in agents
    ]
    sql = INSERT_AGENT.format(on_conflict=UPDATE_EXISTING if update_existing else "NOTHING")
    with conn:  # one transaction: all agents are saved, or none
        conn.executemany(sql, rows)
    return len(rows)


def _to_text(knowledge_base: dict | list | str) -> str:
    """The knowledge base is stored as text: JSON is pretty-printed so the model reads it easily."""
    if isinstance(knowledge_base, str):
        return knowledge_base.strip()
    return json.dumps(knowledge_base, indent=2, ensure_ascii=False)

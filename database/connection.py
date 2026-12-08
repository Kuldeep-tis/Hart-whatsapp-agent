"""SQLite connection handling.

- One connection per request (kept on flask.g), closed when the request ends.
- The database file and tables are created on startup if they don't exist yet.
"""

import sqlite3
from contextlib import closing
from pathlib import Path

from flask import Flask, current_app, g

SCHEMA_FILE = Path(__file__).with_name("schema.sql")


def connect(path: str) -> sqlite3.Connection:
    conn = sqlite3.connect(path, timeout=5)   # wait up to 5 s if another request is writing
    conn.row_factory = sqlite3.Row            # rows work like dicts: row["name"]
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def get_db() -> sqlite3.Connection:
    """The current request's connection, opened on first use."""
    if "db" not in g:
        g.db = connect(current_app.config["DATABASE_PATH"])
    return g.db


def close_db(_error: BaseException | None = None) -> None:
    conn = g.pop("db", None)
    if conn is not None:
        conn.close()


def init_app(app: Flask) -> None:
    db_path = Path(app.config["DATABASE_PATH"])
    db_path.parent.mkdir(parents=True, exist_ok=True)
    with closing(connect(str(db_path))) as conn:
        _enable_wal(conn)
        conn.executescript(SCHEMA_FILE.read_text(encoding="utf-8"))
    app.teardown_appcontext(close_db)


def _enable_wal(conn: sqlite3.Connection) -> None:
    """WAL mode: reads never wait for writes. The setting is saved in the database file.

    With several Gunicorn workers starting at once, another worker may be switching it on
    at the same moment ("database is locked"). That worker's switch is enough, so carry on.
    """
    try:
        conn.execute("PRAGMA journal_mode = WAL")
    except sqlite3.OperationalError as exc:
        if "locked" not in str(exc):
            raise

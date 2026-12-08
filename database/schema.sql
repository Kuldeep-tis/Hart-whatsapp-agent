-- HART WhatsApp Agent: database schema (SQLite).
-- Safe to run many times: every statement uses IF NOT EXISTS.

-- Stage 1: one row per hotel and its chat agent (added in the admin panel).
-- The agent answers ONLY from its own knowledge_base (hotel details, rooms, rules, FAQs).
CREATE TABLE IF NOT EXISTS chat_agents (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    name           TEXT    NOT NULL,                 -- e.g. "Aria"
    hotel_name     TEXT    NOT NULL,                 -- e.g. "The Grand Horizon Hotel"
    knowledge_base TEXT    NOT NULL,                 -- plain text or JSON, sent to the model as-is
    is_active      INTEGER NOT NULL DEFAULT 1,       -- 0 = hidden and cannot chat
    created_at     TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at     TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (name, hotel_name)
);

-- Stage 2: one row per conversation. guest_id ties sessions to a guest
-- (a browser id today, a WhatsApp phone number later).
CREATE TABLE IF NOT EXISTS chat_sessions (
    id         TEXT    PRIMARY KEY,                  -- random UUID
    agent_id   INTEGER NOT NULL REFERENCES chat_agents (id),
    guest_id   TEXT,
    created_at TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_chat_sessions_agent ON chat_sessions (agent_id);
CREATE INDEX IF NOT EXISTS idx_chat_sessions_guest ON chat_sessions (guest_id, updated_at);

-- Stage 2: every message of every conversation, in order.
CREATE TABLE IF NOT EXISTS chat_messages (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT    NOT NULL REFERENCES chat_sessions (id) ON DELETE CASCADE,
    role       TEXT    NOT NULL CHECK (role IN ('user', 'assistant')),
    content    TEXT    NOT NULL,
    model      TEXT,                                 -- which Gemini model wrote it (assistant only)
    created_at TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_chat_messages_session ON chat_messages (session_id, id);

-- Phase 2: rooms, managed in the admin panel (Hotels -> Rooms).
-- Each room type has a default price per night and a number of rooms. room_rates and
-- room_availability override them for specific nights (weekends, festivals, busy dates).
CREATE TABLE IF NOT EXISTS room_types (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    agent_id     INTEGER NOT NULL REFERENCES chat_agents (id) ON DELETE CASCADE,  -- the hotel
    name         TEXT    NOT NULL,                  -- e.g. "Deluxe Room"
    description  TEXT    NOT NULL DEFAULT '',       -- view, size, highlights
    bed_type     TEXT    NOT NULL DEFAULT '',       -- e.g. "1 king bed"
    max_adults   INTEGER NOT NULL DEFAULT 2,
    max_children INTEGER NOT NULL DEFAULT 0,
    total_rooms  INTEGER NOT NULL,                  -- rooms free on a night without an override
    base_price   REAL    NOT NULL,                  -- price per night (INR) without an override
    created_at   TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at   TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (agent_id, name)
);

-- Price for one night of one room type (replaces base_price for that night).
CREATE TABLE IF NOT EXISTS room_rates (
    room_type_id INTEGER NOT NULL REFERENCES room_types (id) ON DELETE CASCADE,
    stay_date    TEXT    NOT NULL,                  -- YYYY-MM-DD, the night of
    price        REAL    NOT NULL CHECK (price >= 0),
    PRIMARY KEY (room_type_id, stay_date)
);

-- Rooms still free for one night of one room type (replaces total_rooms for that night).
CREATE TABLE IF NOT EXISTS room_availability (
    room_type_id    INTEGER NOT NULL REFERENCES room_types (id) ON DELETE CASCADE,
    stay_date       TEXT    NOT NULL,
    available_rooms INTEGER NOT NULL CHECK (available_rooms >= 0),
    PRIMARY KEY (room_type_id, stay_date)
);

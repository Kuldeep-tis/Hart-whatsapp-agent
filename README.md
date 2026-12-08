# HART WhatsApp Agent

A customer-support chat agent for hotels, powered by Google Gemini.
Each chat agent belongs to one hotel and answers guests **only** from that hotel's
knowledge base, which is stored in the database.

Phase 1 is a web chat widget. The same chat logic will serve WhatsApp later.

## Folder structure

```
HART-whatsapp-Agent/
├── app.py                  # Flask app factory: wires everything together
├── config.py               # all settings, read from .env
├── gunicorn.conf.py        # production server settings
├── core/                   # business logic (no HTTP here)
│   ├── prompts.py          # common system instruction, shared by every agent
│   ├── gemini_client.py    # Gemini calls with automatic model fallback
│   ├── chat_service.py     # one chat turn: agent → history → Gemini → save
│   └── rate_limiter.py     # messages per minute per IP
├── database/
│   ├── schema.sql          # tables: chat_agents, chat_sessions, chat_messages
│   ├── connection.py       # SQLite connection per request, startup setup, CLI
│   ├── repository.py       # every SQL query, in one place
│   ├── seed.py             # loads agents from seed_agents.json
│   └── seed_agents.json    # sample hotels and their knowledge bases
├── routes/
│   ├── pages.py            # GET /  (hotel page)
│   └── api.py              # /api/chat, /api/sessions/..., /api/health
├── templates/
│   ├── index.html          # hotel page, includes chatbot.html
│   ├── chatbot.html        # chat widget markup
│   └── error.html
├── static/
│   ├── css/main.css        # page styles
│   ├── css/chatbot.css     # widget styles
│   └── js/chatbot.js       # widget behavior
├── tests/                  # pytest, no network needed
└── instance/               # created at runtime: the SQLite database (git-ignored)
```

## Setup

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt

cp .env.example .env        # then set GEMINI_API_KEY
```

## Run

```bash
# Development (auto-reload): http://127.0.0.1:5000
flask --app app run --debug

# Production: http://0.0.0.0:8000
APP_ENV=production gunicorn -c gunicorn.conf.py

# Tests
pytest
```

On first start, the database is created in `instance/` with two sample hotels.
Open `/?agent=2` to chat with the second hotel.

## How a message flows

```
chatbot.js ──POST /api/chat──▶ routes/api.py      validate input, rate limit
                                    │
                                    ▼
                             core/chat_service.py
                               1. load agent + knowledge base      (database/repository.py)
                               2. continue or start the session    (chat_sessions)
                               3. last N messages as history       (chat_messages)
                               4. system instruction =
                                    common rules (core/prompts.py) + agent name + knowledge base
                               5. ask Gemini                        (core/gemini_client.py)
                               6. save message + reply together
                                    │
chatbot.js ◀── {session_id, reply} ─┘
```

**Model fallback:** `GEMINI_MODEL` is tried first, then each model in `GEMINI_FALLBACK_MODELS`,
in order. Any error moves on to the next model: busy, out of quota, retired model, timeout,
network, or an empty reply. A wrong API key stops at once, because every model would fail.

## Database

| Table           | One row per                   | Key columns                                               |
|-----------------|-------------------------------|-----------------------------------------------------------|
| `chat_agents`   | chat agent (one hotel each)   | `name`, `hotel_name`, `knowledge_base`, `is_active`       |
| `chat_sessions` | conversation                  | `id` (UUID), `agent_id`, `guest_id`, `updated_at`         |
| `chat_messages` | message                       | `session_id`, `role` (user/assistant), `content`, `model` |

`guest_id` links a guest's conversations: a browser id now (`web-…`), a WhatsApp number later.

### Add or change a hotel

Edit `database/seed_agents.json`, then run:

```bash
flask --app app seed-agents
```

Agents are matched by `name` + `hotel_name`. An existing agent gets its knowledge base updated.
`knowledge_base` can be JSON or plain text. It is sent to the model as it is.

## API

| Method | Path                                   | Body / response                                                     |
|--------|----------------------------------------|---------------------------------------------------------------------|
| POST   | `/api/chat`                            | `{agent_id, message, session_id?, guest_id?}` → `{session_id, reply}` |
| GET    | `/api/sessions/<session_id>/messages`  | → `{session_id, messages: [{role, content, created_at}]}`           |
| GET    | `/api/health`                          | → `{status: "ok"}`                                                  |

Errors are always `{"error": "message for the guest"}`, with status 400, 404, 429 or 503.

## Production notes

- Set `APP_ENV=production`. The app then refuses to start without `GEMINI_API_KEY`.
- Behind nginx or a load balancer, set `TRUST_PROXY=1` so rate limits use the real client IP.
- The rate limit is counted in memory, per worker. For several servers, use a shared store such as Redis.
- SQLite runs in WAL mode, which suits one server well. For several servers, move to Postgres. Only `database/` would change.

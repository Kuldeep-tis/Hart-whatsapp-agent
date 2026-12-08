# HART WhatsApp Agent

A customer-support chat agent for hotels, powered by Google Gemini.
An admin adds each hotel with its knowledge base in the admin panel. The hotel's chat agent
answers guests **only** from that knowledge base.

## Run

```bash
source .venv/bin/activate
flask run --debug
```

1. Open **http://127.0.0.1:5010/admin/** and log in with `ADMIN_ID` / `ADMIN_PASSWORD` from `.env`.
2. Click **Add hotel**. Fill in the hotel name, the agent name and the knowledge base
   (contacts, check-in/out, rooms and prices, amenities, policies, FAQs).
3. Click **Open chat** next to the hotel, and chat with its agent.

### First-time setup

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env      # then fill in GEMINI_API_KEY, ADMIN_ID, ADMIN_PASSWORD, SECRET_KEY
```

The database (`instance/hart_whatsapp.db`) is created on first start.

## Folder structure

```
├── app.py               # creates the Flask app and connects all the parts
├── config.py            # settings from .env
├── .flaskenv            # `flask run` uses app.py on port 5010
├── admin/               # admin panel: everything admin is here
│   ├── auth.py          #   login (ADMIN_ID / ADMIN_PASSWORD) + form protection
│   ├── forms.py         #   hotel form checks + knowledge base template
│   ├── routes.py        #   /admin/ pages
│   ├── templates/admin/ #   login, hotel list, hotel form
│   └── static/          #   admin CSS
├── core/                # chat logic
│   ├── prompts.py       #   common system instruction, shared by every agent
│   ├── gemini_client.py #   Gemini calls with model fallback
│   ├── chat_service.py  #   one chat turn: agent → history → Gemini → save
│   └── rate_limiter.py  #   messages / login attempts per IP
├── database/
│   ├── schema.sql       #   tables: chat_agents, chat_sessions, chat_messages
│   ├── connection.py    #   SQLite connection
│   └── repository.py    #   every SQL query
├── routes/
│   ├── pages.py         #   /  hotel page with the chat widget (?agent=<id>)
│   └── api.py           #   /api/chat, /api/sessions/<id>/messages
├── templates/           # index.html (includes chatbot.html), error.html
├── static/              # chat widget CSS + JS
└── tests/               # pytest
```

## How a chat message flows

1. `static/js/chatbot.js` sends `POST /api/chat`.
2. `routes/api.py` checks the input and the rate limit.
3. `core/chat_service.py`:
   - loads the hotel's agent and knowledge base
   - continues or starts the chat session
   - loads the last 20 messages
   - asks Gemini, with the common rules + agent name + knowledge base as the system instruction
   - saves the guest's message and the reply

**Model fallback:** `GEMINI_MODEL` is tried first, then each model in `GEMINI_FALLBACK_MODELS`,
in order. Any error moves on to the next model. A wrong API key stops at once.

## Database

| Table           | One row per            | Main columns                                              |
|-----------------|------------------------|-----------------------------------------------------------|
| `chat_agents`   | hotel + its chat agent | `name`, `hotel_name`, `knowledge_base`, `is_active`       |
| `chat_sessions` | conversation           | `id` (UUID), `agent_id`, `guest_id`                       |
| `chat_messages` | message                | `session_id`, `role` (user/assistant), `content`, `model` |

`guest_id` is a browser id today. It will be the guest's WhatsApp number later.

## Tests

```bash
pip install pytest
pytest
```

## Production

```bash
APP_ENV=production gunicorn -w 2 --threads 8 --timeout 120 -b 0.0.0.0:8000 "app:create_app()"
```

- With `APP_ENV=production`, the app refuses to start unless `GEMINI_API_KEY`, `ADMIN_ID`,
  `ADMIN_PASSWORD` and `SECRET_KEY` are set. The admin login cookie then works only over https.
- Behind nginx, set `TRUST_PROXY=1` so limits use the real client IP.

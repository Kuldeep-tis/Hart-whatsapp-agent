# HART WhatsApp Agent

A customer-support chat agent for hotels, powered by Google Gemini.
An admin adds each hotel in the admin panel: its knowledge base, room types, prices and
availability. The hotel's chat agent answers guests from that data only.

## Run

```bash
source .venv/bin/activate
flask run --debug
```

1. Open **http://127.0.0.1:5010/admin/** and log in with `ADMIN_ID` / `ADMIN_PASSWORD` from `.env`.
2. Click **Add hotel**. Fill in the hotel name, the agent name and the knowledge base
   (contacts, check-in/out, amenities, policies, FAQs).
3. On the hotel's **Rooms** page:
   1. Add its room types, each with a default price per night and number of rooms.
   2. Set prices and rooms free for specific dates (weekends, festivals, busy nights).
   3. Check the calendar: it shows what the agent will tell guests.
4. Click **Open chat** next to the hotel, and chat with its agent.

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
│   ├── forms.py         #   form checks + knowledge base template
│   ├── routes.py        #   /admin/ login and hotel pages
│   ├── room_routes.py   #   /admin/hotels/<id>/rooms/ room types, prices, availability
│   ├── templates/admin/ #   login, hotel list, hotel form
│   └── static/          #   admin CSS + JS
├── core/                # chat logic
│   ├── prompts.py       #   common system instruction, shared by every agent
│   ├── gemini_client.py #   Gemini calls with model fallback
│   ├── chat_service.py  #   one chat turn: agent → history → Gemini (+ tools) → save
│   ├── privacy.py       #   hides card numbers, CVVs and OTPs before saving / sending
│   ├── tools.py         #   the agent's tools: room types, availability, prices
│   ├── room_service.py  #   room logic shared by the tools and the admin calendar
│   └── rate_limiter.py  #   messages / login attempts per IP
├── database/
│   ├── schema.sql       #   all tables (chats + rooms)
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
   - hides card numbers, CVVs and OTPs in the message (`core/privacy.py`)
   - loads the hotel's agent and knowledge base
   - continues or starts the chat session
   - loads the last 40 messages
   - asks Gemini, with the common rules + agent name + knowledge base as the system instruction
   - saves the guest's message and the reply

**Tools (Gemini function calling):** the agent gets three tools for its own hotel.
Gemini reads the guest's message and decides whether a tool is needed. The Gemini SDK then
runs the tool and gives the result back to the model by itself:

| Guest asks                              | Tool                 | Data                                         |
|-----------------------------------------|----------------------|----------------------------------------------|
| "What rooms do you have?"               | `get_room_types`     | name, description, beds, max guests, price   |
| "Any room free from 20 to 22 Dec?"      | `check_availability` | rooms free for every night of the stay       |
| "How much for 2 adults that weekend?"   | `get_room_prices`    | price per night + total, guests fit or not   |
| "Do you have a pool?"                   | no tool              | the knowledge base                           |

The hotel is fixed by our code (`build_tools(agent_id)`), never chosen by the model, so a
guest can only see their own hotel's rooms. Today's date is in the system instruction, so
"this weekend" becomes real dates.

**Model fallback:** `GEMINI_MODEL` is tried first, then each model in `GEMINI_FALLBACK_MODELS`,
in order. Any error moves on to the next model. A wrong API key stops at once.

## Database

| Table           | One row per            | Main columns                                              |
|-----------------|------------------------|-----------------------------------------------------------|
| `chat_agents`   | hotel + its chat agent | `name`, `hotel_name`, `knowledge_base`, `is_active`       |
| `chat_sessions` | conversation           | `id` (UUID), `agent_id`, `guest_id`                       |
| `chat_messages` | message                | `session_id`, `role` (user/assistant), `content`, `model` |
| `room_types`    | room type of a hotel   | `name`, `bed_type`, `max_adults`, `max_children`, `total_rooms`, `base_price` |
| `room_rates`    | price for one night    | `room_type_id`, `stay_date`, `price`                      |
| `room_availability` | rooms free for one night | `room_type_id`, `stay_date`, `available_rooms`      |

For any night: the price is the `room_rates` price if one is set, otherwise `base_price`.
The rooms free are `room_availability` if set, otherwise `total_rooms`.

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
- Behind nginx, set `TRUST_PROXY=1` so limits use the real client IP. Let nginx add HSTS
  (`Strict-Transport-Security`); the app sends the other security headers, including a
  Content-Security-Policy that allows only the app's own script files.
- Rate limits are counted in each gunicorn worker, so with `-w 2` the real limit is twice the setting.
- Use a paid Gemini API key. The free tier allows about 15 requests a minute per model, and
  one guest message can take 2–3 requests when tools are used.

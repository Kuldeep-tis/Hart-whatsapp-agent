from core.rate_limiter import RateLimiter
from database.connection import get_db

GRAND_HORIZON = 1   # first agent in database/seed_agents.json


def send(client, message, **extra):
    return client.post("/api/chat", json={"agent_id": GRAND_HORIZON, "message": message, **extra})


def test_index_page_shows_hotel_and_chat_widget(client):
    response = client.get("/")
    assert response.status_code == 200
    assert b"The Grand Horizon Hotel" in response.data
    assert b'id="chatbot"' in response.data


def test_index_page_can_switch_hotel(client):
    response = client.get("/?agent=2")
    assert b"Welcome to Maple Leaf Residency" in response.data


def test_health(client):
    assert client.get("/api/health").get_json() == {"status": "ok"}


def test_first_message_starts_session_and_saves_both_messages(client):
    response = send(client, "What time is check-in?", guest_id="web-abc123")
    assert response.status_code == 200
    data = response.get_json()
    assert data["reply"] == "Reply to: What time is check-in?"

    history = client.get(f"/api/sessions/{data['session_id']}/messages").get_json()["messages"]
    assert [(m["role"], m["content"]) for m in history] == [
        ("user", "What time is check-in?"),
        ("assistant", "Reply to: What time is check-in?"),
    ]


def test_next_message_sends_history_to_model(client, gemini):
    session_id = send(client, "Hi").get_json()["session_id"]
    response = send(client, "Do you allow pets?", session_id=session_id)

    assert response.get_json()["session_id"] == session_id
    assert [m["role"] for m in gemini.calls[-1]["history"]] == ["user", "assistant"]


def test_system_instruction_has_common_rules_and_hotel_knowledge(client, gemini):
    send(client, "Hi")
    instruction = gemini.calls[0]["system_instruction"]
    assert "Always be polite" in instruction                    # common rules
    assert "Your name is Aria" in instruction                   # agent
    assert "Candolim Beach" in instruction                      # knowledge base


def test_unknown_session_starts_a_new_one(client):
    unknown = "00000000-0000-4000-8000-000000000000"
    data = send(client, "Hi", session_id=unknown).get_json()
    assert data["session_id"] != unknown


def test_model_failure_returns_503_and_saves_no_messages(app, client, gemini):
    gemini.fail = True
    response = send(client, "Hi")
    assert response.status_code == 503
    assert "try again" in response.get_json()["error"]

    with app.app_context():
        assert get_db().execute("SELECT COUNT(*) FROM chat_messages").fetchone()[0] == 0


def test_validation_errors(client):
    assert send(client, "   ").status_code == 400
    assert send(client, "x" * 2001).status_code == 400
    assert send(client, "Hi", session_id="not-a-uuid").status_code == 400
    assert send(client, "Hi", guest_id="<script>").status_code == 400
    assert client.post("/api/chat", json={"agent_id": "1", "message": "Hi"}).status_code == 400
    assert client.post("/api/chat", data="not json").status_code == 400
    assert client.post("/api/chat", json={"agent_id": 999, "message": "Hi"}).status_code == 404


def test_unknown_session_history_is_404(client):
    assert client.get("/api/sessions/00000000-0000-4000-8000-000000000000/messages").status_code == 404
    assert client.get("/api/sessions/bad-id/messages").status_code == 404


def test_rate_limit(app, client):
    app.extensions["rate_limiter"] = RateLimiter(max_requests=2)
    assert send(client, "1").status_code == 200
    assert send(client, "2").status_code == 200
    assert send(client, "3").status_code == 429


def test_missing_api_key_returns_503(app, client):
    app.extensions["gemini"] = None
    assert send(client, "Hi").status_code == 503


def test_unknown_page_is_friendly_html(client):
    response = client.get("/does-not-exist")
    assert response.status_code == 404
    assert b"Back to home" in response.data

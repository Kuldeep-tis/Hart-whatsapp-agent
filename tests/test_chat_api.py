import pytest

from core.rate_limiter import RateLimiter
from database.connection import get_db


@pytest.fixture
def send(client, hotel_id):
    def send(message, **extra):
        return client.post("/api/chat", json={"agent_id": hotel_id, "message": message, **extra})
    return send


def test_home_page_without_hotels_explains_what_to_do(client):
    response = client.get("/")
    assert response.status_code == 404
    assert b"/admin/" in response.data


def test_home_page_shows_hotel_and_chat_widget(client, hotel_id):
    response = client.get("/")
    assert response.status_code == 200
    assert b"The Grand Horizon Hotel" in response.data
    assert b'id="chatbot"' in response.data


def test_every_page_has_the_favicon(client, hotel_id):
    pages = [client.get("/"), client.get("/admin/login"), client.get("/no-such-page")]
    for page in pages:
        assert b'rel="icon"' in page.data and b"favicon.svg" in page.data
    assert client.get("/favicon.ico").status_code == 200
    assert client.get("/static/favicon.svg").status_code == 200


def test_first_message_starts_session_and_saves_both_messages(client, send):
    response = send("What time is check-in?", guest_id="web-abc123")
    assert response.status_code == 200
    data = response.get_json()
    assert data["reply"] == "Reply to: What time is check-in?"

    history = client.get(f"/api/sessions/{data['session_id']}/messages").get_json()["messages"]
    assert [(m["role"], m["content"]) for m in history] == [
        ("user", "What time is check-in?"),
        ("assistant", "Reply to: What time is check-in?"),
    ]


def test_next_message_sends_history_to_model(send, gemini):
    session_id = send("Hi").get_json()["session_id"]
    response = send("Do you allow pets?", session_id=session_id)

    assert response.get_json()["session_id"] == session_id
    assert [m["role"] for m in gemini.calls[-1]["history"]] == ["user", "assistant"]


def test_system_instruction_has_common_rules_and_hotel_knowledge(send, gemini):
    send("Hi")
    instruction = gemini.calls[0]["system_instruction"]
    assert "Always be polite" in instruction        # common rules (core/prompts.py)
    assert "Your name is Aria" in instruction       # agent
    assert "Candolim Beach" in instruction          # knowledge base from the database


def test_unknown_session_starts_a_new_one(send):
    unknown = "00000000-0000-4000-8000-000000000000"
    assert send("Hi", session_id=unknown).get_json()["session_id"] != unknown


def test_model_failure_returns_503_and_saves_nothing(app, send, gemini):
    gemini.fail = True
    response = send("Hi")
    assert response.status_code == 503
    assert "try again" in response.get_json()["error"]
    with app.app_context():
        assert get_db().execute("SELECT COUNT(*) FROM chat_messages").fetchone()[0] == 0
        assert get_db().execute("SELECT COUNT(*) FROM chat_sessions").fetchone()[0] == 0


def test_validation_errors(client, send):
    assert send("   ").status_code == 400
    assert send("x" * 2001).status_code == 400
    assert send("Hi", session_id="not-a-uuid").status_code == 400
    assert send("Hi", guest_id="<script>").status_code == 400
    assert client.post("/api/chat", json={"agent_id": "1", "message": "Hi"}).status_code == 400
    assert client.post("/api/chat", data="not json").status_code == 400
    assert client.post("/api/chat", json={"agent_id": 999, "message": "Hi"}).status_code == 404
    # Too big for SQLite: 400, not a crash.
    assert client.post("/api/chat", json={"agent_id": 2**63, "message": "Hi"}).status_code == 400


def test_message_with_broken_characters_is_400_before_calling_the_model(send, gemini):
    response = send("hi \ud800")   # a lone surrogate: valid JSON, but not valid text
    assert response.status_code == 400
    assert gemini.calls == []


def test_card_number_cvv_and_otp_are_hidden_before_saving_and_sending(client, send, gemini):
    data = send("Charge my card 4111 1111 1111 1111, CVV 123, OTP 482913").get_json()
    masked = "Charge my card [card number removed], CVV [removed], OTP [removed]"
    assert gemini.calls[0]["message"] == masked
    history = client.get(f"/api/sessions/{data['session_id']}/messages").get_json()["messages"]
    assert history[0]["content"] == masked


def test_unknown_session_history_is_404(client):
    assert client.get("/api/sessions/00000000-0000-4000-8000-000000000000/messages").status_code == 404
    assert client.get("/api/sessions/bad-id/messages").status_code == 404


def test_rate_limit(app, send):
    app.extensions["rate_limiter"] = RateLimiter(max_requests=2)
    assert send("1").status_code == 200
    assert send("2").status_code == 200
    response = send("3")
    assert response.status_code == 429
    assert response.headers["Retry-After"] == "60"


def test_missing_api_key_returns_503(app, send):
    app.extensions["gemini"] = None
    assert send("Hi").status_code == 503


def test_unknown_page_is_friendly_html(client):
    response = client.get("/does-not-exist")
    assert response.status_code == 404
    assert b"Back to home" in response.data


def test_api_errors_are_json_even_without_trailing_slash(client):
    response = client.get("/api")
    assert response.status_code == 404
    assert response.is_json


def test_security_headers(client):
    headers = client.get("/does-not-exist").headers
    assert headers["X-Content-Type-Options"] == "nosniff"
    assert headers["X-Frame-Options"] == "SAMEORIGIN"
    assert "script-src 'self'" in headers["Content-Security-Policy"]

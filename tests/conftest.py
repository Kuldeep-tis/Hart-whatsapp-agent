import pytest

from app import create_app
from core.gemini_client import LLMError, LLMReply
from database import repository

ADMIN_ID = "admin"
ADMIN_PASSWORD = "test-password"
CSRF = "test-csrf-token"


class FakeGemini:
    """Stands in for GeminiClient: no network, records what it was asked."""

    def __init__(self):
        self.calls = []
        self.fail = False

    def generate(self, system_instruction, history, message, tools=None):
        self.calls.append({"system_instruction": system_instruction, "history": history,
                           "message": message, "tools": tools or []})
        if self.fail:
            raise LLMError("All Gemini models failed")
        return LLMReply(text=f"Reply to: {message}", model="fake-model")


@pytest.fixture
def app(tmp_path):
    app = create_app({
        "DATABASE_PATH": str(tmp_path / "test.db"),
        "IS_PRODUCTION": False,
        "SECRET_KEY": "test-secret",
        "SESSION_COOKIE_SECURE": False,
        "ADMIN_ID": ADMIN_ID,
        "ADMIN_PASSWORD": ADMIN_PASSWORD,
    })
    app.extensions["gemini"] = FakeGemini()
    return app


@pytest.fixture
def client(app):
    return app.test_client()


@pytest.fixture
def gemini(app):
    return app.extensions["gemini"]


@pytest.fixture
def hotel_id(app):
    """One active hotel, as if an admin had added it."""
    with app.app_context():
        return repository.create_agent(
            name="Aria",
            hotel_name="The Grand Horizon Hotel",
            knowledge_base="Check-in: 2 PM. Check-out: 11 AM. Nearest beach: Candolim Beach.",
            is_active=True,
        )


def admin_post(client, url, data=None):
    """POST an admin form with a valid CSRF token."""
    with client.session_transaction() as session:
        session["csrf_token"] = CSRF
    return client.post(url, data={"csrf_token": CSRF, **(data or {})})


@pytest.fixture
def admin_client(client):
    """A test client that is logged in as the admin."""
    response = admin_post(client, "/admin/login", {"admin_id": ADMIN_ID, "password": ADMIN_PASSWORD})
    assert response.status_code == 302
    return client

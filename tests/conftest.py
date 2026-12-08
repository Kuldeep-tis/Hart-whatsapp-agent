import pytest

from app import create_app
from core.gemini_client import LLMError, LLMReply


class FakeGemini:
    """Stands in for GeminiClient: no network, records what it was asked."""

    def __init__(self):
        self.calls = []
        self.fail = False

    def generate(self, system_instruction, history, message):
        self.calls.append({"system_instruction": system_instruction, "history": history, "message": message})
        if self.fail:
            raise LLMError("All Gemini models failed")
        return LLMReply(text=f"Reply to: {message}", model="fake-model")


@pytest.fixture
def app(tmp_path):
    app = create_app({
        "DATABASE_PATH": str(tmp_path / "test.db"),
        "GEMINI_API_KEY": "",
        "IS_PRODUCTION": False,
    })
    app.extensions["gemini"] = FakeGemini()
    return app


@pytest.fixture
def client(app):
    return app.test_client()


@pytest.fixture
def gemini(app):
    return app.extensions["gemini"]

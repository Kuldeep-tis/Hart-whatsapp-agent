import pytest
from google.genai import errors

from core.gemini_client import GeminiClient, LLMError, to_contents


class FakeResponse:
    def __init__(self, text):
        self.text = text


def make_client(monkeypatch, outcomes):
    """A GeminiClient whose API call returns/raises `outcomes[model]`, recording the models tried."""
    client = GeminiClient(api_key="test-key", models=["main", "backup-1", "backup-2"])
    tried = []

    def generate_content(model, contents, config):
        tried.append(model)
        outcome = outcomes[model]
        if isinstance(outcome, Exception):
            raise outcome
        return FakeResponse(outcome)

    monkeypatch.setattr(client._client.models, "generate_content", generate_content)
    return client, tried


def api_error(code, message="test"):
    return errors.APIError(code, {"error": {"code": code, "message": message, "status": "TEST"}})


def test_main_model_answers(monkeypatch):
    client, tried = make_client(monkeypatch, {"main": "Hello!"})
    reply = client.generate("system", [], "Hi")
    assert (reply.text, reply.model, tried) == ("Hello!", "main", ["main"])


def test_falls_back_to_next_model_on_any_error(monkeypatch):
    client, tried = make_client(monkeypatch, {
        "main": api_error(503),            # overloaded
        "backup-1": TimeoutError("slow"),  # network / timeout
        "backup-2": "Hello from backup",
    })
    reply = client.generate("system", [], "Hi")
    assert reply.model == "backup-2"
    assert tried == ["main", "backup-1", "backup-2"]


def test_empty_reply_moves_to_next_model(monkeypatch):
    client, _ = make_client(monkeypatch, {"main": "", "backup-1": "Hello"})
    assert client.generate("system", [], "Hi").model == "backup-1"


def test_all_models_fail(monkeypatch):
    client, _ = make_client(monkeypatch, {m: api_error(429) for m in ["main", "backup-1", "backup-2"]})
    with pytest.raises(LLMError):
        client.generate("system", [], "Hi")


@pytest.mark.parametrize("error", [api_error(400, "API key not valid. Please pass a valid API key."), api_error(403)])
def test_bad_api_key_stops_at_once(monkeypatch, error):
    client, tried = make_client(monkeypatch, {"main": error})
    with pytest.raises(LLMError, match="API key"):
        client.generate("system", [], "Hi")
    assert tried == ["main"]


def test_duplicate_models_are_tried_once():
    assert GeminiClient(api_key="k", models=["a", "b", "a"]).models == ["a", "b"]


def test_to_contents_maps_roles_and_skips_leading_assistant():
    history = [
        {"role": "assistant", "content": "Welcome!"},
        {"role": "user", "content": "Hi"},
        {"role": "assistant", "content": "Hello"},
    ]
    contents = to_contents(history, "Pets?")
    assert [(c.role, c.parts[0].text) for c in contents] == [("user", "Hi"), ("model", "Hello"), ("user", "Pets?")]

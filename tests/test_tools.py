from datetime import date, timedelta

from google import genai
from google.genai import types

from core import room_service
from core.gemini_client import MAX_TOOL_CALLS, GeminiClient
from core.tools import build_tools
from database import repository

TOOL_NAMES = ["get_room_types", "check_availability", "get_room_prices"]


def declaration(tool) -> types.FunctionDeclaration:
    """What Gemini sees: built from the function's name, parameters and docstring."""
    return types.FunctionDeclaration.from_callable(client=genai.Client(api_key="x")._api_client, callable=tool)


def add_deluxe_room(agent_id):
    return repository.create_room_type(
        agent_id, name="Deluxe Room", description="", bed_type="", max_adults=2,
        max_children=0, total_rooms=3, base_price=6000,
    )


# ---------- What Gemini reads ----------

def test_build_tools_gives_three_tools():
    assert [tool.__name__ for tool in build_tools(1)] == TOOL_NAMES


def test_gemini_reads_names_parameters_and_docstrings():
    room_types, availability, prices = (declaration(tool) for tool in build_tools(1))

    assert [room_types.name, availability.name, prices.name] == TOOL_NAMES
    assert not (room_types.parameters and room_types.parameters.properties)
    assert availability.parameters.required == ["check_in", "check_out"]
    assert set(availability.parameters.properties) == {"check_in", "check_out", "rooms", "room_type"}
    assert prices.parameters.required == ["check_in", "check_out", "adults"]   # never assume the guest count
    assert set(prices.parameters.properties) == {"check_in", "check_out", "adults", "children", "room_type"}
    # The docstring survives functools.wraps: it's how Gemini knows when to use the tool.
    assert "available for certain dates" in availability.description
    assert "how much a room or a stay costs" in prices.description


# ---------- Errors ----------

def test_bad_input_comes_back_as_an_error_the_model_can_explain():
    _, check_availability, _ = build_tools(1)
    assert check_availability("tomorrow", "next week") == {"error": "Dates must be in YYYY-MM-DD format."}


def test_unexpected_failure_is_logged_and_hidden(monkeypatch, caplog):
    def broken(agent_id):
        raise RuntimeError("database exploded")

    monkeypatch.setattr(room_service, "room_types", broken)
    get_room_types = build_tools(1)[0]

    result = get_room_types()
    assert result == {"error": "This information is not available right now. Suggest contacting the front desk."}
    assert "Tool get_room_types failed for agent 1" in caplog.text
    assert "database exploded" in caplog.text   # full details in the log, not for the model


# ---------- Each hotel's tools see only that hotel ----------

def test_tools_are_bound_to_their_hotel(app):
    with app.app_context():
        mine = repository.create_agent(name="Aria", hotel_name="Mine", knowledge_base="kb", is_active=True)
        other = repository.create_agent(name="Kabir", hotel_name="Other", knowledge_base="kb", is_active=True)
        add_deluxe_room(other)

        get_room_types = build_tools(mine)[0]
        assert "error" in get_room_types()   # "Mine" has no rooms; "Other"'s room is never shown


# ---------- Chat API -> model ----------

def test_chat_gives_the_model_the_hotels_tools_and_todays_date(app, client, hotel_id, gemini):
    client.post("/api/chat", json={"agent_id": hotel_id, "message": "Which rooms do you have?"})

    call = gemini.calls[0]
    assert [tool.__name__ for tool in call["tools"]] == TOOL_NAMES
    assert date.today().isoformat() in call["system_instruction"]

    with app.app_context():
        add_deluxe_room(hotel_id)
        get_room_types, check_availability, _ = call["tools"]
        assert get_room_types()["room_types"][0]["name"] == "Deluxe Room"
        tomorrow = (date.today() + timedelta(days=1)).isoformat()
        day_after = (date.today() + timedelta(days=2)).isoformat()
        assert check_availability(tomorrow, day_after)["room_types"][0]["rooms_available"] == 3


# ---------- GeminiClient -> SDK config ----------

class FakeResponse:
    text = "Hello"


def capture_configs(monkeypatch):
    client = GeminiClient(api_key="test-key", models=["main"])
    configs = []

    def generate_content(model, contents, config):
        configs.append(config)
        return FakeResponse()

    monkeypatch.setattr(client._client.models, "generate_content", generate_content)
    return client, configs


def test_tools_turn_on_automatic_function_calling(monkeypatch):
    client, configs = capture_configs(monkeypatch)
    tools = build_tools(1)
    client.generate("system", [], "Rooms?", tools=tools)

    config = configs[0]
    assert [tool.__name__ for tool in config.tools] == TOOL_NAMES
    assert config.automatic_function_calling.disable is False
    assert config.automatic_function_calling.maximum_remote_calls == MAX_TOOL_CALLS


def test_no_tools_turns_automatic_function_calling_off(monkeypatch):
    client, configs = capture_configs(monkeypatch)
    client.generate("system", [], "Hi")

    assert configs[0].tools is None
    assert configs[0].automatic_function_calling.disable is True

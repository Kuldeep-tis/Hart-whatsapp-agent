from datetime import date, timedelta

import pytest

from core import room_service
from core.room_service import StayError
from database import repository


def day(offset: int) -> str:
    """A date `offset` days from today, as YYYY-MM-DD."""
    return (date.today() + timedelta(days=offset)).isoformat()


def add_room_type(agent_id, name, max_adults, max_children, total_rooms, base_price, description="", bed_type=""):
    return repository.create_room_type(
        agent_id, name=name, description=description, bed_type=bed_type, max_adults=max_adults,
        max_children=max_children, total_rooms=total_rooms, base_price=base_price,
    )


@pytest.fixture
def hotel(app):
    """A hotel with two room types. The app context stays open for the whole test."""
    with app.app_context():
        agent_id = repository.create_agent(name="Aria", hotel_name="Grand Horizon", knowledge_base="kb", is_active=True)
        deluxe = add_room_type(agent_id, "Deluxe Room", 2, 1, total_rooms=5, base_price=6000.0,
                               description="Garden view", bed_type="1 king bed")
        suite = add_room_type(agent_id, "Family Suite", 4, 2, total_rooms=2, base_price=12000.0)
        yield {"id": agent_id, "deluxe": deluxe, "suite": suite}


# ---------- calendar ----------

def test_calendar_uses_defaults_unless_a_night_is_set(hotel):
    repository.save_date_overrides(hotel["deluxe"], [day(2)], price=8000, rooms=1)
    first = date.today() + timedelta(days=1)

    (deluxe, nights), (suite, _) = room_service.calendar(hotel["id"], first, first + timedelta(days=1))
    assert (deluxe["name"], suite["name"]) == ("Deluxe Room", "Family Suite")

    default, override = nights
    assert (default.price, default.rooms_available, default.price_is_set, default.rooms_are_set) == (6000, 5, False, False)
    assert (override.price, override.rooms_available, override.price_is_set, override.rooms_are_set) == (8000, 1, True, True)


def test_calendar_price_and_rooms_can_be_set_separately(hotel):
    repository.save_date_overrides(hotel["deluxe"], [day(1)], price=7000, rooms=None)
    first = date.today() + timedelta(days=1)
    night = room_service.calendar(hotel["id"], first, first)[0][1][0]
    assert (night.price, night.price_is_set, night.rooms_available, night.rooms_are_set) == (7000, True, 5, False)


# ---------- room_types ----------

def test_room_types_lists_what_guests_need(hotel):
    result = room_service.room_types(hotel["id"])
    assert result["currency"] == "INR"
    assert result["room_types"][0] == {
        "name": "Deluxe Room", "description": "Garden view", "beds": "1 king bed",
        "max_adults": 2, "max_children": 1, "standard_price_per_night": 6000,
    }


def test_hotel_without_room_types(app):
    with app.app_context():
        agent_id = repository.create_agent(name="Kabir", hotel_name="Empty Inn", knowledge_base="kb", is_active=True)
        assert "error" in room_service.room_types(agent_id)
        with pytest.raises(StayError, match="No room types"):
            room_service.availability(agent_id, day(1), day(2))


# ---------- availability ----------

def test_availability_is_decided_by_the_busiest_night(hotel):
    repository.save_date_overrides(hotel["deluxe"], [day(2)], price=None, rooms=1)
    result = room_service.availability(hotel["id"], day(1), day(4), rooms=2)

    assert result["nights"] == 3
    assert result["room_types"] == [
        {"room_type": "Deluxe Room", "rooms_available": 1, "available": False, "not_enough_rooms_on": [day(2)]},
        {"room_type": "Family Suite", "rooms_available": 2, "available": True},
    ]


def test_check_out_night_is_not_part_of_the_stay(hotel):
    repository.save_date_overrides(hotel["deluxe"], [day(3)], price=None, rooms=0)   # sold out on check-out day
    deluxe = room_service.availability(hotel["id"], day(1), day(3))["room_types"][0]
    assert deluxe["available"] is True


def test_availability_needs_at_least_one_room(hotel):
    with pytest.raises(StayError, match="at least 1"):
        room_service.availability(hotel["id"], day(1), day(2), rooms=0)


# ---------- prices ----------

def test_prices_per_night_total_and_guest_fit(hotel):
    repository.save_date_overrides(hotel["deluxe"], [day(2)], price=7500.5, rooms=None)
    result = room_service.prices(hotel["id"], day(1), day(3), adults=3, children=0)

    assert (result["currency"], result["nights"], result["adults"]) == ("INR", 2, 3)
    deluxe, suite = result["room_types"]
    assert deluxe["price_per_night"] == {day(1): 6000, day(2): 7500.5}
    assert deluxe["total_price_per_room"] == 13500.5
    assert deluxe["fits_guests_in_one_room"] is False   # max 2 adults
    assert suite["fits_guests_in_one_room"] is True
    assert suite["total_price_per_room"] == 24000


def test_sold_out_room_has_no_price_to_quote(hotel):
    repository.save_date_overrides(hotel["deluxe"], [day(2)], price=None, rooms=0)
    deluxe, suite = room_service.prices(hotel["id"], day(1), day(3), adults=2)["room_types"]
    assert deluxe["available"] is False
    assert deluxe["sold_out_on"] == [day(2)]
    assert "total_price_per_room" not in deluxe and "price_per_night" not in deluxe
    assert suite["available"] is True


def test_prices_without_guest_count_tell_the_model_to_ask(hotel):
    result = room_service.prices(hotel["id"], day(1), day(2))
    assert "ask the guest how many adults and children" in result["guests"]
    assert "adults" not in result
    deluxe = result["room_types"][0]
    assert deluxe["total_price_per_room"] == 6000
    assert "fits_guests_in_one_room" not in deluxe   # unknown until the guest says


def test_negative_guest_count_is_an_error(hotel):
    with pytest.raises(StayError, match="cannot be negative"):
        room_service.prices(hotel["id"], day(1), day(2), adults=-1)


# ---------- room type filter ----------

def test_room_type_filter_is_case_insensitive(hotel):
    result = room_service.availability(hotel["id"], day(1), day(2), room_type="SUITE")
    assert [r["room_type"] for r in result["room_types"]] == ["Family Suite"]


def test_unknown_room_type_lists_the_real_ones(hotel):
    with pytest.raises(StayError, match="Deluxe Room, Family Suite"):
        room_service.prices(hotel["id"], day(1), day(2), adults=2, room_type="Penthouse")


# ---------- dates ----------

@pytest.mark.parametrize("check_in, check_out, message", [
    ("20-12-2030", day(2), "YYYY-MM-DD"),
    ("20301220", day(2), "YYYY-MM-DD"),
    (day(1), "2031-02-30", "2031-02-30 is not a real date"),
    (day(-1), day(2), "in the past"),
    (day(2), day(2), "after check_in"),
    (day(3), day(2), "after check_in"),
    (day(1), day(32), "at most 30 nights"),
])
def test_bad_dates_are_explained(hotel, check_in, check_out, message):
    with pytest.raises(StayError, match=message):
        room_service.availability(hotel["id"], check_in, check_out)


def test_thirty_nights_is_allowed(hotel):
    assert room_service.availability(hotel["id"], day(1), day(31))["nights"] == 30


# ---------- hotel isolation ----------

def test_other_hotels_rooms_never_show_up(hotel):
    other = repository.create_agent(name="Kabir", hotel_name="Other Hotel", knowledge_base="kb", is_active=True)
    villa = add_room_type(other, "Secret Villa", 2, 0, total_rooms=1, base_price=99999)
    repository.save_date_overrides(villa, [day(1)], price=1, rooms=0)

    first = date.today() + timedelta(days=1)
    assert all(room["agent_id"] == hotel["id"] for room, _ in room_service.calendar(hotel["id"], first, first))
    assert "Secret Villa" not in [t["name"] for t in room_service.room_types(hotel["id"])["room_types"]]
    assert "Secret Villa" not in [r["room_type"] for r in room_service.availability(hotel["id"], day(1), day(2))["room_types"]]
    with pytest.raises(StayError, match="No room type called"):
        room_service.prices(hotel["id"], day(1), day(2), adults=2, room_type="Secret Villa")


# ---------- money ----------

def test_money_drops_pointless_decimals():
    assert room_service._money(6000.0) == 6000
    assert isinstance(room_service._money(6000.0), int)
    assert room_service._money(6500.5) == 6500.5

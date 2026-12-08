"""Room types, prices and availability of one hotel. Used by the agent's tools and the admin panel.

Every room type has a default price per night (base_price) and a number of rooms (total_rooms).
The admin can override both for specific nights. For any night:

    price       = the price set for that night,  otherwise base_price
    rooms free  = the rooms set for that night,  otherwise total_rooms

A stay from check_in to check_out covers the nights check_in ... check_out - 1.
"""

import re
from dataclasses import dataclass
from datetime import date, timedelta

from database import repository

CURRENCY = "INR"
MAX_NIGHTS = 30
DATE_FORMAT = re.compile(r"\d{4}-\d{2}-\d{2}")


class StayError(ValueError):
    """Dates or other input the guest should correct. The message is shown to the model."""


@dataclass(frozen=True)
class Night:
    date: str                # YYYY-MM-DD
    price: float
    rooms_available: int
    price_is_set: bool       # True = set for this date, False = the room type's default
    rooms_are_set: bool


def nights_between(first_night: date, last_night: date) -> list[str]:
    return [(first_night + timedelta(days=i)).isoformat() for i in range((last_night - first_night).days + 1)]


def calendar(agent_id: int, first_night: date, last_night: date) -> list[tuple]:
    """[(room_type, [Night, ...]), ...] for every room type of the hotel, one Night per date."""
    dates = nights_between(first_night, last_night)
    rates, availability = repository.list_date_overrides(agent_id, dates[0], dates[-1])
    prices = {(r["room_type_id"], r["stay_date"]): r["price"] for r in rates}
    rooms = {(a["room_type_id"], a["stay_date"]): a["available_rooms"] for a in availability}

    result = []
    for room_type in repository.list_room_types(agent_id):
        nights = []
        for day in dates:
            key = (room_type["id"], day)
            nights.append(Night(
                date=day,
                price=prices.get(key, room_type["base_price"]),
                rooms_available=rooms.get(key, room_type["total_rooms"]),
                price_is_set=key in prices,
                rooms_are_set=key in rooms,
            ))
        result.append((room_type, nights))
    return result


# ---------- What the agent's tools return ----------

def room_types(agent_id: int) -> dict:
    types = repository.list_room_types(agent_id)
    if not types:
        return {"error": "No room types are set up for this hotel yet. Ask the guest to contact the front desk."}
    return {
        "currency": CURRENCY,
        "room_types": [
            {
                "name": t["name"],
                "description": t["description"],
                "beds": t["bed_type"],
                "max_adults": t["max_adults"],
                "max_children": t["max_children"],
                "standard_price_per_night": _money(t["base_price"]),
            }
            for t in types
        ],
        "note": "Prices can change by date. Use get_room_prices for the exact price of a stay.",
    }


def availability(agent_id: int, check_in: str, check_out: str, rooms: int = 1, room_type: str = "") -> dict:
    first, last = _parse_stay(check_in, check_out)
    if rooms < 1:
        raise StayError("rooms must be at least 1.")

    results = []
    for t, nights in _matching(calendar(agent_id, first, last), room_type):
        free = min(n.rooms_available for n in nights)   # the busiest night decides
        result = {"room_type": t["name"], "rooms_available": free, "available": free >= rooms}
        if free < rooms:
            result["not_enough_rooms_on"] = [n.date for n in nights if n.rooms_available < rooms]
        results.append(result)
    return {
        "check_in": check_in,
        "check_out": check_out,
        "nights": len(nights_between(first, last)),
        "rooms_requested": rooms,
        "room_types": results,
    }


def prices(agent_id: int, check_in: str, check_out: str, adults: int = 0, children: int = 0,
           room_type: str = "") -> dict:
    """Prices only for room types that are free for the whole stay, so a sold-out room is never quoted.

    Prices are per room. adults = 0 means the guest has not said how many people are coming yet.
    """
    first, last = _parse_stay(check_in, check_out)
    if adults < 0 or children < 0:
        raise StayError("The number of adults and children cannot be negative.")
    guests_known = adults > 0

    results = []
    for t, nights in _matching(calendar(agent_id, first, last), room_type):
        result = {"room_type": t["name"], "max_adults": t["max_adults"], "max_children": t["max_children"]}
        if guests_known:
            result["fits_guests_in_one_room"] = adults <= t["max_adults"] and children <= t["max_children"]
        result["available"] = min(n.rooms_available for n in nights) > 0
        if result["available"]:
            result["price_per_night"] = {n.date: _money(n.price) for n in nights}
            result["total_price_per_room"] = _money(sum(n.price for n in nights))
        else:
            result["sold_out_on"] = [n.date for n in nights if n.rooms_available == 0]
        results.append(result)
    answer = {
        "currency": CURRENCY,
        "check_in": check_in,
        "check_out": check_out,
        "nights": len(nights_between(first, last)),
        "room_types": results,
    }
    if guests_known:
        answer.update(adults=adults, children=children)
    else:
        answer["guests"] = ("Not given yet. Prices are per room: give them, then ask the guest how many "
                            "adults and children are coming, to check the room fits.")
    return answer


# ---------- Helpers ----------

def _parse_stay(check_in: str, check_out: str) -> tuple[date, date]:
    """Check the dates; return (first night, last night)."""
    arrival, departure = _parse_date("check_in", check_in), _parse_date("check_out", check_out)
    if arrival < date.today():
        raise StayError(f"check_in {check_in} is in the past. Today is {date.today().isoformat()}.")
    if departure <= arrival:
        raise StayError("check_out must be after check_in.")
    if (departure - arrival).days > MAX_NIGHTS:
        raise StayError(f"Stays can be at most {MAX_NIGHTS} nights here. Ask the guest to contact the front desk.")
    return arrival, departure - timedelta(days=1)


def _parse_date(name: str, value: str) -> date:
    if not isinstance(value, str) or not DATE_FORMAT.fullmatch(value):
        raise StayError("Dates must be in YYYY-MM-DD format.")
    try:
        return date.fromisoformat(value)
    except ValueError:   # e.g. 2027-02-30
        raise StayError(f"{name} {value} is not a real date. Ask the guest which date they mean.") from None


def _matching(rooms: list[tuple], room_type: str) -> list[tuple]:
    """Only the room types whose name contains `room_type` (all of them when it is empty)."""
    if not rooms:
        raise StayError("No room types are set up for this hotel yet. Ask the guest to contact the front desk.")
    wanted = room_type.strip().lower()
    matches = [(t, nights) for t, nights in rooms if wanted in t["name"].lower()]
    if not matches:
        names = ", ".join(t["name"] for t, _ in rooms)
        raise StayError(f"No room type called '{room_type}'. This hotel has: {names}.")
    return matches


def _money(amount: float) -> int | float:
    """6000.0 -> 6000, 6500.5 stays 6500.5 (so the model never says "6000.0")."""
    return int(amount) if float(amount).is_integer() else round(amount, 2)

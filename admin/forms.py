"""Admin forms (hotel, room type, prices and availability for dates): read, check and clean them."""

import json
import math
import sqlite3
from dataclasses import dataclass, field
from datetime import date

from werkzeug.datastructures import MultiDict

MAX_NAME_CHARS = 100
MAX_KNOWLEDGE_BASE_CHARS = 200_000
FIRST_DATE, LAST_DATE = date(2000, 1, 1), date(2099, 12, 31)   # the dates an admin can pick

# Pre-filled in the "Add hotel" form so the admin knows what to write.
KNOWLEDGE_BASE_TEMPLATE = """\
Hotel name:
Type: (e.g. 5-star beach resort)
Address:
Front desk phone:
Email:
Website:

CHECK-IN / CHECK-OUT
- Check-in time:
- Check-out time:
- Early check-in / late check-out:

(Room types, prices and availability are added on this hotel's Rooms page.)

INCLUDED IN EVERY ROOM
-

AMENITIES (pool, gym, spa, parking, laundry ... with timings)
-

DINING (restaurants, cuisine, timings, room service)
-

POLICIES
- Cancellation:
- ID required at check-in:
- Payment methods:
- Children / extra bed:
- Pets:
- Smoking:

TRANSPORT
- Airport / railway station distance:
- Pickup / drop charges:

FAQS
- Q:
  A:
"""


@dataclass
class HotelForm:
    hotel_name: str = ""
    agent_name: str = ""
    knowledge_base: str = ""
    is_active: bool = True
    errors: dict[str, str] = field(default_factory=dict)

    @classmethod
    def blank(cls) -> "HotelForm":
        return cls(knowledge_base=KNOWLEDGE_BASE_TEMPLATE)

    @classmethod
    def from_agent(cls, agent: sqlite3.Row) -> "HotelForm":
        return cls(
            hotel_name=agent["hotel_name"],
            agent_name=agent["name"],
            knowledge_base=agent["knowledge_base"],
            is_active=bool(agent["is_active"]),
        )

    @classmethod
    def from_request(cls, form: MultiDict) -> "HotelForm":
        return cls(
            hotel_name=form.get("hotel_name", "").strip(),
            agent_name=form.get("agent_name", "").strip(),
            knowledge_base=form.get("knowledge_base", "").replace("\r\n", "\n").strip(),
            is_active=form.get("is_active") == "on",
        )

    def validate(self) -> bool:
        for name, label in (("hotel_name", "Hotel name"), ("agent_name", "Agent name")):
            value = getattr(self, name)
            if not value:
                self.errors[name] = f"{label} is required."
            elif len(value) > MAX_NAME_CHARS:
                self.errors[name] = f"{label} can have at most {MAX_NAME_CHARS} characters."

        if not self.knowledge_base:
            self.errors["knowledge_base"] = "The knowledge base is required: the agent answers only from it."
        elif len(self.knowledge_base) > MAX_KNOWLEDGE_BASE_CHARS:
            self.errors["knowledge_base"] = f"The knowledge base can have at most {MAX_KNOWLEDGE_BASE_CHARS:,} characters."
        elif self.knowledge_base[0] in "{[":
            # Looks like JSON: check it, and store it neatly formatted.
            try:
                self.knowledge_base = json.dumps(json.loads(self.knowledge_base), indent=2, ensure_ascii=False)
            except json.JSONDecodeError as exc:
                self.errors["knowledge_base"] = f"This looks like JSON but has an error on line {exc.lineno}: {exc.msg}."

        return not self.errors

    def values(self) -> dict:
        """Keyword arguments for repository.create_agent / update_agent."""
        return {
            "name": self.agent_name,
            "hotel_name": self.hotel_name,
            "knowledge_base": self.knowledge_base,
            "is_active": self.is_active,
        }


# ---------- Rooms ----------

MAX_DATE_RANGE_NIGHTS = 366


@dataclass
class RoomTypeForm:
    name: str = ""
    description: str = ""
    bed_type: str = ""
    max_adults: str = "2"
    max_children: str = "0"
    total_rooms: str = ""
    base_price: str = ""
    errors: dict[str, str] = field(default_factory=dict)
    clean: dict = field(default_factory=dict)   # checked values, filled by validate()

    @classmethod
    def from_room_type(cls, room_type: sqlite3.Row) -> "RoomTypeForm":
        price = room_type["base_price"]
        return cls(
            name=room_type["name"],
            description=room_type["description"],
            bed_type=room_type["bed_type"],
            max_adults=str(room_type["max_adults"]),
            max_children=str(room_type["max_children"]),
            total_rooms=str(room_type["total_rooms"]),
            base_price=str(int(price) if float(price).is_integer() else price),
        )

    @classmethod
    def from_request(cls, form: MultiDict) -> "RoomTypeForm":
        return cls(**{name: form.get(name, "").strip() for name in
                      ("name", "description", "bed_type", "max_adults", "max_children", "total_rooms", "base_price")})

    def validate(self) -> bool:
        if not self.name:
            self.errors["name"] = "Room type name is required."
        elif len(self.name) > MAX_NAME_CHARS:
            self.errors["name"] = f"At most {MAX_NAME_CHARS} characters."
        if len(self.description) > 1000:
            self.errors["description"] = "At most 1,000 characters."
        if len(self.bed_type) > MAX_NAME_CHARS:
            self.errors["bed_type"] = f"At most {MAX_NAME_CHARS} characters."

        self.clean = {
            "name": self.name,
            "description": self.description,
            "bed_type": self.bed_type,
            "max_adults": _number(self, "max_adults", self.max_adults, whole=True, minimum=1, maximum=20),
            "max_children": _number(self, "max_children", self.max_children, whole=True, minimum=0, maximum=20),
            "total_rooms": _number(self, "total_rooms", self.total_rooms, whole=True, minimum=0, maximum=10_000),
            "base_price": _number(self, "base_price", self.base_price, whole=False, minimum=0, maximum=10_000_000),
        }
        return not self.errors


@dataclass
class DateOverrideForm:
    """Set the price and/or rooms free of one room type for a range of nights (or reset them)."""
    room_type_id: str = ""
    first_night: str = ""
    last_night: str = ""
    price: str = ""
    rooms: str = ""
    errors: dict[str, str] = field(default_factory=dict)
    clean: dict = field(default_factory=dict)

    @classmethod
    def from_request(cls, form: MultiDict) -> "DateOverrideForm":
        return cls(**{name: form.get(name, "").strip() for name in
                      ("room_type_id", "first_night", "last_night", "price", "rooms")})

    def validate(self, room_type_ids: set[int], resetting: bool) -> bool:
        room_type_id = _number(self, "room_type_id", self.room_type_id, whole=True, minimum=1, maximum=None)
        if "room_type_id" in self.errors or room_type_id not in room_type_ids:
            self.errors["room_type_id"] = "Choose a room type."

        first, last = _date(self, "first_night", self.first_night), _date(self, "last_night", self.last_night)
        if first and last:
            if last < first:
                self.errors["last_night"] = "The last night must be on or after the first night."
            elif (last - first).days >= MAX_DATE_RANGE_NIGHTS:
                self.errors["last_night"] = f"Choose at most {MAX_DATE_RANGE_NIGHTS} nights at a time."

        price = rooms = None
        if not resetting:
            if not self.price and not self.rooms:
                self.errors["price"] = "Enter a price, a number of rooms, or both."
            if self.price:
                price = _number(self, "price", self.price, whole=False, minimum=0, maximum=10_000_000)
            if self.rooms:
                rooms = _number(self, "rooms", self.rooms, whole=True, minimum=0, maximum=10_000)

        self.clean = {"room_type_id": room_type_id, "first_night": first, "last_night": last,
                      "price": price, "rooms": rooms}
        return not self.errors


def _number(form, field_name: str, text: str, whole: bool, minimum: float, maximum: float | None):
    """Parse a number typed in a form field. On a problem, record an error and return None."""
    try:
        value = int(text) if whole else float(text.replace(",", ""))
    except ValueError:
        value = math.nan
    if not math.isfinite(value):
        form.errors[field_name] = "Enter a whole number." if whole else "Enter a number."
        return None
    if value < minimum or (maximum is not None and value > maximum):
        form.errors[field_name] = f"Must be between {minimum:g} and {maximum:g}." if maximum is not None else f"Must be at least {minimum:g}."
        return None
    return value


def parse_date(text: str) -> date:
    """A YYYY-MM-DD date between FIRST_DATE and LAST_DATE, else ValueError."""
    day = date.fromisoformat(text)
    if not FIRST_DATE <= day <= LAST_DATE:
        raise ValueError(f"{text} is outside {FIRST_DATE.year}-{LAST_DATE.year}")
    return day


def _date(form, field_name: str, text: str) -> date | None:
    try:
        return parse_date(text)
    except ValueError:
        form.errors[field_name] = f"Choose a date between {FIRST_DATE.year} and {LAST_DATE.year}."
        return None

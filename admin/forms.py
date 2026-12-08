"""The hotel form: read it from the request, check it and clean it up."""

import json
import sqlite3
from dataclasses import dataclass, field

from werkzeug.datastructures import MultiDict

MAX_NAME_CHARS = 100
MAX_KNOWLEDGE_BASE_CHARS = 200_000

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

ROOMS AND PRICES
- Room type, size, beds, max guests, price per night:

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

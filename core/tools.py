"""Tools the chat agent can use (Gemini function calling).

Gemini reads each tool's name, parameters and docstring and decides from the guest's message
whether a tool is needed. The Gemini SDK then runs the tool and sends the result back to
the model automatically:

    "What rooms do you have?"                ->  get_room_types()
    "Is a room free from 20 to 22 Dec?"      ->  check_availability("2026-12-20", "2026-12-22")
    "Price for 2 adults that weekend?"       ->  get_room_prices("2026-12-19", "2026-12-21", adults=2)
    "Do you have a pool?"                    ->  no tool: answered from the knowledge base

build_tools() fixes the hotel, so the model can never look at another hotel's rooms.
"""

import functools
import logging
from typing import Callable

from core import room_service

logger = logging.getLogger(__name__)


def build_tools(agent_id: int) -> list[Callable]:
    """The tools for one hotel's agent."""

    def get_room_types() -> dict:
        """List all room types of this hotel: name, description, beds, maximum adults and
        children per room, and the standard price per night.

        Use this when the guest asks which rooms or room types the hotel has, or about a
        room's beds, size, view or how many people fit in it.
        """
        return room_service.room_types(agent_id)

    def check_availability(check_in: str, check_out: str, rooms: int = 1, room_type: str = "") -> dict:
        """Check which room types have rooms free for the whole stay.

        Use this when the guest asks whether rooms are available for certain dates.
        If the guest has not given both dates yet, ask for them before using this tool.

        Args:
            check_in: Arrival date, YYYY-MM-DD.
            check_out: Departure date, YYYY-MM-DD (after check_in).
            rooms: How many rooms the guest needs. Default 1.
            room_type: Optional. Only this room type, e.g. "Deluxe". Empty = all room types.
        """
        return room_service.availability(agent_id, check_in, check_out, rooms, room_type)

    def get_room_prices(check_in: str, check_out: str, adults: int = 0, children: int = 0,
                        room_type: str = "") -> dict:
        """Get the price per night and the total price of a stay for each room type that is
        free for the whole stay, and whether the guests fit in one room.

        Use this when the guest asks how much a room or a stay costs for certain dates.
        If the guest has not given both dates yet, ask for them before using this tool.

        Args:
            check_in: Arrival date, YYYY-MM-DD.
            check_out: Departure date, YYYY-MM-DD (after check_in).
            adults: Number of adults the guest said. 0 when the guest has not said yet:
                never guess it.
            children: Number of children. 0 when the guest mentions no children.
            room_type: Optional. Only this room type, e.g. "Suite". Empty = all room types.
        """
        return room_service.prices(agent_id, check_in, check_out, adults, children, room_type)

    return [_with_logging(tool, agent_id) for tool in (get_room_types, check_availability, get_room_prices)]


def _with_logging(tool: Callable, agent_id: int) -> Callable:
    """Log every call, and turn errors into {"error": ...} answers the model can explain.

    functools.wraps keeps the name, docstring and parameters that Gemini reads.
    """

    @functools.wraps(tool)
    def wrapper(*args, **kwargs):
        logger.info("Agent %s uses tool %s %s", agent_id, tool.__name__, kwargs or args or "")
        try:
            return tool(*args, **kwargs)
        except room_service.StayError as exc:
            return {"error": str(exc)}
        except Exception:
            logger.exception("Tool %s failed for agent %s", tool.__name__, agent_id)
            return {"error": "This information is not available right now. Suggest contacting the front desk."}

    return wrapper

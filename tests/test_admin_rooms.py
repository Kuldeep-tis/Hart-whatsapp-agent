from datetime import date, timedelta

import pytest

from conftest import admin_post
from database import repository
from database.connection import get_db

DELUXE = {
    "name": "Deluxe Room",
    "description": "Sea view, balcony",
    "bed_type": "1 king bed",
    "max_adults": "2",
    "max_children": "1",
    "total_rooms": "10",
    "base_price": "6500",
}


def in_days(n: int) -> str:
    return (date.today() + timedelta(days=n)).isoformat()


@pytest.fixture
def hotels(app):
    """Two hotels: (A, B)."""
    with app.app_context():
        a = repository.create_agent(name="Aria", hotel_name="Hotel A", knowledge_base="A", is_active=True)
        b = repository.create_agent(name="Bea", hotel_name="Hotel B", knowledge_base="B", is_active=True)
    return a, b


def add_room(client, hotel_id, **changes):
    return admin_post(client, f"/admin/hotels/{hotel_id}/rooms/new", {**DELUXE, **changes})


def room_ids(app, hotel_id):
    with app.app_context():
        return [r["id"] for r in repository.list_room_types(hotel_id)]


def count_overrides(app):
    with app.app_context():
        db = get_db()
        return (db.execute("SELECT COUNT(*) FROM room_rates").fetchone()[0],
                db.execute("SELECT COUNT(*) FROM room_availability").fetchone()[0])


def set_dates(client, hotel_id, room_id, first, last, price="", rooms="", action="save"):
    return admin_post(client, f"/admin/hotels/{hotel_id}/rooms/dates", {
        "room_type_id": str(room_id), "first_night": first, "last_night": last,
        "price": price, "rooms": rooms, "action": action,
    })


# ---------- Access ----------

def test_rooms_pages_need_login(client, hotels):
    a, _ = hotels
    for url in (f"/admin/hotels/{a}/rooms/", f"/admin/hotels/{a}/rooms/new"):
        response = client.get(url)
        assert response.status_code == 302
        assert response.headers["Location"].endswith("/admin/login")


def test_rooms_post_without_csrf_is_rejected(admin_client, hotels):
    a, _ = hotels
    assert admin_client.post(f"/admin/hotels/{a}/rooms/new", data=DELUXE).status_code == 400


def test_adding_a_hotel_goes_to_its_rooms_page(admin_client):
    response = admin_post(admin_client, "/admin/hotels/new", {
        "hotel_name": "New Hotel", "agent_name": "Nia", "knowledge_base": "Info", "is_active": "on",
    })
    assert response.status_code == 302
    assert response.headers["Location"].endswith("/admin/hotels/1/rooms/")


def test_unknown_hotel_rooms_page_is_404(admin_client):
    assert admin_client.get("/admin/hotels/999/rooms/").status_code == 404


def test_empty_rooms_page(admin_client, hotels):
    a, _ = hotels
    page = admin_client.get(f"/admin/hotels/{a}/rooms/").get_data(as_text=True)
    assert "No room types yet" in page


# ---------- Room types ----------

def test_add_room_type(app, admin_client, hotels):
    a, _ = hotels
    response = add_room(admin_client, a)
    assert response.status_code == 302
    page = admin_client.get(f"/admin/hotels/{a}/rooms/").get_data(as_text=True)
    assert "Deluxe Room" in page
    assert "₹6,500" in page
    assert len(room_ids(app, a)) == 1


@pytest.mark.parametrize("changes, message", [
    ({"name": ""}, "Room type name is required"),
    ({"base_price": "cheap"}, "Enter a number"),
    ({"base_price": "nan"}, "Enter a number"),
    ({"max_adults": "0"}, "Must be between 1 and 20"),
])
def test_room_type_validation(app, admin_client, hotels, changes, message):
    a, _ = hotels
    response = add_room(admin_client, a, **changes)
    assert response.status_code == 400
    assert message in response.get_data(as_text=True)
    assert room_ids(app, a) == []


def test_duplicate_room_type_name(admin_client, hotels):
    a, b = hotels
    add_room(admin_client, a)
    response = add_room(admin_client, a)
    assert response.status_code == 400
    assert "already has a room type with this name" in response.get_data(as_text=True)
    assert add_room(admin_client, b).status_code == 302   # another hotel may use the same name


def test_edit_room_type(app, admin_client, hotels):
    a, _ = hotels
    add_room(admin_client, a)
    (room_id,) = room_ids(app, a)
    assert "6500" in admin_client.get(f"/admin/hotels/{a}/rooms/{room_id}/edit").get_data(as_text=True)

    response = admin_post(admin_client, f"/admin/hotels/{a}/rooms/{room_id}/edit",
                          {**DELUXE, "name": "Premier Room", "base_price": "8000"})
    assert response.status_code == 302
    with app.app_context():
        room = repository.get_room_type(room_id)
    assert (room["name"], room["base_price"]) == ("Premier Room", 8000)


def test_delete_room_type_also_deletes_its_dates(app, admin_client, hotels):
    a, _ = hotels
    add_room(admin_client, a)
    (room_id,) = room_ids(app, a)
    set_dates(admin_client, a, room_id, in_days(1), in_days(3), price="9000", rooms="2")
    assert count_overrides(app) == (3, 3)

    assert admin_post(admin_client, f"/admin/hotels/{a}/rooms/{room_id}/delete").status_code == 302
    assert room_ids(app, a) == []
    assert count_overrides(app) == (0, 0)


def test_other_hotels_room_type_is_404(app, admin_client, hotels):
    a, b = hotels
    add_room(admin_client, b)
    (b_room,) = room_ids(app, b)
    assert admin_client.get(f"/admin/hotels/{a}/rooms/{b_room}/edit").status_code == 404
    assert admin_post(admin_client, f"/admin/hotels/{a}/rooms/{b_room}/edit", DELUXE).status_code == 404
    assert admin_post(admin_client, f"/admin/hotels/{a}/rooms/{b_room}/delete").status_code == 404
    assert room_ids(app, b) == [b_room]


def test_delete_confirmation_is_safe_for_any_room_name(admin_client, hotels):
    a, _ = hotels
    add_room(admin_client, a, name="King's Suite');alert(1);//")
    page = admin_client.get(f"/admin/hotels/{a}/rooms/").get_data(as_text=True)
    assert "onsubmit" not in page   # no inline JS; admin.js reads data-confirm
    assert 'data-confirm="Delete King&#39;s Suite&#39;);alert(1);// and all' in page


def test_huge_room_type_id_is_404(admin_client, hotels):
    a, _ = hotels
    assert admin_client.get(f"/admin/hotels/{a}/rooms/{2**64}/edit").status_code == 404


@pytest.mark.parametrize("start", ["9999-12-31", "0001-01-01", "not-a-date"])
def test_calendar_start_out_of_range_shows_today(admin_client, hotels, start):
    a, _ = hotels
    add_room(admin_client, a)
    response = admin_client.get(f"/admin/hotels/{a}/rooms/?start={start}")
    assert response.status_code == 200
    assert date.today().strftime("%d %b") in response.get_data(as_text=True)


def test_hotels_list_shows_room_count(admin_client, hotels):
    a, _ = hotels
    add_room(admin_client, a)
    add_room(admin_client, a, name="Suite")
    page = admin_client.get("/admin/").get_data(as_text=True)
    assert "Rooms (2)" in page
    assert "Rooms (0)" in page


# ---------- Prices and rooms free for dates ----------

@pytest.fixture
def room(app, admin_client, hotels):
    """Hotel A with one room type: (hotel_id, room_type_id)."""
    a, _ = hotels
    add_room(admin_client, a)
    return a, room_ids(app, a)[0]


@pytest.mark.parametrize("price, rooms, expected", [
    ("9000", "", (2, 0)),
    ("", "3", (0, 2)),
    ("9000", "3", (2, 2)),
])
def test_save_dates(app, admin_client, room, price, rooms, expected):
    hotel_id, room_id = room
    response = set_dates(admin_client, hotel_id, room_id, in_days(5), in_days(6), price=price, rooms=rooms)
    assert response.status_code == 302
    assert response.headers["Location"].endswith(f"/admin/hotels/{hotel_id}/rooms/?start={in_days(5)}")
    assert count_overrides(app) == expected


def test_calendar_shows_saved_values(admin_client, room):
    hotel_id, room_id = room
    set_dates(admin_client, hotel_id, room_id, in_days(2), in_days(2), price="12000", rooms="0")
    page = admin_client.get(f"/admin/hotels/{hotel_id}/rooms/?start={in_days(2)}").get_data(as_text=True)
    assert '<span class="is-set">₹12,000</span>' in page
    assert "Sold out" in page


@pytest.mark.parametrize("first, last, price, rooms, message", [
    (in_days(1), in_days(2), "", "", "Enter a price, a number of rooms, or both"),
    (in_days(5), in_days(2), "9000", "", "The last night must be on or after the first night"),
    (in_days(1), in_days(400), "9000", "", "Choose at most 366 nights at a time"),
    ("9999-12-31", "9999-12-31", "9000", "", "Choose a date between 2000 and 2099"),
])
def test_date_form_validation(app, admin_client, room, first, last, price, rooms, message):
    hotel_id, room_id = room
    response = set_dates(admin_client, hotel_id, room_id, first, last, price=price, rooms=rooms)
    assert response.status_code == 400
    assert message in response.get_data(as_text=True)
    assert count_overrides(app) == (0, 0)


def test_date_form_rejects_other_hotels_room_type(app, admin_client, hotels, room):
    hotel_id, _ = room
    _, b = hotels
    add_room(admin_client, b)
    (b_room,) = room_ids(app, b)
    response = set_dates(admin_client, hotel_id, b_room, in_days(1), in_days(2), price="1")
    assert response.status_code == 400
    assert "Choose a room type" in response.get_data(as_text=True)
    assert count_overrides(app) == (0, 0)


def test_reset_dates(app, admin_client, room):
    hotel_id, room_id = room
    set_dates(admin_client, hotel_id, room_id, in_days(1), in_days(4), price="9000", rooms="1")
    assert count_overrides(app) == (4, 4)

    response = set_dates(admin_client, hotel_id, room_id, in_days(2), in_days(3), action="reset")
    assert response.status_code == 302
    assert count_overrides(app) == (2, 2)   # nights 1 and 4 keep their values

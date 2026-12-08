"""Admin pages for one hotel's rooms. Like every admin page, they need a logged-in admin.

GET       /admin/hotels/<id>/rooms/                     room types, prices & availability for dates, calendar
GET POST  /admin/hotels/<id>/rooms/new                  add a room type
GET POST  /admin/hotels/<id>/rooms/<room_id>/edit       edit a room type
POST      /admin/hotels/<id>/rooms/<room_id>/delete     delete a room type
POST      /admin/hotels/<id>/rooms/dates                set (or reset) price / rooms free for a range of nights
"""

import sqlite3
from datetime import date, timedelta

from flask import Blueprint, abort, flash, redirect, render_template, request, url_for

from admin.forms import DateOverrideForm, RoomTypeForm, parse_date
from core import room_service
from database import repository

rooms_bp = Blueprint("rooms", __name__, url_prefix="/hotels/<id:agent_id>/rooms")

CALENDAR_DAYS = 14
DUPLICATE_ROOM_TYPE = "This hotel already has a room type with this name."


@rooms_bp.get("/")
def index(agent_id: int):
    hotel = _hotel_or_404(agent_id)
    start = request.args.get("start", type=parse_date) or date.today()
    last = start + timedelta(days=CALENDAR_DAYS - 1)
    date_form = DateOverrideForm(first_night=start.isoformat(), last_night=last.isoformat())
    return _rooms_page(hotel, start, date_form)


@rooms_bp.route("/new", methods=["GET", "POST"])
def new_room_type(agent_id: int):
    hotel = _hotel_or_404(agent_id)
    if request.method != "POST":
        return render_template("admin/room_type_form.html", hotel=hotel, form=RoomTypeForm(), room_type_id=None)

    form = RoomTypeForm.from_request(request.form)
    if form.validate():
        try:
            repository.create_room_type(agent_id, **form.clean)
        except sqlite3.IntegrityError:
            form.errors["name"] = DUPLICATE_ROOM_TYPE
        else:
            flash(f"{form.name} was added.", "success")
            return redirect(url_for("admin.rooms.index", agent_id=agent_id))
    return render_template("admin/room_type_form.html", hotel=hotel, form=form, room_type_id=None), 400


@rooms_bp.route("/<id:room_type_id>/edit", methods=["GET", "POST"])
def edit_room_type(agent_id: int, room_type_id: int):
    hotel = _hotel_or_404(agent_id)
    room_type = _room_type_or_404(agent_id, room_type_id)
    if request.method != "POST":
        form = RoomTypeForm.from_room_type(room_type)
        return render_template("admin/room_type_form.html", hotel=hotel, form=form, room_type_id=room_type_id)

    form = RoomTypeForm.from_request(request.form)
    if form.validate():
        try:
            repository.update_room_type(room_type_id, **form.clean)
        except sqlite3.IntegrityError:
            form.errors["name"] = DUPLICATE_ROOM_TYPE
        else:
            flash(f"{form.name} was saved.", "success")
            return redirect(url_for("admin.rooms.index", agent_id=agent_id))
    return render_template("admin/room_type_form.html", hotel=hotel, form=form, room_type_id=room_type_id), 400


@rooms_bp.post("/<id:room_type_id>/delete")
def delete_room_type(agent_id: int, room_type_id: int):
    room_type = _room_type_or_404(agent_id, room_type_id)
    repository.delete_room_type(room_type_id)
    flash(f"{room_type['name']} was deleted, with its prices and availability for dates.", "success")
    return redirect(url_for("admin.rooms.index", agent_id=agent_id))


@rooms_bp.post("/dates")
def set_dates(agent_id: int):
    hotel = _hotel_or_404(agent_id)
    resetting = request.form.get("action") == "reset"
    form = DateOverrideForm.from_request(request.form)
    room_type_ids = {t["id"] for t in repository.list_room_types(agent_id)}
    if not form.validate(room_type_ids, resetting):
        return _rooms_page(hotel, date.today(), form, status=400)

    values = form.clean
    first, last = values["first_night"], values["last_night"]
    if resetting:
        repository.clear_date_overrides(values["room_type_id"], first.isoformat(), last.isoformat())
        flash(f"Nights {first:%d %b} to {last:%d %b} are back to the default price and rooms.", "success")
    else:
        nights = room_service.nights_between(first, last)
        repository.save_date_overrides(values["room_type_id"], nights, values["price"], values["rooms"])
        flash(f"Saved for {len(nights)} night(s), {first:%d %b} to {last:%d %b}.", "success")
    return redirect(url_for("admin.rooms.index", agent_id=agent_id, start=first.isoformat()))


# ---------- Helpers ----------

def _rooms_page(hotel: sqlite3.Row, start: date, date_form: DateOverrideForm, status: int = 200):
    last = start + timedelta(days=CALENDAR_DAYS - 1)
    return render_template(
        "admin/rooms.html",
        hotel=hotel,
        room_types=repository.list_room_types(hotel["id"]),
        calendar=room_service.calendar(hotel["id"], start, last),
        days=[start + timedelta(days=i) for i in range(CALENDAR_DAYS)],
        previous_start=(start - timedelta(days=CALENDAR_DAYS)).isoformat(),
        next_start=(start + timedelta(days=CALENDAR_DAYS)).isoformat(),
        date_form=date_form,
    ), status


def _hotel_or_404(agent_id: int) -> sqlite3.Row:
    hotel = repository.get_agent(agent_id)
    if hotel is None:
        abort(404, "This hotel does not exist.")
    return hotel


def _room_type_or_404(agent_id: int, room_type_id: int) -> sqlite3.Row:
    room_type = repository.get_room_type(room_type_id)
    if room_type is None or room_type["agent_id"] != agent_id:   # never edit another hotel's rooms
        abort(404, "This room type does not exist.")
    return room_type

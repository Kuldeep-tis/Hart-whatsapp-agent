"""Admin pages.

GET       /admin/                         list of hotels
GET POST  /admin/login                    login form
POST      /admin/logout
GET POST  /admin/hotels/new               add a hotel and its knowledge base
GET POST  /admin/hotels/<id>/edit         edit a hotel
POST      /admin/hotels/<id>/toggle       switch a hotel's chat on / off
Rooms pages: see room_routes.py
"""

import logging
import sqlite3

from flask import Blueprint, abort, current_app, flash, redirect, render_template, request, url_for

from admin import auth
from admin.forms import HotelForm
from database import repository

logger = logging.getLogger(__name__)

admin_bp = Blueprint(
    "admin", __name__, url_prefix="/admin", template_folder="templates", static_folder="static"
)

PUBLIC_ENDPOINTS = {"admin.login", "admin.static"}   # everything else needs a logged-in admin
# A 200,000-character knowledge base in Hindi is about 1.8 MB once form-encoded (the app default is 512 KB).
MAX_ADMIN_REQUEST_BYTES = 4 * 1024 * 1024
DUPLICATE_AGENT = "This hotel already has an agent with this name."


@admin_bp.before_request
def protect_admin_pages():
    request.max_content_length = request.max_form_memory_size = MAX_ADMIN_REQUEST_BYTES
    if request.method == "POST":
        auth.check_csrf()
    if request.endpoint not in PUBLIC_ENDPOINTS and not auth.current_admin():
        return redirect(url_for("admin.login"))
    return None


@admin_bp.context_processor
def template_values():
    return {"csrf_token": auth.csrf_token, "admin_id": auth.current_admin()}


@admin_bp.app_template_filter("money")
def money(amount: float) -> str:
    """6000 -> "6,000" and 6500.5 -> "6,500.50"."""
    return f"{amount:,.0f}" if float(amount).is_integer() else f"{amount:,.2f}"


# ---------- Login ----------

@admin_bp.route("/login", methods=["GET", "POST"])
def login():
    if auth.current_admin():
        return redirect(url_for("admin.hotels"))
    if request.method != "POST":   # GET (and HEAD) show the form
        return render_template("admin/login.html", configured=auth.is_configured())

    ip = request.remote_addr or "unknown"
    admin_id = request.form.get("admin_id", "").strip()
    if not current_app.extensions["admin_login_limiter"].allow(ip):
        error, status = "Too many login attempts. Please wait 5 minutes and try again.", 429
    elif auth.check_credentials(admin_id, request.form.get("password", "")):
        auth.log_in(admin_id)
        logger.info("Admin %s logged in from %s", admin_id, ip)
        return redirect(url_for("admin.hotels"))
    else:
        logger.warning("Failed admin login for %r from %s", admin_id, ip)
        error, status = "Wrong admin ID or password.", 401

    return render_template("admin/login.html", configured=auth.is_configured(),
                           error=error, admin_id_value=admin_id), status


@admin_bp.post("/logout")
def logout():
    auth.log_out()
    return redirect(url_for("admin.login"))


# ---------- Hotels ----------

@admin_bp.get("/")
def hotels():
    return render_template("admin/hotels.html", agents=repository.list_all_agents())


@admin_bp.route("/hotels/new", methods=["GET", "POST"])
def new_hotel():
    if request.method != "POST":   # GET (and HEAD) show the form
        return render_template("admin/hotel_form.html", form=HotelForm.blank(), agent_id=None)

    form = HotelForm.from_request(request.form)
    if form.validate():
        try:
            agent_id = repository.create_agent(**form.values())
        except sqlite3.IntegrityError:
            form.errors["agent_name"] = DUPLICATE_AGENT
        else:
            flash(f"{form.hotel_name} was added. Next, add its room types.", "success")
            return redirect(url_for("admin.rooms.index", agent_id=agent_id))
    return render_template("admin/hotel_form.html", form=form, agent_id=None), 400


@admin_bp.route("/hotels/<id:agent_id>/edit", methods=["GET", "POST"])
def edit_hotel(agent_id: int):
    agent = _get_agent_or_404(agent_id)
    if request.method != "POST":   # GET (and HEAD) show the form
        return render_template("admin/hotel_form.html", form=HotelForm.from_agent(agent), agent_id=agent_id)

    form = HotelForm.from_request(request.form)
    if form.validate():
        try:
            repository.update_agent(agent_id, **form.values())
        except sqlite3.IntegrityError:
            form.errors["agent_name"] = DUPLICATE_AGENT
        else:
            flash(f"{form.hotel_name} was saved.", "success")
            return redirect(url_for("admin.hotels"))
    return render_template("admin/hotel_form.html", form=form, agent_id=agent_id), 400


@admin_bp.post("/hotels/<id:agent_id>/toggle")
def toggle_hotel(agent_id: int):
    agent = _get_agent_or_404(agent_id)
    turn_on = not agent["is_active"]
    repository.set_agent_active(agent_id, turn_on)
    flash(f"Chat for {agent['hotel_name']} is now {'on' if turn_on else 'off'}.", "success")
    return redirect(url_for("admin.hotels"))


def _get_agent_or_404(agent_id: int) -> sqlite3.Row:
    agent = repository.get_agent(agent_id)
    if agent is None:
        abort(404, "This hotel does not exist.")
    return agent

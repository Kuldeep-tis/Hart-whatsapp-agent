"""HTML pages."""

from flask import Blueprint, abort, current_app, render_template, request, send_from_directory

from database import repository

pages_bp = Blueprint("pages", __name__)


@pages_bp.get("/")
def index():
    """The hotel page with the chat widget. ?agent=<id> picks the hotel; default is the first one."""
    agents = repository.list_active_agents()
    if not agents:
        abort(404, "No hotel is set up yet. An admin can add one at /admin/.")

    selected_id = request.args.get("agent", type=int)
    agent = next((a for a in agents if a["id"] == selected_id), agents[0])
    return render_template("index.html", agent=agent, agents=agents)


@pages_bp.get("/favicon.ico")
def favicon():
    """Some browsers and tools ask for /favicon.ico without reading the page's <link rel="icon">."""
    return send_from_directory(current_app.static_folder, "favicon.ico", max_age=86400)

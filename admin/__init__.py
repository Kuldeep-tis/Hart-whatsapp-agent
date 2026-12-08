"""Admin panel at /admin/: log in, then add and edit hotels with their knowledge base.

Everything for the admin panel lives in this folder:
    auth.py        login (ADMIN_ID / ADMIN_PASSWORD from .env) and form protection
    forms.py       admin forms: check and clean what the admin typed
    routes.py      login and hotel pages
    room_routes.py a hotel's rooms: room types, prices and availability for dates
    templates/     admin HTML pages
    static/        admin CSS
"""

from flask import Flask

from admin.room_routes import rooms_bp
from admin.routes import admin_bp
from core.rate_limiter import RateLimiter

# /admin/hotels/<id>/rooms/... : nested, so it shares the admin login check and form protection.
admin_bp.register_blueprint(rooms_bp)


def init_app(app: Flask) -> None:
    # At most 10 login attempts per IP every 5 minutes (slows down password guessing).
    app.extensions["admin_login_limiter"] = RateLimiter(max_requests=10, window_seconds=300)
    app.register_blueprint(admin_bp)

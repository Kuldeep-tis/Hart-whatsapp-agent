"""Admin panel at /admin/: log in, then add and edit hotels with their knowledge base.

Everything for the admin panel lives in this folder:
    auth.py        login (ADMIN_ID / ADMIN_PASSWORD from .env) and form protection
    forms.py       the hotel form: checks and cleans what the admin typed
    routes.py      the admin pages
    templates/     admin HTML pages
    static/        admin CSS
"""

from flask import Flask

from admin.routes import admin_bp
from core.rate_limiter import RateLimiter


def init_app(app: Flask) -> None:
    # At most 10 login attempts per IP every 5 minutes (slows down password guessing).
    app.extensions["admin_login_limiter"] = RateLimiter(max_requests=10, window_seconds=300)
    app.register_blueprint(admin_bp)

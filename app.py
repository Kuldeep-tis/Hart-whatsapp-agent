"""HART WhatsApp Agent: a hotel customer-support chat agent powered by Gemini.

Run:  flask run --debug     ->  http://127.0.0.1:5010  (admin panel: /admin/)
"""

import logging

from flask import Flask, Response, jsonify, render_template, request
from werkzeug.exceptions import HTTPException
from werkzeug.middleware.proxy_fix import ProxyFix
from werkzeug.routing import IntegerConverter

import admin
from config import Config
from core.gemini_client import GeminiClient
from core.rate_limiter import RateLimiter
from database import connection, repository
from routes.api import api_bp
from routes.pages import pages_bp


class IdConverter(IntegerConverter):
    """<id:name> in a URL: a database id. A number too big for SQLite gives a 404, not a crash."""

    def __init__(self, url_map):
        super().__init__(url_map, min=1, max=repository.MAX_ID)


def create_app(config_overrides: dict | None = None) -> Flask:
    app = Flask(__name__)
    app.config.from_object(Config)
    if config_overrides:
        app.config.update(config_overrides)

    _configure_logging(app.config["LOG_LEVEL"])
    _check_settings(app)
    if app.config["TRUST_PROXY"]:
        # Behind nginx / a load balancer: use X-Forwarded-* for the real client IP and https.
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)

    connection.init_app(app)
    app.extensions["gemini"] = _create_gemini_client(app)
    app.extensions["rate_limiter"] = RateLimiter(app.config["CHAT_RATE_LIMIT_PER_MINUTE"], window_seconds=60)

    app.url_map.converters["id"] = IdConverter
    app.register_blueprint(pages_bp)
    app.register_blueprint(api_bp)
    admin.init_app(app)
    _register_error_handlers(app)
    app.after_request(_add_security_headers)
    return app


def _configure_logging(level: str) -> None:
    logging.basicConfig(level=level, format="%(asctime)s %(levelname)s [%(name)s] %(message)s")
    for noisy in ("httpx", "httpx2", "google_genai"):     # they log every Gemini call at INFO
        logging.getLogger(noisy).setLevel(logging.WARNING)


def _check_settings(app: Flask) -> None:
    """Stop with a clear message in production; warn in development."""
    cfg = app.config
    problems = []
    if not cfg["SECRET_KEY"]:
        problems.append("SECRET_KEY is not set.")
    if not cfg["GEMINI_API_KEY"]:
        problems.append("GEMINI_API_KEY is not set.")
    if not (cfg["ADMIN_ID"] and cfg["ADMIN_PASSWORD"]):
        problems.append("ADMIN_ID / ADMIN_PASSWORD are not set, so nobody can log in to /admin/.")

    if problems and cfg["IS_PRODUCTION"]:
        raise RuntimeError("Fix these settings in .env: " + " ".join(problems))
    for problem in problems:
        app.logger.warning(problem)


def _create_gemini_client(app: Flask) -> GeminiClient | None:
    cfg = app.config
    if not cfg["GEMINI_API_KEY"]:
        return None   # chats answer "not available" until the key is added
    return GeminiClient(
        api_key=cfg["GEMINI_API_KEY"],
        models=[cfg["GEMINI_MODEL"], *cfg["GEMINI_FALLBACK_MODELS"]],
        timeout_seconds=cfg["GEMINI_TIMEOUT_SECONDS"],
        temperature=cfg["GEMINI_TEMPERATURE"],
        max_output_tokens=cfg["GEMINI_MAX_OUTPUT_TOKENS"],
    )


def _register_error_handlers(app: Flask) -> None:
    """JSON errors for /api/*, a friendly page for everything else. Never a raw traceback."""

    def is_api_request() -> bool:
        return request.path == "/api" or request.path.startswith("/api/")

    @app.errorhandler(HTTPException)
    def http_error(exc: HTTPException):
        if is_api_request():
            return jsonify(error=exc.description), exc.code
        return render_template("error.html", code=exc.code, message=exc.description), exc.code

    @app.errorhandler(Exception)
    def unexpected_error(exc: Exception):
        app.logger.exception("Unhandled error on %s %s", request.method, request.path)
        message = "Something went wrong. Please try again."
        if is_api_request():
            return jsonify(error=message), 500
        return render_template("error.html", code=500, message=message), 500


def _add_security_headers(response: Response) -> Response:
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
    response.headers.setdefault("Referrer-Policy", "same-origin")
    # Only our own script files may run: no inline scripts or handlers, even if some HTML slips through.
    response.headers.setdefault(
        "Content-Security-Policy", "script-src 'self'; object-src 'none'; base-uri 'self'; frame-ancestors 'self'"
    )
    return response


if __name__ == "__main__":
    create_app().run(port=5010, debug=not Config.IS_PRODUCTION)

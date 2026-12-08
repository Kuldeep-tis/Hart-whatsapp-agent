"""HART WhatsApp Agent: a hotel customer-support chat agent powered by Gemini.

Development:  flask --app app run --debug      ->  http://127.0.0.1:5000
Production:   gunicorn -c gunicorn.conf.py
"""

import logging

from flask import Flask, Response, jsonify, render_template, request
from werkzeug.exceptions import HTTPException
from werkzeug.middleware.proxy_fix import ProxyFix

from config import Config
from core.gemini_client import GeminiClient
from core.rate_limiter import RateLimiter
from database import connection
from routes.api import api_bp
from routes.pages import pages_bp


def create_app(config_overrides: dict | None = None) -> Flask:
    app = Flask(__name__)
    app.config.from_object(Config)
    if config_overrides:
        app.config.update(config_overrides)

    _configure_logging(app.config["LOG_LEVEL"])
    if app.config["TRUST_PROXY"]:
        # Behind nginx / a load balancer: use X-Forwarded-* for the real client IP and https.
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)

    connection.init_app(app)
    app.extensions["gemini"] = _create_gemini_client(app)
    app.extensions["rate_limiter"] = RateLimiter(app.config["CHAT_RATE_LIMIT_PER_MINUTE"], window_seconds=60)

    app.register_blueprint(pages_bp)
    app.register_blueprint(api_bp)
    _register_error_handlers(app)
    app.after_request(_add_security_headers)
    return app


def _configure_logging(level: str) -> None:
    logging.basicConfig(level=level, format="%(asctime)s %(levelname)s [%(name)s] %(message)s")
    for noisy in ("httpx", "httpx2", "google_genai"):     # they log every Gemini call at INFO
        logging.getLogger(noisy).setLevel(logging.WARNING)


def _create_gemini_client(app: Flask) -> GeminiClient | None:
    cfg = app.config
    if not cfg["GEMINI_API_KEY"]:
        if cfg["IS_PRODUCTION"]:
            raise RuntimeError("GEMINI_API_KEY is not set. Add it to the .env file.")
        app.logger.warning("GEMINI_API_KEY is not set: chats will fail until you add it to .env.")
        return None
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
        return request.path.startswith("/api/")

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
    return response


if __name__ == "__main__":
    create_app().run(debug=not Config.IS_PRODUCTION)

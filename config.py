"""All app settings, read once from the environment (.env file). See .env.example."""

import os
import secrets
from datetime import timedelta
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent

load_dotenv(BASE_DIR / ".env")


def _env_list(name: str, default: str = "") -> list[str]:
    """Read a comma-separated env var as a clean list: "a, b,,c" -> ["a", "b", "c"]."""
    return [item.strip() for item in os.environ.get(name, default).split(",") if item.strip()]


def _env_int(name: str, default: int) -> int:
    return int(os.environ.get(name, default))


class Config:
    # --- App ---
    APP_ENV = os.environ.get("APP_ENV", "development").lower()
    IS_PRODUCTION = APP_ENV == "production"
    LOG_LEVEL = os.environ.get("LOG_LEVEL", "INFO").upper()
    TRUST_PROXY = os.environ.get("TRUST_PROXY", "0") == "1"   # 1 when behind nginx / a load balancer
    MAX_CONTENT_LENGTH = 512 * 1024                           # largest request body (knowledge bases)

    # --- Admin login ---
    ADMIN_ID = os.environ.get("ADMIN_ID", "").strip()
    ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "")
    # Signs the login cookie. Required in production; in development a random key is used
    # when it is missing (admins are then logged out on every restart).
    SECRET_KEY = os.environ.get("SECRET_KEY") or (None if IS_PRODUCTION else secrets.token_hex(32))
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = IS_PRODUCTION                     # login cookie only over https in production
    PERMANENT_SESSION_LIFETIME = timedelta(hours=8)

    # --- Database (SQLite) ---
    DATABASE_PATH = os.environ.get("DATABASE_PATH", str(BASE_DIR / "instance" / "hart_whatsapp.db"))

    # --- Gemini ---
    GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "").strip()
    GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "gemini-3.5-flash-lite")
    # Tried in this order when the model before fails (busy, out of quota, retired, timeout ...).
    GEMINI_FALLBACK_MODELS = _env_list(
        "GEMINI_FALLBACK_MODELS", "gemini-3.1-flash-lite,gemini-flash-lite-latest,gemini-3-flash-preview"
    )
    GEMINI_TIMEOUT_SECONDS = _env_int("GEMINI_TIMEOUT_SECONDS", 20)
    GEMINI_TEMPERATURE = float(os.environ.get("GEMINI_TEMPERATURE", "0.3"))
    GEMINI_MAX_OUTPUT_TOKENS = _env_int("GEMINI_MAX_OUTPUT_TOKENS", 1024)

    # --- Chat ---
    CHAT_HISTORY_LIMIT = _env_int("CHAT_HISTORY_LIMIT", 20)          # past messages sent to the model
    CHAT_MAX_MESSAGE_CHARS = _env_int("CHAT_MAX_MESSAGE_CHARS", 2000)
    CHAT_RATE_LIMIT_PER_MINUTE = _env_int("CHAT_RATE_LIMIT_PER_MINUTE", 20)  # per IP, per server process

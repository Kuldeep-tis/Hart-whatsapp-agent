"""Gunicorn settings for production. Start with:  gunicorn -c gunicorn.conf.py"""

import os

wsgi_app = "app:create_app()"
bind = os.environ.get("BIND", "0.0.0.0:8000")

# A chat request spends almost all its time waiting for Gemini, so threads are cheap and
# effective: 2 workers x 8 threads = 16 chats answered at the same time.
workers = int(os.environ.get("WEB_WORKERS", "2"))
threads = int(os.environ.get("WEB_THREADS", "8"))

# One reply may try several models (GEMINI_TIMEOUT_SECONDS each), so allow enough time.
timeout = int(os.environ.get("WEB_TIMEOUT", "120"))
graceful_timeout = 30

accesslog = "-"
errorlog = "-"

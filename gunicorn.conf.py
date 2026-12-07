"""
Gunicorn production configuration.
"""

import multiprocessing
import os

# Bind
bind = "0.0.0.0:8000"

# Workers — 2× CPU cores + 1 (capped for container limits)
workers = min(int(os.getenv("WEB_CONCURRENCY", (2 * multiprocessing.cpu_count()) + 1)), 4)

# Threads per worker (helps with I/O-bound OpenAI calls)
threads = 2

# Timeout — long enough for multi-tool-call rounds
timeout = 120
graceful_timeout = 30

# Keep-alive
keepalive = 5

# Logging
accesslog = "-"
access_log_format = "%(m)s %(s)s %(L)s"
errorlog = "-"
loglevel = os.getenv("LOG_LEVEL", "info")

# Security
limit_request_line = 8190
limit_request_fields = 100
limit_request_field_size = 8190

# Preload app for faster worker startups
preload_app = True

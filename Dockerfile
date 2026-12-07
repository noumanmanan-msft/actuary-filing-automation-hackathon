# ── Production Dockerfile ──────────────────────────────────────────
FROM python:3.12-slim AS base

# Security: run as non-root
RUN groupadd -r appuser && useradd -r -g appuser -d /app -s /sbin/nologin appuser

WORKDIR /app

# Install dependencies first (layer cache)
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy application code
COPY app.py config.py foundry_service.py data_tools.py tool_definitions.py telemetry.py security.py gunicorn.conf.py ./
COPY templates/ ./templates/

# Own the app dir
RUN chown -R appuser:appuser /app

USER appuser

# Health check for container orchestrator
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/health')" || exit 1

EXPOSE 8000

# Run with gunicorn for production
CMD ["gunicorn", \
     "--config", "gunicorn.conf.py", \
     "app:app"]

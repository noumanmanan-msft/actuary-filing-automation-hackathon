"""
Actuary Filing Automation – Flask Web Application (Production-Ready)
"""

import logging
import time
from collections import defaultdict

from flask import Flask, render_template, request, jsonify, session, g
from config import Config
from foundry_service import chat
from telemetry import configure_telemetry, track_chat_interaction, track_chat_error

# ── Logging ──────────────────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger("app")

# ── App Factory ──────────────────────────────────────────────────────
app = Flask(__name__)
app.config.from_object(Config)

# ── OpenTelemetry + Azure Application Insights ──────────────────────
configure_telemetry(app, Config.APPLICATIONINSIGHTS_CONNECTION_STRING)

# ── In-memory rate limiter (per-IP, per-minute) ─────────────────────
_rate_store: dict[str, list[float]] = defaultdict(list)


def _is_rate_limited(ip: str) -> bool:
    now = time.time()
    window = 60.0
    _rate_store[ip] = [t for t in _rate_store[ip] if now - t < window]
    if len(_rate_store[ip]) >= Config.RATE_LIMIT_PER_MINUTE:
        return True
    _rate_store[ip].append(now)
    return False


# ── Security Headers (every response) ───────────────────────────────
@app.after_request
def add_security_headers(response):
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["X-XSS-Protection"] = "1; mode=block"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    if not Config.DEBUG:
        response.headers["Strict-Transport-Security"] = (
            "max-age=31536000; includeSubDomains"
        )
    return response


# ── Request timing ───────────────────────────────────────────────────
@app.before_request
def start_timer():
    g.start_time = time.time()


@app.after_request
def log_request(response):
    duration = time.time() - getattr(g, "start_time", time.time())
    logger.info(
        "%s %s %s %.3fs",
        request.method,
        request.path,
        response.status_code,
        duration,
    )
    return response


# ── Health & Readiness ───────────────────────────────────────────────
@app.route("/health")
def health():
    """Liveness probe — is the process running?"""
    return jsonify({"status": "healthy"}), 200


@app.route("/ready")
def ready():
    """Readiness probe — can we serve traffic?"""
    issues = []
    if not Config.AZURE_OPENAI_ENDPOINT:
        issues.append("AZURE_OPENAI_ENDPOINT not set")
    if not Config.AZURE_OPENAI_API_KEY:
        issues.append("AZURE_OPENAI_API_KEY not set")
    if issues:
        return jsonify({"status": "not_ready", "issues": issues}), 503
    return jsonify({"status": "ready"}), 200


# ── Main Routes ──────────────────────────────────────────────────────
@app.route("/")
def index():
    """Render the main chat interface."""
    session.pop("history", None)
    return render_template("index.html")


@app.route("/chat", methods=["POST"])
def chat_endpoint():
    """
    Accept a user prompt via JSON POST, send it to Azure OpenAI,
    and return the assistant's response.
    """
    # Rate limiting
    client_ip = request.headers.get("X-Forwarded-For", request.remote_addr)
    if _is_rate_limited(client_ip):
        logger.warning("Rate limit exceeded for %s", client_ip)
        return jsonify({"error": "Rate limit exceeded. Please wait a moment."}), 429

    data = request.get_json(silent=True) or {}
    user_message = data.get("message", "").strip()

    if not user_message:
        return jsonify({"error": "Message cannot be empty."}), 400

    if len(user_message) > 10_000:
        return jsonify({"error": "Message too long (max 10,000 characters)."}), 400

    # Retrieve conversation history from session
    history: list[dict] = session.get("history", [])

    # Call Azure OpenAI
    t0 = time.time()
    try:
        reply = chat(user_message, history)
    except Exception as exc:
        track_chat_error(user_message, str(exc), client_ip)
        logger.exception("Chat call failed")
        return jsonify({"error": "AI service error. Please try again."}), 502
    duration = time.time() - t0

    # Track the interaction in Application Insights
    track_chat_interaction(user_message, reply, duration, client_ip)

    # Update session history (keep last 20 exchanges to limit token usage)
    history.append({"role": "user", "content": user_message})
    history.append({"role": "assistant", "content": reply})
    session["history"] = history[-40:]  # 20 pairs

    return jsonify({"reply": reply})


@app.route("/reset", methods=["POST"])
def reset():
    """Clear conversation history."""
    session.pop("history", None)
    return jsonify({"status": "ok"})


# ── Error Handlers ───────────────────────────────────────────────────
@app.errorhandler(404)
def not_found(e):
    return jsonify({"error": "Not found"}), 404


@app.errorhandler(500)
def internal_error(e):
    logger.exception("Unhandled server error")
    return jsonify({"error": "Internal server error"}), 500


@app.errorhandler(429)
def too_many_requests(e):
    return jsonify({"error": "Too many requests"}), 429


# ── Dev Server ───────────────────────────────────────────────────────
if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=True)

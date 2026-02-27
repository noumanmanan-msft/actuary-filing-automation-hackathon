"""
Actuary Filing Automation – Flask Web Application
"""

from flask import Flask, render_template, request, jsonify, session
from config import Config
from foundry_service import chat

app = Flask(__name__)
app.config.from_object(Config)


@app.route("/")
def index():
    """Render the main chat interface."""
    # Reset conversation on page load
    session.pop("history", None)
    return render_template("index.html")


@app.route("/chat", methods=["POST"])
def chat_endpoint():
    """
    Accept a user prompt via JSON POST, send it to Azure AI Foundry,
    and return the assistant's response.
    """
    data = request.get_json(silent=True) or {}
    user_message = data.get("message", "").strip()

    if not user_message:
        return jsonify({"error": "Message cannot be empty."}), 400

    # Retrieve conversation history from session
    history: list[dict] = session.get("history", [])

    # Call Foundry
    reply = chat(user_message, history)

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


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=True)

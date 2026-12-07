import os
import secrets

from dotenv import load_dotenv

load_dotenv()


class Config:
    """Application configuration loaded from environment variables."""

    # Flask
    ENV = os.getenv("FLASK_ENV", "production")
    DEBUG = ENV == "development" and os.getenv("FLASK_DEBUG") == "1"
    SECRET_KEY = os.getenv("FLASK_SECRET_KEY") or (
        secrets.token_urlsafe(32) if ENV == "development" else ""
    )
    SESSION_COOKIE_SECURE = ENV != "development"
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"

    # Azure OpenAI settings
    AZURE_OPENAI_ENDPOINT = os.getenv("AZURE_OPENAI_ENDPOINT", "")
    AZURE_OPENAI_API_KEY = os.getenv("AZURE_OPENAI_API_KEY", "")
    AZURE_OPENAI_MODEL = os.getenv("AZURE_OPENAI_MODEL", "gpt-5.2-chat")
    AZURE_OPENAI_API_VERSION = os.getenv("AZURE_OPENAI_API_VERSION", "2025-04-01-preview")

    # Tomorrow.io (free tier: 500 calls/day)
    TOMORROW_IO_API_KEY = os.getenv("TOMORROW_IO_API_KEY", "")

    # Rate limiting
    RATE_LIMIT_PER_MINUTE = int(os.getenv("RATE_LIMIT_PER_MINUTE", "20"))

    # Application Insights — OpenTelemetry export
    APPLICATIONINSIGHTS_CONNECTION_STRING = os.getenv(
        "APPLICATIONINSIGHTS_CONNECTION_STRING",
        "",
    )

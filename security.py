"""Redaction at application output and logging boundaries."""

import logging
import re
from urllib.parse import parse_qsl, quote, quote_plus, urlencode, urlsplit, urlunsplit

from config import Config

_SENSITIVE_KEY = re.compile(
    r"(?i)(api.?key|authorization|password|secret|token|credential|"
    r"connection.?string|instrumentation.?key|subscription.?key|access.?key|"
    r"cookie|^sig$|^signature$|^key$|^code$|^sas$)"
)
_URL = re.compile(r"https?://[^\s<>\"']+")


def sanitize_url(url: str) -> str:
    """Omit credentials, query strings and fragments from display URLs."""
    try:
        parts = urlsplit(url)
        hostname = parts.hostname or ""
        if ":" in hostname:
            hostname = f"[{hostname}]"
        port = f":{parts.port}" if parts.port else ""
        return urlunsplit((parts.scheme, hostname + port, parts.path, "", ""))
    except ValueError:
        return "[invalid URL]"


def redact_text(
    text: str, extra_secrets: tuple[str, ...] = (), *, preserve_public_queries: bool = False
) -> str:
    secrets = (
        Config.AZURE_OPENAI_API_KEY,
        Config.TOMORROW_IO_API_KEY,
        Config.SECRET_KEY,
        Config.APPLICATIONINSIGHTS_CONNECTION_STRING,
        *extra_secrets,
    )
    encoded_secrets = {
        encoded for secret in secrets if secret
        for encoded in (secret, quote(secret, safe=""), quote_plus(secret))
    }
    for secret in sorted(encoded_secrets, key=len, reverse=True):
        text = text.replace(secret, "[REDACTED]")
    def scrub_url(match: re.Match[str]) -> str:
        url = match.group()
        safe = urlsplit(sanitize_url(url))
        if not preserve_public_queries:
            return urlunsplit(safe)
        try:
            query = [
                (key, "[REDACTED]" if _SENSITIVE_KEY.search(key) else value)
                for key, value in parse_qsl(urlsplit(url).query, keep_blank_values=True)
            ]
            return urlunsplit((safe.scheme, safe.netloc, safe.path, urlencode(query), ""))
        except ValueError:
            return "[invalid URL]"

    text = _URL.sub(scrub_url, text)
    text = re.sub(r"(?i)\b(Bearer|Basic)\s+\S+", r"\1 [REDACTED]", text)
    return re.sub(
        r"""(?ix)(['"]?\b(?:api.?key|token|secret|password|authorization|sig|
        cookie|subscription.?key|connection.?string)['"]?\s*[:=]\s*)
        (?:"[^"]*"|'[^']*'|[^\s,;&#]+)""",
        r"\1[REDACTED]",
        text,
    )


def redact_data(value: object, extra_secrets: tuple[str, ...] = ()) -> object:
    if isinstance(value, dict):
        return {
            key: "[REDACTED]" if _SENSITIVE_KEY.search(str(key))
            else redact_data(item, extra_secrets)
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [redact_data(item, extra_secrets) for item in value]
    if isinstance(value, str):
        return redact_text(value, extra_secrets)
    return value


def credential_values(value: object) -> tuple[str, ...]:
    values = []
    if isinstance(value, dict):
        for key, item in value.items():
            if _SENSITIVE_KEY.search(str(key)) and isinstance(item, str):
                values.append(item)
                if item.lower().startswith(("bearer ", "basic ")):
                    values.append(item.split(" ", 1)[1])
            else:
                values.extend(credential_values(item))
    elif isinstance(value, (list, tuple)):
        for item in value:
            values.extend(credential_values(item))
    return tuple(filter(None, values))


def url_credentials(url: str) -> tuple[str, ...]:
    return credential_values(dict(parse_qsl(urlsplit(url).query)))


class RedactingLogFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        message = record.getMessage()
        if record.exc_info:
            message += "\n" + logging.Formatter().formatException(record.exc_info)
        record.msg = redact_text(message)
        record.args = ()
        record.exc_info = None
        record.exc_text = None
        return True

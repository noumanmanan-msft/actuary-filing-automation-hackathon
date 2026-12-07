"""
Actuary Filing Automation – OpenTelemetry / Azure Application Insights

Sets up tracing, metrics, and logging via OpenTelemetry and exports
everything to Application Insights using the Azure Monitor exporter.
Also exposes helpers to record custom events for user ↔ AI interactions.
"""

import logging

from azure.monitor.opentelemetry.exporter import (
    AzureMonitorMetricExporter,
    AzureMonitorTraceExporter,
)
from flask import request
from opentelemetry import metrics, trace
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import PeriodicExportingMetricReader
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor

logger = logging.getLogger(__name__)

# Module-level handles (initialised in configure_telemetry)
_tracer: trace.Tracer | None = None
_chat_counter = None
_token_counter = None


def configure_telemetry(app, connection_string: str) -> None:
    """
    Wire up OpenTelemetry with Azure Monitor exporters and instrument
    safe metadata-only application events. Automatic HTTP instrumentation
    is deliberately excluded: it captures URLs, exceptions and client details.
    """
    global _tracer, _chat_counter, _token_counter

    if not connection_string:
        logger.warning("No Application Insights connection string — telemetry disabled")
        return

    resource = Resource({"service.name": "actuary-filing-automation"})

    # ── Tracing ──────────────────────────────────────────────────────
    trace_exporter = AzureMonitorTraceExporter(connection_string=connection_string)
    tracer_provider = TracerProvider(resource=resource)
    tracer_provider.add_span_processor(BatchSpanProcessor(trace_exporter))
    trace.set_tracer_provider(tracer_provider)
    _tracer = trace.get_tracer(__name__)

    # ── Metrics ──────────────────────────────────────────────────────
    metric_exporter = AzureMonitorMetricExporter(connection_string=connection_string)
    metric_reader = PeriodicExportingMetricReader(
        metric_exporter, export_interval_millis=60_000
    )
    meter_provider = MeterProvider(resource=resource, metric_readers=[metric_reader])
    metrics.set_meter_provider(meter_provider)
    meter = metrics.get_meter(__name__)

    _chat_counter = meter.create_counter(
        name="chat.interactions",
        description="Count of user ↔ AI chat interactions",
        unit="1",
    )
    _token_counter = meter.create_counter(
        name="chat.response_chars",
        description="Total characters in AI responses (proxy for token usage)",
        unit="characters",
    )

    @app.after_request
    def track_request(response):
        if _tracer is not None:
            with _tracer.start_as_current_span(
                "http.request", record_exception=False, set_status_on_exception=False
            ) as span:
                method = request.method if request.method in {
                    "GET", "POST", "PUT", "DELETE", "PATCH", "HEAD", "OPTIONS"
                } else "OTHER"
                span.set_attribute("http.request.method", method)
                span.set_attribute("http.response.status_code", response.status_code)
        return response

    logger.info("OpenTelemetry + Azure Monitor telemetry configured")


# ── Custom event helpers ─────────────────────────────────────────────

def track_chat_interaction(
    user_message: str,
    ai_reply: str,
    duration_s: float,
    client_ip: str = "",
) -> None:
    """
    Record a user ↔ AI interaction as a custom OTel span with attributes,
    and bump the chat + token counters.
    """
    if _tracer is None:
        return

    with _tracer.start_as_current_span("chat.interaction") as span:
        span.set_attribute("chat.user_message_length", len(user_message))
        span.set_attribute("chat.ai_reply_length", len(ai_reply))
        span.set_attribute("chat.duration_s", round(duration_s, 3))

    if _chat_counter:
        _chat_counter.add(1, {"interaction.type": "chat"})
    if _token_counter:
        _token_counter.add(len(ai_reply), {"interaction.type": "chat"})


def track_chat_error(user_message: str, error: str, client_ip: str = "") -> None:
    """Record a failed chat interaction."""
    if _tracer is None:
        return

    with _tracer.start_as_current_span("chat.error") as span:
        span.set_attribute("chat.user_message_length", len(user_message))
        span.set_status(trace.StatusCode.ERROR)

    if _chat_counter:
        _chat_counter.add(1, {"interaction.type": "chat_error"})

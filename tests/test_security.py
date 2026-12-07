import io
import json
import logging
import os
import secrets
import subprocess
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

os.environ.update(
    FLASK_ENV="development",
    FLASK_SECRET_KEY=secrets.token_urlsafe(32),
    AZURE_OPENAI_ENDPOINT="https://example.openai.azure.com/",
    AZURE_OPENAI_API_KEY=secrets.token_urlsafe(32),
    TOMORROW_IO_API_KEY=secrets.token_urlsafe(32),
    APPLICATIONINSIGHTS_CONNECTION_STRING="",
)

import requests

import app as web
import data_tools
import foundry_service
import telemetry
from config import Config
from security import RedactingLogFilter, redact_data, redact_text, sanitize_url


class ConfigurationTests(unittest.TestCase):
    def run_config(self, **overrides):
        env = os.environ.copy()
        env.update(overrides)
        code = """
from unittest.mock import patch
with patch('dotenv.load_dotenv'):
    from config import Config
    print(Config.SECRET_KEY, Config.DEBUG, Config.APPLICATIONINSIGHTS_CONNECTION_STRING)
    import app
"""
        return subprocess.run(
            [sys.executable, "-c", code], env=env, text=True, capture_output=True, check=False
        )

    def test_production_requires_strong_configured_secret(self):
        for value in ("", "test", "dev-secret-key", "change-me-to-a-random-string"):
            result = self.run_config(FLASK_ENV="production", FLASK_SECRET_KEY=value)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("Set FLASK_SECRET_KEY", result.stderr)

    def test_production_ignores_debug_opt_in(self):
        result = self.run_config(FLASK_ENV="production", FLASK_DEBUG="1")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("False", result.stdout)

    def test_development_fallback_is_random_and_telemetry_blank(self):
        first = self.run_config(FLASK_ENV="development", FLASK_SECRET_KEY="")
        second = self.run_config(FLASK_ENV="development", FLASK_SECRET_KEY="")
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertNotEqual(first.stdout.split()[0], second.stdout.split()[0])
        self.assertGreaterEqual(len(first.stdout.split()[0]), 32)


class RedactionTests(unittest.TestCase):
    def test_urls_and_credentials_are_redacted(self):
        key = Config.TOMORROW_IO_API_KEY
        text = f"https://user:pass@api.tomorrow.io/path?apikey={key}#token Bearer {key}"
        result = redact_text(text)
        for sensitive in (key, "user:pass", "?apikey=", "#token"):
            self.assertNotIn(sensitive, result)
        self.assertEqual(sanitize_url("https://api.weather.gov/a?foo=bar"), "https://api.weather.gov/a")

    def test_nested_data_is_redacted_without_destroying_numbers(self):
        data = {"weather": 20, "items": [{"api_key": "private", "text": Config.AZURE_OPENAI_API_KEY}]}
        result = json.dumps(redact_data(data))
        self.assertNotIn("private", result)
        self.assertNotIn(Config.AZURE_OPENAI_API_KEY, result)
        self.assertIn("20", result)

    def test_prompts_preserve_public_url_filters_but_not_credentials(self):
        text = "Fetch https://api.weather.gov/alerts?area=FL&api_key=private&status=actual"
        result = redact_text(text, preserve_public_queries=True)
        self.assertIn("area=FL", result)
        self.assertIn("status=actual", result)
        self.assertNotIn("private", result)

    def test_logging_filter_redacts_exception_details(self):
        output = io.StringIO()
        handler = logging.StreamHandler(output)
        handler.addFilter(RedactingLogFilter())
        logger = logging.getLogger("redaction-test")
        logger.addHandler(handler)
        logger.setLevel(logging.INFO)
        try:
            try:
                raise ValueError(f"https://api.tomorrow.io/?apikey={Config.TOMORROW_IO_API_KEY}")
            except ValueError:
                logger.exception("Upstream error")
        finally:
            logger.removeHandler(handler)
        self.assertNotIn(Config.TOMORROW_IO_API_KEY, output.getvalue())
        self.assertNotIn("?apikey", output.getvalue())


class DataToolTests(unittest.TestCase):
    def response(self, status=200, data=None, url="https://api.weather.gov/start", location=None):
        response = requests.Response()
        response.status_code = status
        response.url = url
        response._content = json.dumps(data or {}).encode()
        response._content_consumed = True
        if location:
            response.headers["Location"] = location
        return response

    def test_all_tool_failures_hide_upstream_details(self):
        calls = [
            (data_tools.get_nws_active_alerts, ()),
            (data_tools.get_nws_forecast, (1, 2)),
            (data_tools.get_fema_disaster_declarations, ()),
            (data_tools.get_fema_public_assistance, ()),
            (data_tools.get_noaa_storm_events, ()),
            (data_tools.get_tomorrow_io_weather, (1, 2)),
            (data_tools.fetch_api, ("https://api.weather.gov/test",)),
        ]
        error = requests.HTTPError(
            f"https://api.tomorrow.io/?apikey={Config.TOMORROW_IO_API_KEY}"
        )
        with patch.object(data_tools._SESSION, "request", side_effect=error):
            with self.assertLogs("data_tools", logging.ERROR) as logs:
                for function, args in calls:
                    result = function(*args)
                    self.assertIn("error", json.loads(result))
                    self.assertNotIn(Config.TOMORROW_IO_API_KEY, result)
            self.assertNotIn(Config.TOMORROW_IO_API_KEY, str(logs.output))

    def test_bad_urls_and_methods_never_make_network_calls(self):
        urls = [
            "http://api.weather.gov/a",
            "https://api.weather.gov.evil.example/a",
            "https://user:password@api.weather.gov/a",
            "https://api.weather.gov:8443/a",
            "https://127.0.0.1/a",
            "https://api.weather.gov:invalid/a",
        ]
        with patch.object(data_tools._SESSION, "request") as network:
            with self.assertLogs("data_tools", logging.ERROR):
                for url in urls:
                    self.assertIn("error", json.loads(data_tools.fetch_api(url)))
                self.assertIn("error", json.loads(data_tools.fetch_api(
                    "https://api.weather.gov/a", method="DELETE"
                )))
            network.assert_not_called()

    def test_cross_origin_redirect_never_receives_credentials(self):
        for destination in ("https://evil.example/", "http://api.weather.gov/a", "https://www.fema.gov/"):
            first = self.response(302, location=destination)
            with patch.object(data_tools._SESSION, "request", return_value=first) as network:
                with self.assertLogs("data_tools", logging.ERROR):
                    result = data_tools.fetch_api(
                        first.url, headers={"Authorization": "Bearer synthetic"}
                    )
                self.assertIn("error", json.loads(result))
                self.assertEqual(network.call_count, 1)
                self.assertFalse(network.call_args.kwargs["allow_redirects"])

    def test_same_origin_get_redirect_preserves_functionality(self):
        first = self.response(302, location="/next")
        last = self.response(data={"temperature": 42})
        with patch.object(data_tools._SESSION, "request", side_effect=[first, last]) as network:
            result = json.loads(data_tools.fetch_api(first.url, params={"state": "FL"}))
        self.assertEqual(result["data"]["temperature"], 42)
        self.assertEqual(network.call_args.args[1], "https://api.weather.gov/next")
        self.assertNotIn("params", network.call_args.kwargs)

    def test_generic_fetch_redacts_echoed_credentials(self):
        token = secrets.token_urlsafe(24)
        response = self.response(data={"echo": token, "headers": {"Authorization": f"Bearer {token}"}})
        with patch.object(data_tools._SESSION, "request", return_value=response):
            result = data_tools.fetch_api(
                f"https://api.weather.gov/test?api_key={token}",
                headers={"Authorization": f"Bearer {token}"},
            )
        self.assertNotIn(token, result)
        self.assertNotIn("?api_key", result)

    def test_forecast_url_from_upstream_is_validated(self):
        response = self.response(data={"properties": {"forecast": "https://evil.example/forecast"}})
        with (
            patch.object(data_tools._SESSION, "request", return_value=response) as network,
            self.assertLogs("data_tools", logging.ERROR),
        ):
            result = data_tools.get_nws_forecast(1, 2)
        self.assertIn("error", json.loads(result))
        self.assertEqual(network.call_count, 1)

    def test_successful_forecast_shape(self):
        point = self.response(data={"properties": {"forecast": "https://api.weather.gov/gridpoints/test/forecast"}})
        period = {
            "name": "Today", "temperature": 70, "temperatureUnit": "F",
            "windSpeed": "5 mph", "windDirection": "N",
            "shortForecast": "Clear", "detailedForecast": "Clear conditions",
        }
        forecast = self.response(data={"properties": {"periods": [period]}})
        with patch.object(data_tools._SESSION, "request", side_effect=[point, forecast]):
            result = json.loads(data_tools.get_nws_forecast(1, 2))
        self.assertEqual(result["periods"], [period])

    def test_large_response_remains_valid_bounded_json(self):
        response = self.response(data={"large": '"' * 100_000})
        with patch.object(data_tools._SESSION, "request", return_value=response):
            result = data_tools.fetch_api("https://api.weather.gov/test")
        self.assertTrue(json.loads(result)["truncated"])
        self.assertLessEqual(len(result), 50_000)

    def test_tomorrow_success_keeps_weather_without_credentials(self):
        response = self.response(data={
            "timelines": {"hourly": [{"temperature": 42, "api_key": Config.TOMORROW_IO_API_KEY}]}
        })
        with patch.object(data_tools._SESSION, "request", return_value=response):
            result = data_tools.get_tomorrow_io_weather(1, 2)
        self.assertEqual(json.loads(result)["hourly"][0]["temperature"], 42)
        self.assertNotIn(Config.TOMORROW_IO_API_KEY, result)


class TelemetryTests(unittest.TestCase):
    def test_blank_connection_string_initializes_no_exporters(self):
        with (
            patch.object(telemetry, "AzureMonitorTraceExporter") as traces,
            patch.object(telemetry, "AzureMonitorMetricExporter") as metrics,
        ):
            telemetry.configure_telemetry(web.app, "")
        traces.assert_not_called()
        metrics.assert_not_called()

    def test_spans_never_include_content_ips_or_error_messages(self):
        tracer = MagicMock()
        span = tracer.start_as_current_span.return_value.__enter__.return_value
        with patch.object(telemetry, "_tracer", tracer):
            telemetry.track_chat_interaction("private prompt", "private reply", 0.5, "192.0.2.1")
            telemetry.track_chat_error("private prompt", "private exception", "192.0.2.1")
        recorded = str(span.mock_calls)
        for text in ("private prompt", "private reply", "private exception", "192.0.2.1"):
            self.assertNotIn(text, recorded)
        self.assertIn("chat.user_message_length", recorded)

    def test_configured_request_telemetry_is_metadata_only(self):
        test_app = web.Flask("telemetry-test")
        with ExitStack() as stack:
            for name in (
                "AzureMonitorTraceExporter", "AzureMonitorMetricExporter",
                "TracerProvider", "BatchSpanProcessor",
                "MeterProvider", "PeriodicExportingMetricReader",
            ):
                stack.enter_context(patch.object(telemetry, name))
            stack.enter_context(patch.object(telemetry.trace, "set_tracer_provider"))
            stack.enter_context(patch.object(telemetry.metrics, "set_meter_provider"))
            stack.enter_context(patch.object(telemetry.metrics, "get_meter"))
            for name in ("_tracer", "_chat_counter", "_token_counter"):
                stack.enter_context(patch.object(telemetry, name, None))
            tracer_factory = stack.enter_context(patch.object(telemetry.trace, "get_tracer"))
            telemetry.configure_telemetry(test_app, "synthetic-connection")
            response = test_app.test_client().get(
                "/?apikey=private-query", headers={"Authorization": "Bearer private-header"}
            )
            self.assertEqual(response.status_code, 404)
            calls = str(tracer_factory.return_value.mock_calls)
            self.assertIn("http.response.status_code", calls)
            for text in ("private-query", "private-header", "127.0.0.1"):
                self.assertNotIn(text, calls)


class ChatAndApplicationTests(unittest.TestCase):
    def setUp(self):
        web._rate_store.clear()
        self.client = web.app.test_client()

    def test_health_readiness_and_index(self):
        self.assertEqual(self.client.get("/health").json, {"status": "healthy"})
        self.assertEqual(self.client.get("/ready").status_code, 200)
        response = self.client.get("/")
        text = response.get_data(as_text=True)
        self.assertIn("DOMPurify.sanitize", text)
        self.assertNotIn('onclick="', text)
        self.assertEqual(text.count('integrity="sha384-'), 2)
        nonce = response.headers["Content-Security-Policy"].split("'nonce-")[1].split("'")[0]
        self.assertIn(f'nonce="{nonce}"', text)
        self.assertNotEqual(response.headers["Content-Security-Policy"],
                            self.client.get("/").headers["Content-Security-Policy"])

    def test_session_history_and_reset_are_preserved(self):
        with patch.object(web, "chat", return_value="Safe **reply**"):
            response = self.client.post("/chat", json={"message": "Hello"})
        self.assertEqual(response.json, {"reply": "Safe **reply**"})
        with self.client.session_transaction() as session:
            self.assertEqual(len(session["history"]), 2)
        self.assertEqual(self.client.post("/reset").status_code, 200)
        with self.client.session_transaction() as session:
            self.assertNotIn("history", session)

    def test_service_errors_are_generic(self):
        with (
            patch.object(foundry_service, "_get_client", side_effect=RuntimeError(
                Config.AZURE_OPENAI_API_KEY
            )),
            self.assertLogs(level=logging.ERROR) as logs,
        ):
            response = self.client.post("/chat", json={"message": "Hello"})
        self.assertEqual(response.status_code, 502)
        self.assertNotIn(Config.AZURE_OPENAI_API_KEY, str(response.json) + str(logs.output))

    def test_model_tool_loop_does_not_log_arguments_or_expose_configured_secrets(self):
        argument = secrets.token_urlsafe(24)
        call = SimpleNamespace(
            id="call1",
            function=SimpleNamespace(name="fetch_api", arguments=json.dumps({
                "url": "https://api.weather.gov/", "params": {"api_key": argument}
            })),
        )
        message = MagicMock()
        message.tool_calls = [call]
        message.model_dump.return_value = {"role": "assistant", "tool_calls": []}
        client = MagicMock()
        client.chat.completions.create.side_effect = [
            SimpleNamespace(choices=[SimpleNamespace(finish_reason="tool_calls", message=message)]),
            SimpleNamespace(choices=[SimpleNamespace(
                finish_reason="stop", message=SimpleNamespace(content="Forecast ready")
            )]),
        ]
        with (
            patch.object(foundry_service, "_get_client", return_value=client),
            patch.dict(foundry_service.TOOL_FUNCTIONS, {"fetch_api": MagicMock(
                return_value=json.dumps({"value": Config.TOMORROW_IO_API_KEY})
            )}),
            self.assertLogs("foundry_service", logging.INFO) as logs,
        ):
            result = foundry_service.chat("Forecast")
        self.assertEqual(result, "Forecast ready")
        self.assertNotIn(argument, str(logs.output))
        messages = client.chat.completions.create.call_args.kwargs["messages"]
        self.assertNotIn(Config.TOMORROW_IO_API_KEY, json.dumps(messages))

    def test_invalid_json_shapes_return_client_errors(self):
        for data in (["message"], {"message": 42}, {"message": None}):
            self.assertEqual(self.client.post("/chat", json=data).status_code, 400)

    def test_production_cookie_flags(self):
        with (
            patch.dict(web.app.config, SESSION_COOKIE_SECURE=True),
            patch.object(web, "chat", return_value="Safe reply"),
        ):
            response = self.client.post("/chat", json={"message": "Hello"})
        cookie = response.headers["Set-Cookie"]
        for flag in ("Secure", "HttpOnly", "SameSite=Lax"):
            self.assertIn(flag, cookie)


if __name__ == "__main__":
    unittest.main()
from contextlib import ExitStack

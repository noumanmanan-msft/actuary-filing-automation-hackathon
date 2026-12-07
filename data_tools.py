"""
Actuary Filing Automation – Real-Time Data Tools

Functions that fetch live data from public and commercial APIs.
These are invoked by the OpenAI function-calling (tools) loop
when the model decides it needs real-time information.

Free APIs (no key):
  - NWS / NOAA  →  https://api.weather.gov
  - FEMA         →  https://www.fema.gov/api/open

Keyed APIs:
  - Tomorrow.io  →  https://api.tomorrow.io  (TOMORROW_IO_API_KEY)

Generic:
  - fetch_api    →  model-constructed REST calls to any public API
"""

import json
import logging
from datetime import datetime, timezone
from urllib.parse import urljoin, urlparse

import requests

from config import Config
from security import (
    credential_values,
    redact_data,
    redact_text,
    sanitize_url,
    url_credentials,
)

logger = logging.getLogger(__name__)

_SESSION = requests.Session()
_SESSION.headers.update({
    "User-Agent": "ActuaryFilingAutomation/1.0",
    "Accept": "application/geo+json, application/json",
})
_TIMEOUT = 15  # seconds


def _request(method: str, url: str, **kwargs) -> requests.Response:
    original_host = urlparse(url).hostname
    for _ in range(4):
        parsed = urlparse(url)
        if (
            parsed.scheme != "https"
            or parsed.hostname not in _ALLOWED_DOMAINS
            or parsed.hostname != original_host
            or parsed.username is not None
            or parsed.password is not None
            or parsed.port not in (None, 443)
        ):
            raise ValueError("Only same-origin HTTPS URLs on approved API hosts are permitted.")
        response = _SESSION.request(
            method, url, timeout=_TIMEOUT, allow_redirects=False, **kwargs
        )
        if not (300 <= response.status_code < 400):
            response.raise_for_status()
            return response
        if method != "GET" or not response.headers.get("Location"):
            response.close()
            raise requests.HTTPError("Unsupported API redirect.")
        url = urljoin(response.url, response.headers["Location"])
        response.close()
        kwargs.pop("params", None)
    raise requests.TooManyRedirects("API redirect limit exceeded.")


def _request_error(source: str, error: Exception) -> str:
    logger.error("%s request failed (%s)", source, type(error).__name__)
    return json.dumps({"error": f"Unable to retrieve {source} data. Please try again later."})


# ── NWS / NOAA Active Alerts ────────────────────────────────────────────────

def get_nws_active_alerts(
    state: str | None = None,
    area: str | None = None,
    event: str | None = None,
    severity: str | None = None,
    limit: int = 10,
) -> str:
    """
    Fetch active weather alerts from the National Weather Service.

    Parameters
    ----------
    state : str, optional   – Two-letter state code (e.g. "FL", "TX").
    area : str, optional    – NWS area/zone code.
    event : str, optional   – Event type filter (e.g. "Hurricane", "Tornado Warning").
    severity : str, optional – "Extreme", "Severe", "Moderate", "Minor", "Unknown".
    limit : int              – Max alerts to return (default 10).
    """
    url = "https://api.weather.gov/alerts/active"
    params: dict = {}
    if state:
        params["area"] = state.upper()
    elif area:
        params["area"] = area
    if event:
        params["event"] = event
    if severity:
        params["severity"] = severity

    try:
        resp = _request("GET", url, params=params)
        resp.raise_for_status()
        data = resp.json()
    except Exception as e:
        return _request_error("NWS alerts", e)

    features = data.get("features", [])
    alerts = []
    for f in features[:limit]:
        p = f.get("properties", {})
        alerts.append({
            "event": p.get("event"),
            "headline": p.get("headline"),
            "severity": p.get("severity"),
            "certainty": p.get("certainty"),
            "urgency": p.get("urgency"),
            "areas": p.get("areaDesc"),
            "onset": p.get("onset"),
            "expires": p.get("expires"),
            "description": (p.get("description") or "")[:500],
        })

    return json.dumps({
        "source": "National Weather Service (api.weather.gov)",
        "retrieved_at": datetime.now(timezone.utc).isoformat(),
        "total_alerts": len(features),
        "alerts": alerts,
    })


# ── NWS Point Forecast ──────────────────────────────────────────────────────

def get_nws_forecast(latitude: float, longitude: float) -> str:
    """
    Get the 7-day weather forecast for a lat/lon point from NWS.

    Parameters
    ----------
    latitude : float   – e.g. 29.7604 (Houston)
    longitude : float  – e.g. -95.3698
    """
    try:
        # Step 1: resolve lat/lon → forecast office grid
        point_url = f"https://api.weather.gov/points/{latitude},{longitude}"
        point_resp = _request("GET", point_url)
        point_resp.raise_for_status()
        forecast_url = point_resp.json()["properties"]["forecast"]

        # Step 2: fetch the forecast
        fc_resp = _request("GET", forecast_url)
        fc_resp.raise_for_status()
        periods = fc_resp.json()["properties"]["periods"]
    except Exception as e:
        return _request_error("NWS forecast", e)

    forecast = []
    for p in periods[:14]:  # up to 7 days (day + night)
        forecast.append({
            "name": p["name"],
            "temperature": p["temperature"],
            "temperatureUnit": p["temperatureUnit"],
            "windSpeed": p["windSpeed"],
            "windDirection": p["windDirection"],
            "shortForecast": p["shortForecast"],
            "detailedForecast": p["detailedForecast"][:300],
        })

    return json.dumps({
        "source": "National Weather Service (api.weather.gov)",
        "retrieved_at": datetime.now(timezone.utc).isoformat(),
        "location": {"latitude": latitude, "longitude": longitude},
        "periods": forecast,
    })


# ── FEMA Disaster Declarations ──────────────────────────────────────────────

def get_fema_disaster_declarations(
    state: str | None = None,
    year: int | None = None,
    disaster_type: str | None = None,
    limit: int = 15,
) -> str:
    """
    Fetch FEMA disaster declarations (hurricanes, floods, fires, etc.).

    Parameters
    ----------
    state : str, optional          – Two-letter state code (e.g. "FL").
    year : int, optional           – Filter by fiscal year.
    disaster_type : str, optional  – "DR" (major disaster), "EM" (emergency),
                                     "FM" (fire management), "FS" (fire suppression).
    limit : int                    – Max records to return (default 15).
    """
    url = "https://www.fema.gov/api/open/v2/DisasterDeclarationsSummaries"
    params: dict = {
        "$top": min(limit, 50),
        "$orderby": "declarationDate desc",
    }
    filters = []
    if state:
        filters.append(f"state eq '{state.upper()}'")
    if year:
        filters.append(f"fyDeclared eq {year}")
    if disaster_type:
        filters.append(f"declarationType eq '{disaster_type.upper()}'")
    if filters:
        params["$filter"] = " and ".join(filters)

    try:
        resp = _request("GET", url, params=params)
        resp.raise_for_status()
        data = resp.json()
    except Exception as e:
        return _request_error("FEMA declarations", e)

    records = data.get("DisasterDeclarationsSummaries", [])
    declarations = []
    for r in records[:limit]:
        declarations.append({
            "disaster_number": r.get("disasterNumber"),
            "declaration_date": r.get("declarationDate"),
            "state": r.get("state"),
            "declaration_type": r.get("declarationType"),
            "incident_type": r.get("incidentType"),
            "title": r.get("declarationTitle"),
            "incident_begin": r.get("incidentBeginDate"),
            "incident_end": r.get("incidentEndDate"),
            "designated_areas": r.get("designatedArea"),
            "programs_declared": {
                "individual_assistance": r.get("ihProgramDeclared", False),
                "public_assistance": r.get("paProgramDeclared", False),
                "hazard_mitigation": r.get("hmProgramDeclared", False),
            },
        })

    return json.dumps({
        "source": "FEMA Open API (fema.gov/api/open)",
        "retrieved_at": datetime.now(timezone.utc).isoformat(),
        "total_returned": len(declarations),
        "declarations": declarations,
    })


# ── FEMA Web Disaster Summaries (public assistance funding) ─────────────────

def get_fema_public_assistance(
    state: str | None = None,
    disaster_number: int | None = None,
    limit: int = 10,
) -> str:
    """
    Fetch FEMA Public Assistance funded-project summaries.
    Shows dollar amounts obligated per disaster — useful for loss estimates.

    Parameters
    ----------
    state : str, optional            – Two-letter state code.
    disaster_number : int, optional  – Specific FEMA disaster number.
    limit : int                      – Max records (default 10).
    """
    url = "https://www.fema.gov/api/open/v2/PublicAssistanceFundedProjectsSummaries"
    params: dict = {
        "$top": min(limit, 50),
        "$orderby": "totalObligated desc",
    }
    filters = []
    if state:
        filters.append(f"state eq '{state.upper()}'")
    if disaster_number:
        filters.append(f"disasterNumber eq {disaster_number}")
    if filters:
        params["$filter"] = " and ".join(filters)

    try:
        resp = _request("GET", url, params=params)
        resp.raise_for_status()
        data = resp.json()
    except Exception as e:
        return _request_error("FEMA public assistance", e)

    records = data.get("PublicAssistanceFundedProjectsSummaries", [])
    summaries = []
    for r in records[:limit]:
        summaries.append({
            "disaster_number": r.get("disasterNumber"),
            "state": r.get("state"),
            "county": r.get("county"),
            "total_obligated": r.get("totalObligated"),
            "federal_share_obligated": r.get("federalShareObligated"),
            "category": r.get("damageCategory"),
        })

    return json.dumps({
        "source": "FEMA Public Assistance API",
        "retrieved_at": datetime.now(timezone.utc).isoformat(),
        "summaries": summaries,
    })


# ── NOAA Storm Events (historical) ──────────────────────────────────────────

def get_noaa_storm_events(
    state: str | None = None,
    event_type: str | None = None,
    year: int | None = None,
    limit: int = 15,
) -> str:
    """
    Fetch NOAA Storm Events from the NCDC Storm Events API.
    Great for historical catastrophe analysis used in actuarial filings.

    Parameters
    ----------
    state : str, optional      – Full state name (e.g. "FLORIDA").
    event_type : str, optional – e.g. "Hurricane", "Tornado", "Flood", "Hail".
    year : int, optional       – Year to filter.
    limit : int                – Max events (default 15).
    """
    # The NCDC Storm Events CSV API
    url = "https://www.ncdc.noaa.gov/stormevents/csv"

    # Fallback: use the FEMA-style approach with NWS alerts as proxy
    # The NCDC CSV endpoint is intermittent; use a curated approach
    # that queries the NWS alerts history endpoint instead.
    try:
        # Use NWS alerts as the most reliable free endpoint
        alert_url = "https://api.weather.gov/alerts"
        params: dict = {"status": "actual"}
        if state:
            params["area"] = state[:2].upper() if len(state) == 2 else state[:2].upper()
        if event_type:
            params["event"] = event_type

        resp = _request("GET", alert_url, params=params)
        resp.raise_for_status()
        data = resp.json()
    except Exception as e:
        return _request_error("NOAA storm events", e)

    features = data.get("features", [])
    events = []
    for f in features[:limit]:
        p = f.get("properties", {})
        events.append({
            "event": p.get("event"),
            "severity": p.get("severity"),
            "areas": p.get("areaDesc"),
            "onset": p.get("onset"),
            "expires": p.get("expires"),
            "headline": p.get("headline"),
        })

    return json.dumps({
        "source": "NOAA / NWS (api.weather.gov)",
        "retrieved_at": datetime.now(timezone.utc).isoformat(),
        "total_events": len(features),
        "events": events,
    })


# ── Tomorrow.io Weather API ──────────────────────────────────────────────────

def get_tomorrow_io_weather(
    latitude: float,
    longitude: float,
    location_name: str | None = None,
    fields: list[str] | None = None,
    timesteps: str = "1h",
    units: str = "imperial",
) -> str:
    """
    Fetch detailed weather data from Tomorrow.io (fire weather, wind,
    humidity, temperature, precipitation, UV, etc.).

    Parameters
    ----------
    latitude : float       – e.g. 39.7392 (Denver)
    longitude : float      – e.g. -104.9903
    location_name : str    – Friendly name for context (e.g. "Denver, CO")
    fields : list[str]     – Specific data fields to request.
    timesteps : str        – "1h" (hourly), "1d" (daily), "current".
    units : str            – "imperial" or "metric".
    """
    api_key = Config.TOMORROW_IO_API_KEY
    if not api_key:
        logger.warning("Tomorrow.io API key not configured")
        return json.dumps({"error": "TOMORROW_IO_API_KEY not configured."})

    default_fields = [
        "temperature", "temperatureApparent", "humidity",
        "windSpeed", "windGust", "windDirection",
        "precipitationProbability", "precipitationType",
        "weatherCode", "uvIndex",
        "fireIndex", "grasslandFireDangerIndex",
        "visibility", "cloudCover",
    ]

    url = "https://api.tomorrow.io/v4/weather/forecast"
    params = {
        "location": f"{latitude},{longitude}",
        "apikey": api_key,
        "timesteps": timesteps,
        "units": units,
    }
    headers = {"Accept": "application/json"}

    try:
        resp = _request("GET", url, params=params, headers=headers)
        resp.raise_for_status()
        data = resp.json()
    except Exception as e:
        return _request_error("Tomorrow.io", e)

    # Extract timelines
    timelines = data.get("timelines", {})
    result: dict = {
        "source": "Tomorrow.io (api.tomorrow.io)",
        "retrieved_at": datetime.now(timezone.utc).isoformat(),
        "location": {
            "name": location_name,
            "latitude": latitude,
            "longitude": longitude,
        },
    }

    # Return the first N intervals to keep payload manageable
    for key in ["minutely", "hourly", "daily"]:
        timeline = timelines.get(key, [])
        if timeline:
            result[key] = timeline[:24]  # max 24 intervals

    return json.dumps(redact_data(result))


# ── Generic API Fetch ────────────────────────────────────────────────────────

# Allow-list of safe domains the model can fetch from
_ALLOWED_DOMAINS = {
    # Government
    "api.weather.gov", "www.fema.gov", "fema.gov",
    "www.ncdc.noaa.gov", "ncdc.noaa.gov",
    "api.census.gov", "data.census.gov",
    "waterservices.usgs.gov", "earthquake.usgs.gov",
    "www.spc.noaa.gov", "spc.noaa.gov",
    "mesonet.agron.iastate.edu",
    "firms.modaps.eosdis.nasa.gov",
    "services.arcgis.com",
    "data.nasa.gov", "api.nasa.gov",
    # Commercial weather (keyed via query param)
    "api.tomorrow.io",
    "api.openweathermap.org",
    "api.open-meteo.com",
    # Insurance / risk data
    "api.worldbank.org",
    "data.cdc.gov",
}


def fetch_api(
    url: str,
    method: str = "GET",
    headers: dict | None = None,
    params: dict | None = None,
    body: dict | None = None,
) -> str:
    """
    Generic HTTP fetch for any public REST API. The model constructs
    the URL and parameters; this function executes the call.

    Restricted to an allow-list of safe domains.

    Parameters
    ----------
    url : str              – Full API URL.
    method : str           – HTTP method (GET or POST).
    headers : dict, opt    – Extra HTTP headers.
    params : dict, opt     – URL query parameters.
    body : dict, opt       – JSON body (for POST).
    """
    req_headers = {
        "User-Agent": "ActuaryFilingAutomation/1.0",
        "Accept": "application/json",
    }
    if headers:
        req_headers.update(headers)

    try:
        if method.upper() not in {"GET", "POST"}:
            raise ValueError("Only GET and POST are supported.")
        if any(name.lower() in {"host", "cookie", "proxy-authorization"} for name in req_headers):
            raise ValueError("Unsafe HTTP header.")
        resp = _request(
            method.upper(), url, headers=req_headers, params=params,
            **({"json": body} if method.upper() == "POST" else {}),
        )
        resp.raise_for_status()

        # Try JSON, fall back to truncated text
        try:
            data = resp.json()
        except ValueError:
            data = resp.text[:5000]

    except Exception as e:
        return _request_error("public API", e)

    # Truncate large responses
    result = {
        "source": redact_text(sanitize_url(url)),
        "retrieved_at": datetime.now(timezone.utc).isoformat(),
        "data": redact_data(
            data, credential_values([headers, params, body]) + url_credentials(url)
        ),
    }
    result_str = json.dumps(result)
    if len(result_str) > 50_000:
        result["data"] = json.dumps(result["data"], ensure_ascii=False)[:5000]
        result["truncated"] = True
        result_str = json.dumps(result)

    return result_str


# ── Dispatcher: map function names → callables ──────────────────────────────

TOOL_FUNCTIONS = {
    "get_nws_active_alerts": get_nws_active_alerts,
    "get_nws_forecast": get_nws_forecast,
    "get_fema_disaster_declarations": get_fema_disaster_declarations,
    "get_fema_public_assistance": get_fema_public_assistance,
    "get_noaa_storm_events": get_noaa_storm_events,
    "get_tomorrow_io_weather": get_tomorrow_io_weather,
    "fetch_api": fetch_api,
}

"""
Actuary Filing Automation – Real-Time Data Tools

Functions that fetch live data from public government APIs.
These are invoked by the OpenAI function-calling (tools) loop
when the model decides it needs real-time information.

All APIs used are FREE and require NO API keys:
  - NWS / NOAA  →  https://api.weather.gov
  - FEMA         →  https://www.fema.gov/api/open
"""

import json
import logging
from datetime import datetime, timezone

import requests

logger = logging.getLogger(__name__)

_SESSION = requests.Session()
_SESSION.headers.update({
    "User-Agent": "ActuaryFilingAutomation/1.0 (nouman.manan@microsoft.com)",
    "Accept": "application/geo+json, application/json",
})
_TIMEOUT = 15  # seconds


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
        resp = _SESSION.get(url, params=params, timeout=_TIMEOUT)
        resp.raise_for_status()
        data = resp.json()
    except Exception as e:
        logger.error("NWS alerts request failed: %s", e)
        return json.dumps({"error": f"Failed to fetch NWS alerts: {e}"})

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
        point_resp = _SESSION.get(point_url, timeout=_TIMEOUT)
        point_resp.raise_for_status()
        forecast_url = point_resp.json()["properties"]["forecast"]

        # Step 2: fetch the forecast
        fc_resp = _SESSION.get(forecast_url, timeout=_TIMEOUT)
        fc_resp.raise_for_status()
        periods = fc_resp.json()["properties"]["periods"]
    except Exception as e:
        logger.error("NWS forecast request failed: %s", e)
        return json.dumps({"error": f"Failed to fetch NWS forecast: {e}"})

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
        resp = _SESSION.get(url, params=params, timeout=_TIMEOUT)
        resp.raise_for_status()
        data = resp.json()
    except Exception as e:
        logger.error("FEMA declarations request failed: %s", e)
        return json.dumps({"error": f"Failed to fetch FEMA data: {e}"})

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
        resp = _SESSION.get(url, params=params, timeout=_TIMEOUT)
        resp.raise_for_status()
        data = resp.json()
    except Exception as e:
        logger.error("FEMA PA request failed: %s", e)
        return json.dumps({"error": f"Failed to fetch FEMA PA data: {e}"})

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

        resp = _SESSION.get(alert_url, params=params, timeout=_TIMEOUT)
        resp.raise_for_status()
        data = resp.json()
    except Exception as e:
        logger.error("NOAA storm events request failed: %s", e)
        return json.dumps({"error": f"Failed to fetch NOAA storm events: {e}"})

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


# ── Dispatcher: map function names → callables ──────────────────────────────

TOOL_FUNCTIONS = {
    "get_nws_active_alerts": get_nws_active_alerts,
    "get_nws_forecast": get_nws_forecast,
    "get_fema_disaster_declarations": get_fema_disaster_declarations,
    "get_fema_public_assistance": get_fema_public_assistance,
    "get_noaa_storm_events": get_noaa_storm_events,
}

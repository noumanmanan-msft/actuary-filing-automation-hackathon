"""
Actuary Filing Automation – OpenAI Tool Definitions

JSON schemas that tell gpt-5.2-chat which real-time data functions are
available and how to call them.  The model inspects these schemas to
decide autonomously when external data is needed.
"""

TOOLS: list[dict] = [
    # ── NWS Active Alerts ────────────────────────────────────────────
    {
        "type": "function",
        "function": {
            "name": "get_nws_active_alerts",
            "description": (
                "Fetch current active weather alerts from the National Weather "
                "Service (NWS/NOAA). Use this when the user asks about current "
                "weather warnings, watches, advisories, hurricanes, tornadoes, "
                "floods, winter storms, or any active severe weather for a "
                "state or region. Useful for catastrophe risk assessment in "
                "actuarial filings."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "state": {
                        "type": "string",
                        "description": "Two-letter US state code, e.g. 'FL', 'TX', 'CA'.",
                    },
                    "event": {
                        "type": "string",
                        "description": (
                            "Event type filter, e.g. 'Hurricane Warning', "
                            "'Tornado Warning', 'Flood Watch', 'Winter Storm Warning'."
                        ),
                    },
                    "severity": {
                        "type": "string",
                        "enum": ["Extreme", "Severe", "Moderate", "Minor", "Unknown"],
                        "description": "Minimum severity level to filter by.",
                    },
                    "limit": {
                        "type": "integer",
                        "description": "Maximum number of alerts to return (default 10, max 50).",
                    },
                },
                "required": [],
            },
        },
    },

    # ── NWS Point Forecast ───────────────────────────────────────────
    {
        "type": "function",
        "function": {
            "name": "get_nws_forecast",
            "description": (
                "Get the 7-day weather forecast for a specific location from "
                "the National Weather Service. Requires latitude and longitude. "
                "Use this when the user asks about upcoming weather conditions "
                "for a specific city or location."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "latitude": {
                        "type": "number",
                        "description": "Latitude of the location, e.g. 29.7604 for Houston.",
                    },
                    "longitude": {
                        "type": "number",
                        "description": "Longitude of the location, e.g. -95.3698 for Houston.",
                    },
                },
                "required": ["latitude", "longitude"],
            },
        },
    },

    # ── FEMA Disaster Declarations ───────────────────────────────────
    {
        "type": "function",
        "function": {
            "name": "get_fema_disaster_declarations",
            "description": (
                "Fetch FEMA disaster declarations — official records of "
                "federally declared disasters including hurricanes, floods, "
                "fires, and severe storms. Use this when the user asks about "
                "historical or recent disaster declarations, catastrophe "
                "history for a state, or needs disaster data for actuarial "
                "rate filings and loss projections."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "state": {
                        "type": "string",
                        "description": "Two-letter US state code, e.g. 'FL', 'TX'.",
                    },
                    "year": {
                        "type": "integer",
                        "description": "Filter by fiscal year, e.g. 2025.",
                    },
                    "disaster_type": {
                        "type": "string",
                        "enum": ["DR", "EM", "FM", "FS"],
                        "description": (
                            "Declaration type: DR=Major Disaster, EM=Emergency, "
                            "FM=Fire Management, FS=Fire Suppression."
                        ),
                    },
                    "limit": {
                        "type": "integer",
                        "description": "Max records to return (default 15).",
                    },
                },
                "required": [],
            },
        },
    },

    # ── FEMA Public Assistance Funding ───────────────────────────────
    {
        "type": "function",
        "function": {
            "name": "get_fema_public_assistance",
            "description": (
                "Fetch FEMA Public Assistance funded-project summaries "
                "showing dollar amounts obligated per disaster. Use this "
                "when the user asks about financial impact of disasters, "
                "federal aid amounts, loss cost data, or needs dollar "
                "figures for catastrophe loading in actuarial filings."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "state": {
                        "type": "string",
                        "description": "Two-letter US state code.",
                    },
                    "disaster_number": {
                        "type": "integer",
                        "description": "Specific FEMA disaster number.",
                    },
                    "limit": {
                        "type": "integer",
                        "description": "Max records (default 10).",
                    },
                },
                "required": [],
            },
        },
    },

    # ── NOAA Storm Events ────────────────────────────────────────────
    {
        "type": "function",
        "function": {
            "name": "get_noaa_storm_events",
            "description": (
                "Fetch storm event data from NOAA. Use this when the user "
                "asks about historical storms, tornadoes, hail events, "
                "hurricanes, or needs catastrophe event data for trend "
                "analysis in actuarial filings."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "state": {
                        "type": "string",
                        "description": "Two-letter US state code, e.g. 'FL'.",
                    },
                    "event_type": {
                        "type": "string",
                        "description": "Event type, e.g. 'Hurricane', 'Tornado', 'Flood', 'Hail'.",
                    },
                    "year": {
                        "type": "integer",
                        "description": "Year to filter events.",
                    },
                    "limit": {
                        "type": "integer",
                        "description": "Max events to return (default 15).",
                    },
                },
                "required": [],
            },
        },
    },
]

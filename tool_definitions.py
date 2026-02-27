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

    # ── Tomorrow.io Weather ──────────────────────────────────────────
    {
        "type": "function",
        "function": {
            "name": "get_tomorrow_io_weather",
            "description": (
                "Fetch detailed weather data from Tomorrow.io including fire "
                "weather index, wind, humidity, temperature, precipitation, UV, "
                "and more. Use this when the user asks about fire weather, "
                "wildfire conditions, detailed forecasts, or mentions "
                "Tomorrow.io specifically. Great for catastrophe event "
                "monitoring and exposure assessment."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "latitude": {
                        "type": "number",
                        "description": "Latitude, e.g. 39.7392 for Denver.",
                    },
                    "longitude": {
                        "type": "number",
                        "description": "Longitude, e.g. -104.9903 for Denver.",
                    },
                    "location_name": {
                        "type": "string",
                        "description": "Human-readable location name, e.g. 'Denver, CO'.",
                    },
                    "timesteps": {
                        "type": "string",
                        "enum": ["current", "1h", "1d"],
                        "description": "Time granularity: 'current', '1h' (hourly), '1d' (daily).",
                    },
                    "units": {
                        "type": "string",
                        "enum": ["imperial", "metric"],
                        "description": "Unit system (default imperial).",
                    },
                },
                "required": ["latitude", "longitude"],
            },
        },
    },

    # ── Generic API Fetch ────────────────────────────────────────────
    {
        "type": "function",
        "function": {
            "name": "fetch_api",
            "description": (
                "Generic HTTP fetch tool for any public REST API. Use this "
                "when the user asks you to pull data from a specific API or "
                "data source that doesn't have a dedicated tool, such as "
                "USGS earthquake data, Census data, NASA FIRMS fire data, "
                "Open-Meteo, CDC data, World Bank data, or any other public "
                "government or research API. Construct the full URL and "
                "parameters based on your knowledge of the API. "
                "IMPORTANT: Only domains in the allow-list will work. "
                "Allowed domains include: api.weather.gov, www.fema.gov, "
                "api.census.gov, waterservices.usgs.gov, earthquake.usgs.gov, "
                "spc.noaa.gov, firms.modaps.eosdis.nasa.gov, api.tomorrow.io, "
                "api.open-meteo.com, api.worldbank.org, data.cdc.gov, "
                "services.arcgis.com, data.nasa.gov, api.nasa.gov."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "url": {
                        "type": "string",
                        "description": "Full API URL including path.",
                    },
                    "method": {
                        "type": "string",
                        "enum": ["GET", "POST"],
                        "description": "HTTP method (default GET).",
                    },
                    "headers": {
                        "type": "object",
                        "description": "Optional extra HTTP headers.",
                    },
                    "params": {
                        "type": "object",
                        "description": "URL query parameters as key-value pairs.",
                    },
                    "body": {
                        "type": "object",
                        "description": "JSON body for POST requests.",
                    },
                },
                "required": ["url"],
            },
        },
    },
]

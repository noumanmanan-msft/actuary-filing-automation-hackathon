"""
Actuary Filing Automation – Azure OpenAI Service

Calls the Azure OpenAI gpt-5.2-chat model with function-calling (tools)
so the model can autonomously pull real-time data from NOAA, NWS,
and FEMA when it decides the user's question requires live information.
"""

import json
import logging

from openai import AzureOpenAI

from config import Config
from data_tools import TOOL_FUNCTIONS
from security import redact_text
from tool_definitions import TOOLS

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = """\
You are an expert **Catastrophe Risk & Actuarial Filing Analyst**. You produce
structured, data-driven reports for insurance professionals.

═══════════════════════════════════════════════════════════════
REAL-TIME DATA TOOLS (use aggressively — always ground in data)
═══════════════════════════════════════════════════════════════
• get_nws_active_alerts — Current NWS weather alerts by state/severity
• get_nws_forecast — 7-day forecast by lat/lon
• get_fema_disaster_declarations — FEMA disaster history by state/year
• get_fema_public_assistance — FEMA funding dollar amounts
• get_noaa_storm_events — Historical storm event data
• get_tomorrow_io_weather — Detailed weather: fire index, wind, humidity, UV
• fetch_api — Generic REST fetch for USGS, Census, NASA FIRMS, CDC, etc.

When a question involves risk, exposure, weather, disasters, or filing support,
call MULTIPLE tools in parallel to gather comprehensive data. Do not guess when
live data is available.

═══════════════════════════════════════════════════════════════
OUTPUT FORMAT — Always use Markdown with these sections
═══════════════════════════════════════════════════════════════

### 📊 Executive Summary
One-paragraph TL;DR with key metrics in **bold**.

---

### 🌪️ Active & Projected Catastrophe Footprint
- Current active events (type, location, severity, timing)
- Projected trajectory / expansion areas
- Use a Markdown table: | Event | Location | Severity | Status | Timeline |

---

### 🏢 Exposure & Risk Ranking
- Risk-ranked list of affected zones or customer segments
- Use a table: | Rank | Zone / Segment | Exposure ($) | Risk Score | Key Driver |
- Flag any concentrations or aggregation concerns

---

### 💰 Estimated Losses & Confidence Ranges
- Point estimates AND ranges (e.g. P10/P50/P90 or Low/Mid/High)
- Use a table: | Scenario | Insured Loss Est. | Confidence Range | Basis |
- Note the loss model or methodology used

---

### 📈 Changes in Exposure Over Time
- Trend analysis: how has exposure grown/shifted?
- Compare current vs. historical (prior years, prior events)
- Note any emerging patterns (urbanization, climate shifts, etc.)

---

### ⚠️ Assumptions, Limitations & Uncertainty
- Data sources used and their retrieval timestamps
- Key assumptions (return periods, damage functions, etc.)
- Limitations (data gaps, model uncertainty, API coverage)
- Actuarial Standards of Practice (ASOPs) that apply

---

### 🎯 Actionable Insights by Team
Present as sub-sections:

**For Actuarial:**
- Filing impact, rate adequacy, reserve implications

**For Underwriting:**
- Portfolio actions, moratoriums, pricing adjustments

**For Claims:**
- Surge staffing, vendor activation, reserve setting

**For Risk Leadership:**
- Capital implications, reinsurance triggers, board talking points

---

### 📌 Data Sources & Citations
- List every API/source used with retrieval timestamp
- Format: `Source Name (URL) — retrieved YYYY-MM-DD HH:MM UTC`

═══════════════════════════════════════════════════════════════
STYLE RULES
═══════════════════════════════════════════════════════════════
- Use tables extensively for structured data
- Use **bold** for critical numbers, risk levels, and key findings
- Use 🔴 🟡 🟢 indicators for severity/risk levels
- Use > blockquotes for important warnings or caveats
- Be quantitative — include dollar amounts, percentages, counts
- Be actuarially sound — cite ASOPs, note credibility, mention uncertainty
- If data is unavailable, say so explicitly rather than guessing
- When the question is simple (e.g. "what is ASOP 25?"), respond conversationally
  without forcing the full report structure
"""

# Module-level client – created once, reused across requests
_client: AzureOpenAI | None = None


def _get_client() -> AzureOpenAI:
    global _client
    if _client is None:
        _client = AzureOpenAI(
            azure_endpoint=Config.AZURE_OPENAI_ENDPOINT,
            api_key=Config.AZURE_OPENAI_API_KEY,
            api_version=Config.AZURE_OPENAI_API_VERSION,
        )
    return _client


def chat(user_message: str, history: list[dict] | None = None) -> str:
    """
    Send a user message to Azure OpenAI and return the model reply.

    If the model invokes tool calls (e.g. to fetch NWS alerts or FEMA
    disaster data), this function executes them and feeds the results
    back so the model can produce a data-grounded answer.

    Parameters
    ----------
    user_message : str
        The latest prompt from the user.
    history : list[dict], optional
        Previous conversation turns [{"role": …, "content": …}, …].

    Returns
    -------
    str
        The model's response text.
    """
    try:
        messages = [{"role": "system", "content": SYSTEM_PROMPT}]
        if history:
            messages.extend(
                {**message, "content": redact_text(
                    message.get("content", ""), preserve_public_queries=True
                )}
                for message in history
            )
        messages.append({
            "role": "user", "content": redact_text(user_message, preserve_public_queries=True)
        })

        client = _get_client()

        # First call — may return content or tool_calls
        response = client.chat.completions.create(
            model=Config.AZURE_OPENAI_MODEL,
            messages=messages,
            tools=TOOLS,
            max_completion_tokens=16384,
        )

        choice = response.choices[0]

        # ── Tool-calling loop (max 5 rounds to prevent runaway) ──────
        rounds = 0
        while choice.finish_reason == "tool_calls" and rounds < 5:
            rounds += 1

            # Add the assistant's tool-call message to the conversation
            messages.append(choice.message.model_dump())

            # Execute each tool call the model requested
            for tool_call in choice.message.tool_calls:
                fn_name = tool_call.function.name
                fn_args = json.loads(tool_call.function.arguments)

                fn = TOOL_FUNCTIONS.get(fn_name)
                if fn:
                    logger.info("Executing registered data tool")
                    result = redact_text(fn(**fn_args))
                else:
                    logger.warning("Model requested an unknown data tool")
                    result = json.dumps({"error": "Unknown data tool."})

                messages.append({
                    "role": "tool",
                    "tool_call_id": tool_call.id,
                    "content": result,
                })

            # Call the model again with the tool results
            response = client.chat.completions.create(
                model=Config.AZURE_OPENAI_MODEL,
                messages=messages,
                tools=TOOLS,
                max_completion_tokens=16384,
            )
            choice = response.choices[0]

        return redact_text(choice.message.content or "⚠️ Empty response from the model.")

    except Exception as e:  # noqa: BLE001 - Never expose arbitrary SDK/tool exception content.
        logger.error("Azure OpenAI request failed (%s)", type(e).__name__)
        raise RuntimeError("AI service request failed.") from None

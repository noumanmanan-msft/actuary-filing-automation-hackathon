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
from tool_definitions import TOOLS
from data_tools import TOOL_FUNCTIONS

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = (
    "You are an expert actuary filing assistant. You help users prepare, "
    "review, and automate insurance regulatory filings. Provide clear, "
    "accurate, and actionable guidance on actuarial standards, filing "
    "requirements, rate calculations, and compliance topics.\n\n"
    "You have access to these real-time data tools:\n"
    "- get_nws_active_alerts: Current NWS weather alerts by state/severity\n"
    "- get_nws_forecast: 7-day forecasts by lat/lon\n"
    "- get_fema_disaster_declarations: FEMA disaster history\n"
    "- get_fema_public_assistance: FEMA funding dollar amounts\n"
    "- get_noaa_storm_events: Storm event data\n"
    "- get_tomorrow_io_weather: Detailed weather including fire index, "
    "wind, humidity (Tomorrow.io)\n"
    "- fetch_api: Generic REST API fetch for ANY public data source "
    "(USGS, Census, NASA FIRMS, Open-Meteo, CDC, etc.)\n\n"
    "When a user's question would benefit from current or recent data "
    "(weather risks, disaster history, catastrophe trends, fire weather, "
    "loss data), USE these tools to ground your response in real data. "
    "If the user mentions a specific data source by name, use fetch_api "
    "to call it. Always cite the data source and retrieval time."
)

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
            messages.extend(history)
        messages.append({"role": "user", "content": user_message})

        client = _get_client()

        # First call — may return content or tool_calls
        response = client.chat.completions.create(
            model=Config.AZURE_OPENAI_MODEL,
            messages=messages,
            tools=TOOLS,
            max_completion_tokens=4096,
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

                logger.info("Tool call: %s(%s)", fn_name, fn_args)

                fn = TOOL_FUNCTIONS.get(fn_name)
                if fn:
                    result = fn(**fn_args)
                else:
                    result = json.dumps({"error": f"Unknown tool: {fn_name}"})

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
                max_completion_tokens=4096,
            )
            choice = response.choices[0]

        return choice.message.content or "⚠️ Empty response from the model."

    except Exception as e:
        logger.exception("Error in chat()")
        return f"⚠️ Error communicating with Azure OpenAI: {e}"

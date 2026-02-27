"""
Actuary Filing Automation – Azure OpenAI Service

Calls the Azure OpenAI gpt-5.2-chat model directly using the OpenAI SDK
with an API key.  Supports multi-turn conversation via message history.
"""

from openai import AzureOpenAI
from config import Config

SYSTEM_PROMPT = (
    "You are an expert actuary filing assistant. You help users prepare, "
    "review, and automate insurance regulatory filings. Provide clear, "
    "accurate, and actionable guidance on actuarial standards, filing "
    "requirements, rate calculations, and compliance topics."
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
        response = client.chat.completions.create(
            model=Config.AZURE_OPENAI_MODEL,
            messages=messages,
            max_completion_tokens=2048,
        )

        return response.choices[0].message.content or "⚠️ Empty response from the model."

    except Exception as e:
        return f"⚠️ Error communicating with Azure OpenAI: {e}"

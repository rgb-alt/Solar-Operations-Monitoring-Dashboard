"""Claude-powered summaries for the control center.

Uses the official Anthropic SDK. The API key is read from the ANTHROPIC_API_KEY
environment variable; if it is missing, callers get a clear message instead of
an exception.
"""

from __future__ import annotations

import os
from pathlib import Path

import anthropic
import streamlit as st
from dotenv import load_dotenv

# Load the project's .env (next to this file, so the working directory doesn't matter).
# override=False: a variable already set in the shell wins over the file.
load_dotenv(Path(__file__).resolve().parent / ".env", override=False)

FAST_MODEL = "claude-haiku-5-5"  # cheapest and fastest; used for short summaries
DEEP_MODEL = "claude-sonnet-5-5"  # for root-cause style analysis when needed


def api_key_available() -> bool:
    return bool(os.environ.get("ANTHROPIC_API_KEY"))


@st.cache_data(ttl=600, show_spinner=False)
def summarize_text(prompt_text: str, model: str = FAST_MODEL) -> str:
    """Summarize operational text. Cached for 10 minutes per identical input."""
    client = anthropic.Anthropic()
    resp = client.messages.create(
        model=model,
        max_tokens=400,
        output_config={"effort": "low"},
        messages=[{"role": "user", "content": prompt_text}],
    )
    if resp.stop_reason != "end_turn":
        return "Summary incomplete. Review the alarm list directly."
    return next((b.text for b in resp.content if b.type == "text"), "").strip()


def summarize_alarms(alarm_rows: list[dict]) -> str:
    """Build the operator prompt from alarm rows and return a short summary."""
    if not alarm_rows:
        return "No active alarms to summarize."
    lines = [
        f"- [{a['Severity']}] {a['Site']} / {a['Asset']}: {a['Message']} (since {a['Time']})"
        for a in alarm_rows
    ]
    prompt = (
        "You are assisting a solar plant control room operator. Summarize the active "
        "alarms below in 3 bullets, most severe first. Name the affected site and asset, "
        "and state the first action to take. Do not invent data.\n\n" + "\n".join(lines)
    )
    return summarize_text(prompt, FAST_MODEL)

"""Claude client settings shared by the extractor and the review agent."""

from __future__ import annotations

import os
from functools import cache

import anthropic

MODEL = os.environ.get("INVOICE_AGENT_MODEL", "claude-opus-5-5")
# Server-side fallback: if the model declines, the API reruns the request on a
# fallback model inside the same call instead of failing the invoice.
FALLBACK_BETA = "server-side-fallback-2026-07-01"


@cache
def client() -> anthropic.Anthropic:
    # Resolves ANTHROPIC_API_KEY, ANTHROPIC_AUTH_TOKEN or an `ant auth login` profile.
    return anthropic.Anthropic()


def llm_available() -> bool:
    """True when credentials are configured. Override with INVOICE_AGENT_MODE."""
    mode = os.environ.get("INVOICE_AGENT_MODE", "auto")
    if mode in ("llm", "rules"):
        return mode == "llm"
    return bool(os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN"))

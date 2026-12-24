"""Sends the calls to Gemini through our own LLM gateway, when RAILWAY_GATEWAY_URL holds its address.

The gateway keeps the limits, the daily budget and the log, and can switch models without a change here.
"""
import asyncio
import os

import httpx
from google.adk.models import Gemini
from google.genai import types

from . import private


def url() -> str:
    return os.getenv("RAILWAY_GATEWAY_URL", "").rstrip("/")


async def _our_pass(request: httpx.Request) -> None:
    """The gateway gets a pass that says who we are, and never the app's own key to Google Cloud."""
    request.headers["Authorization"] = f"Bearer {await asyncio.to_thread(private.identity, url())}"


def model(name: str) -> str | Gemini:
    if not url():
        return name
    line = httpx.AsyncClient(timeout=60, event_hooks={"request": [_our_pass]})
    return Gemini(model=name, base_url=url(), client_kwargs={"http_options": types.HttpOptions(
        httpx_async_client=line, base_url_resource_scope=types.ResourceScope.COLLECTION)})

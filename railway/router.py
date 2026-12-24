"""Lets a small BERT model of our own pick the agent, in place of Gemini.

It only ever saves work. When BERT is not sure, sees two requests in one message, or does not answer,
Gemini decides as before. RAILWAY_ROUTER_URL is the address of its private service. RAILWAY_ROUTER=bert
makes it the first choice. Without that, Gemini picks until someone moves the switch on the page.
"""
import asyncio
import logging
import os

from google.adk.agents.callback_context import CallbackContext
from google.adk.models import LlmRequest, LlmResponse
from google.genai import types

from . import private

GEMINI, BERT = "gemini", "bert"
CHOICE, PICKED = "router", "router_picked"  # set by our code for each question
log = logging.getLogger(__name__)


def url() -> str:
    return os.getenv("RAILWAY_ROUTER_URL", "").rstrip("/")


def first_choice() -> str:
    return BERT if url() and os.getenv("RAILWAY_ROUTER") == BERT else GEMINI


def ask(text: str) -> dict:
    return private.ask(url(), "/route", {"text": text})


async def before_gemini(callback_context: CallbackContext, llm_request: LlmRequest) -> LlmResponse | None:
    """Runs before each call of the supervisor to Gemini. An answer from here takes the place of that call."""
    state = callback_context.state
    if state.get(CHOICE) != BERT:
        return None
    parts = llm_request.contents[-1].parts or [] if llm_request.contents else []
    picked = state.get(PICKED)
    if picked:  # the one agent that BERT chose has replied, so there is nothing to combine
        replies = [p.function_response.response for p in parts if p.function_response]
        said = str((replies[0] or {}).get("result", "")) if len(replies) == 1 and picked["by"] == BERT else ""
        return _say(types.Part(text=said)) if said else None
    text = " ".join(p.text for p in parts if p.text)
    try:
        answer = await asyncio.to_thread(ask, text)
    except Exception as error:  # a sleeping or broken router must never stop the question
        log.warning("router failed: %s", type(error).__name__)
        answer = {"agent": GEMINI, "chance": 0.0, "sure": False, "failed": True}
    alone = answer["sure"] and any(a.name == answer["agent"] for a in callback_context._invocation_context.agent.sub_agents)
    state[PICKED] = {**answer, "by": BERT if alone else GEMINI}
    return _say(types.Part(function_call=types.FunctionCall(name=answer["agent"], args={"request": text}))) if alone else None


def _say(part: types.Part) -> LlmResponse:
    return LlmResponse(content=types.Content(role="model", parts=[part]))

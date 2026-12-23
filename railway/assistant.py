"""One conversation turn: check the message, run the agents, return the reply and the steps taken."""
import os
from dataclasses import dataclass, field

from google.adk.agents.run_config import RunConfig
from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService
from google.genai import types

from . import agents, guard
from .standin import StandIn

APP = "railway"
MAX_MODEL_CALLS = 12  # a stuck agent stops here


@dataclass
class Reply:
    text: str
    status: str = "ok"  # ok, blocked or error
    steps: list[dict] = field(default_factory=list)
    model_calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0


class Assistant:
    def __init__(self, model: str | None = None, without: frozenset[str] = frozenset()):
        self.model = model or os.getenv("RAILWAY_MODEL", "stand-in")
        chosen = StandIn() if self.model == "stand-in" else self.model
        self.sessions = InMemorySessionService()
        self.runner = Runner(app_name=APP, agent=agents.build(chosen, without), session_service=self.sessions)

    async def ask(self, text: str, session_id: str) -> Reply:
        refused = guard.refusal(text)
        if refused:
            return Reply(refused, "blocked")
        if not await self.sessions.get_session(app_name=APP, user_id="demo", session_id=session_id):
            await self.sessions.create_session(app_name=APP, user_id="demo", session_id=session_id)
        reply = Reply("")
        message = types.Content(role="user", parts=[types.Part(text=text)])
        async for event in self.runner.run_async(
            user_id="demo", session_id=session_id, new_message=message,
            run_config=RunConfig(max_llm_calls=MAX_MODEL_CALLS),
        ):
            for call in event.get_function_calls():
                reply.steps.append({"agent": event.author, "calls": call.name, "with": dict(call.args or {})})
            if event.usage_metadata:
                reply.model_calls += 1
                reply.input_tokens += event.usage_metadata.prompt_token_count or 0
                reply.output_tokens += (event.usage_metadata.total_token_count or 0) - (
                    event.usage_metadata.prompt_token_count or 0)
            if event.author == "railway_supervisor" and event.content and not event.get_function_calls():
                words = "".join(p.text or "" for p in event.content.parts or [] if not p.thought)
                reply.text = words or reply.text
        return reply if reply.text else Reply("No answer came back. Please try again.", "error", reply.steps)

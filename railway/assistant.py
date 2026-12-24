"""One conversation turn: check the message, run the agents, check the answer, return both with the steps taken."""
import os
import uuid
from dataclasses import dataclass, field

from google.adk.agents.run_config import RunConfig
from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService
from google.genai import types

from . import agents, gateway, guard, mcp_server, router, tracing
from .armor import Armor
from .standin import StandIn

APP = "railway"
OWNER, STAFF = "ticket_owner", "is_staff"  # set by our code for each question, never by the model
MAX_MODEL_CALLS = 12  # a stuck agent stops here
REFUSED = {"refused": "I can't help with that message. Please ask a railway question.",
           "unavailable": "The safety check is not answering, so I stopped here. Please try again."}


@dataclass
class Reply:
    text: str
    status: str = "ok"  # ok, blocked or error
    checks: list[dict] = field(default_factory=list)  # the safety checks, in order
    steps: list[dict] = field(default_factory=list)  # the agents and tools called, in order
    router: dict = field(default_factory=dict)  # what BERT said, when it was asked
    model_calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    trace: str = ""
    model: str = ""


class Assistant:
    def __init__(self, model: str | None = None, without: frozenset[str] = frozenset(), armor: Armor | None = None):
        self.model = model or os.getenv("RAILWAY_MODEL", "stand-in")
        self.armor = armor or Armor()
        self.sessions = InMemorySessionService()
        self._id = uuid.uuid4().hex  # keeps the tickets of two assistants in one process apart
        chosen = StandIn() if self.model == "stand-in" else self.model
        if isinstance(chosen, str):
            chosen = gateway.model(chosen)
        tree = agents.build(chosen, mcp_server.start(),
                            lambda context: {mcp_server.CHAT_HEADER: context.state[OWNER],
                                             mcp_server.STAFF_HEADER: "yes" if context.state[STAFF] else "no"}, without)
        self.runner = Runner(app_name=APP, agent=tree, session_service=self.sessions)

    def _chat(self, session_id: str) -> str:
        return f"{self._id}-{session_id}"

    def tickets(self, session_id: str) -> dict[str, dict]:
        return mcp_server.tickets(self._chat(session_id))

    async def ask(self, text: str, session_id: str, owner: str = "", staff: bool = False, pick: str = "") -> Reply:
        """`owner` is whose tickets these are. Without one, each conversation has its own. `pick` says who
        chooses the agent, bert or gemini. Without it, the setting decides."""
        refused = guard.refusal(text)
        if refused:  # stops here, before the message is stored, traced or sent anywhere
            reply = Reply(refused, "blocked", [{"where": "Message rules", "result": "refused"}])
            tracing.count(reply, 0)
            return reply
        with tracing.question(text) as record:
            reply = await self._answer(text, session_id, {
                OWNER: owner or self._chat(session_id), STAFF: staff,
                router.CHOICE: (pick or router.first_choice()) if router.url() else router.GEMINI, router.PICKED: None})
            reply.model = self.model if isinstance(self.model, str) else ""
            record(reply)
        return reply

    async def _answer(self, text: str, session_id: str, who: dict) -> Reply:
        reply = Reply("", checks=[{"where": "Message rules", "result": "passed"}])
        reply.checks.append(await self.armor.check("question", text))
        if reply.checks[-1]["result"] in REFUSED:
            reply.text, reply.status = REFUSED[reply.checks[-1]["result"]], "blocked"
            return reply
        await self._run_agents(text, session_id, who, reply)
        if not reply.text:
            reply.text, reply.status = "No answer came back. Please try again.", "error"
            return reply
        if any(step["calls"] == "estimate_fare" for step in reply.steps) and "estimate" not in reply.text.lower():
            reply.text += f" {mcp_server.ESTIMATE}"  # the model may forget it, so our code doesn't
        reply.checks.append(await self.armor.check("answer", reply.text))
        if reply.checks[-1]["result"] in REFUSED:
            reply.text, reply.status = "The answer did not pass the safety check, so I held it back.", "blocked"
        return reply

    async def _run_agents(self, text: str, session_id: str, who: dict, reply: Reply) -> None:
        if not await self.sessions.get_session(app_name=APP, user_id="demo", session_id=session_id):
            await self.sessions.create_session(app_name=APP, user_id="demo", session_id=session_id)
        message = types.Content(role="user", parts=[types.Part(text=text)])
        async for event in self.runner.run_async(
            user_id="demo", session_id=session_id, new_message=message, state_delta=who,
            run_config=RunConfig(max_llm_calls=MAX_MODEL_CALLS),
        ):
            for call in event.get_function_calls():
                reply.steps.append({"agent": event.author, "calls": call.name, "with": dict(call.args or {}),
                                    "kind": "agent" if call.name in agents.SPECIALISTS else "MCP tool"})
            if event.usage_metadata:
                reply.model_calls += 1
                reply.input_tokens += event.usage_metadata.prompt_token_count or 0
                reply.output_tokens += (event.usage_metadata.total_token_count or 0) - (
                    event.usage_metadata.prompt_token_count or 0)
            if event.author == "railway_supervisor" and event.content and not event.get_function_calls():
                words = "".join(p.text or "" for p in event.content.parts or [] if not p.thought)
                reply.text = words or reply.text
        after = await self.sessions.get_session(app_name=APP, user_id="demo", session_id=session_id)
        reply.router = (after.state if after else {}).get(router.PICKED) or {}

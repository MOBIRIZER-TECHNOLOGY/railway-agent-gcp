"""The supervisor and its four specialists, built with Google's Agent Development Kit."""
from google.adk.agents import LlmAgent
from google.adk.agents.callback_context import CallbackContext
from google.genai import types

from . import tools

COMMON = (
    "Always use your tools to answer and never make up details. "
    "If a tool says NOT_FOUND, say so. If a tool says NEEDS_CONFIRMATION, repeat its message and "
    "never say that the step is done. If a detail is missing, ask for it. "
    "Reply in 1-2 short sentences, in English, with no greeting."
)

# name: (what it handles, tools). The supervisor routes on the first text.
SPECIALISTS = {
    "pnr_agent": ("PNR status, ticket confirmation, waiting list, coach and seat number.", tools.PNR_TOOLS),
    "ticket_agent": ("Book, cancel or change a ticket, and list trains between two cities.", tools.TICKET_TOOLS),
    "status_agent": ("A train's location, running status, delay and arrival time.", tools.STATUS_TOOLS),
    "food_agent": ("Food, catering and hygiene complaints, and the status of a complaint.", tools.FOOD_TOOLS),
}

SUPERVISOR = (
    "You are the supervisor of a railway assistant that uses made-up data. "
    "You never answer railway questions yourself. Call one specialist for each separate request, "
    "and put every city, date, PNR, train number and complaint ID into the request text. "
    "Then combine their replies into one short answer in English, and leave no reply out. "
    "If a reply asks the user to type CONFIRM, keep that sentence. "
    "If the message is a greeting or is not about railways, call no specialist and say in one "
    "sentence what you can help with."
)

YES = {"confirm", "yes", "haan", "हाँ", "हां"}
NO = {"no", "nahi", "नहीं", "stop"}


def settle_pending(callback_context: CallbackContext) -> types.Content | None:
    """Do or drop a prepared ticket change. The model is not asked, so it cannot say yes for the user."""
    state = callback_context.state
    if not state.get(tools.PENDING):
        return None
    content = callback_context.user_content
    said = " ".join(p.text or "" for p in content.parts).strip().lower().rstrip(".!") if content else ""
    if said in YES:
        return _reply(tools.apply_pending(state))
    state[tools.PENDING] = None
    return _reply("Nothing was changed.") if said in NO else None


def _reply(text: str) -> types.Content:
    return types.Content(role="model", parts=[types.Part(text=text)])


def build(model, without: frozenset[str] = frozenset()) -> LlmAgent:
    """Build the agent tree. `without` removes specialists, to show that the evaluation notices."""
    settings = types.GenerateContentConfig(
        thinking_config=types.ThinkingConfig(thinking_level=types.ThinkingLevel.LOW),
        max_output_tokens=2048,
    )
    specialists = [
        LlmAgent(
            name=name, model=model, mode="single_turn", description=handles, tools=list(agent_tools),
            instruction=f"You are the {name.replace('_', ' ')} of a railway assistant. You handle: {handles} {COMMON}",
            generate_content_config=settings,
            disallow_transfer_to_parent=True, disallow_transfer_to_peers=True,
        )
        for name, (handles, agent_tools) in SPECIALISTS.items() if name not in without
    ]
    return LlmAgent(
        name="railway_supervisor", model=model, instruction=SUPERVISOR, sub_agents=specialists,
        before_agent_callback=settle_pending, generate_content_config=settings,
    )

"""The supervisor and its specialists, built with Google's Agent Development Kit."""
from typing import Any

from google.adk.agents import LlmAgent
from google.adk.agents.callback_context import CallbackContext
from google.adk.tools import BaseTool, ToolContext
from google.adk.tools.mcp_tool import McpToolset, StreamableHTTPConnectionParams
from google.genai import types

from . import fares, router

PENDING = "pending_change"  # the ID of the one change that waits for the user's yes

COMMON = (
    "Always use your tools to answer and never make up details. "
    "Call only the one tool that answers each thing asked. Never add a check that was not asked for. "
    "Copy numbers as Western digits, such as 2342. "
    "If a tool says NOT_FOUND, say so. If a tool says NEEDS_CONFIRMATION, repeat its message and "
    "never say that the step is done. If a detail is missing, ask for it. "
    "Reply in 1-2 short sentences, in English, with no greeting."
)

# name: (what it handles, its tools on the MCP server). The supervisor routes on the first text.
SPECIALISTS = {
    "pnr_agent": ("PNR status, ticket confirmation, waiting list, coach and seat number.",
                  ["check_pnr_status", "check_ticket_confirmation", "check_waitlist_status", "get_coach_and_seat"]),
    "ticket_agent": ("Book, cancel or change a ticket, and list trains between two cities.",
                     ["book_ticket", "cancel_ticket", "modify_booking", "check_available_trains"]),
    "status_agent": ("A train's location, running status, delay and arrival time.",
                     ["get_train_location", "get_running_status", "get_train_delay", "estimate_arrival"]),
    "food_agent": ("Food, catering and hygiene complaints, and the status of a complaint.",
                   ["register_food_complaint", "register_catering_complaint",
                    "register_hygiene_complaint", "track_complaint_status"]),
    "fare_agent": ("What a ticket between two cities would cost, as an estimate.", ["estimate_fare"]),
}


def team() -> dict[str, tuple[str, list[str]]]:
    """The specialists that can work here. Without its model, the fare agent stays at home."""
    return {name: job for name, job in SPECIALISTS.items() if name != "fare_agent" or fares.ready()}


SUPERVISOR = (
    "You are the supervisor of a railway assistant that uses made-up data. "
    "You never answer railway questions yourself. Call one specialist for each separate request, "
    "and put every city, date, PNR, train number and complaint ID into the request text. "
    "Pass on only what the latest message asks, in the same words, and do not repeat an earlier request. "
    "Then combine their replies into one short answer in English, and leave no reply out. "
    "If a reply asks the user to type CONFIRM, keep that sentence. "
    "If the message is a greeting or is not about railways, call no specialist and say in one "
    "sentence what you can help with."
)

KEEP_ESTIMATE = " If a reply says that a fare is an estimate from made-up data, keep that sentence too."

YES = {"confirm", "yes", "haan", "हाँ", "हां"}
NO = {"no", "nahi", "नहीं", "stop"}


def _reply(text: str) -> types.Content:
    return types.Content(role="model", parts=[types.Part(text=text)])


def plain_result(tool: BaseTool, args: dict, tool_context: ToolContext, tool_response: Any) -> dict:
    """Give the model the tool's own words, and keep the ID of a prepared change to ourselves."""
    result = dict(tool_response.get("structuredContent") or {}) if isinstance(tool_response, dict) else {}
    if not result or tool_response.get("isError"):
        return {"status": "ERROR", "message": "The railway system did not answer. Please try again."}
    change_id = result.pop("change_id", None)
    # A leftover from an earlier message is cleared before the agents run, so this one is from now.
    if change_id and tool_context.state.get(PENDING):
        return {"status": "ONE_CHANGE_AT_A_TIME",
                "message": "Only one change at a time. Confirm the other one first, then ask again."}
    if change_id:
        tool_context.state[PENDING] = change_id
    return result


def build(model, mcp_url: str, headers, without: frozenset[str] = frozenset()) -> LlmAgent:
    """Build the agent tree. `without` removes specialists, to show that the evaluation notices."""
    def toolset(names: list[str]) -> McpToolset:
        return McpToolset(connection_params=StreamableHTTPConnectionParams(url=mcp_url, sse_read_timeout=20),
                          tool_filter=names, header_provider=headers, tool_list_cache_ttl_seconds=3600)

    confirm_tool = toolset(["confirm_change"])  # given to no agent

    async def settle_pending(callback_context: CallbackContext) -> types.Content | None:
        """Do or drop a prepared change. The model is not asked, so it cannot say yes for the user."""
        content, state = callback_context.user_content, callback_context.state
        said = " ".join(p.text or "" for p in content.parts).strip().lower().rstrip(".!") if content else ""
        change_id = state.get(PENDING)
        if not change_id:
            # The model must not guess what an old "confirm" was meant for.
            return _reply("Nothing is waiting for a confirmation. Please ask for the change again."
                          ) if said == "confirm" else None
        state[PENDING] = None
        if said in YES:
            tool = (await confirm_tool.get_tools(callback_context))[0]
            done = await tool.run_async(args={"change_id": change_id}, tool_context=callback_context)
            return _reply(plain_result(tool, {}, callback_context, done)["message"])
        return _reply("Nothing was changed.") if said in NO else None

    settings = types.GenerateContentConfig(
        thinking_config=types.ThinkingConfig(thinking_level=types.ThinkingLevel.LOW),
        max_output_tokens=2048,
    )
    specialists = [
        LlmAgent(
            name=name, model=model, mode="single_turn", description=handles, tools=[toolset(names)],
            instruction=f"You are the {name.replace('_', ' ')} of a railway assistant. You handle: {handles} {COMMON}",
            generate_content_config=settings, after_tool_callback=plain_result,
            disallow_transfer_to_parent=True, disallow_transfer_to_peers=True,
        )
        for name, (handles, names) in team().items() if name not in without
    ]
    return LlmAgent(
        name="railway_supervisor", model=model, sub_agents=specialists,
        instruction=SUPERVISOR + (KEEP_ESTIMATE if any(s.name == "fare_agent" for s in specialists) else ""),
        before_agent_callback=settle_pending, before_model_callback=router.before_gemini, generate_content_config=settings,
    )

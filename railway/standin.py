"""A rule-based stand-in for the AI model, so the demo runs with no Google account.

It answers through the same interface as Gemini: it reads the request that the framework built,
asks for the agents or tools offered there, and words their results. It tests everything around
the model. It says nothing about how well Gemini will understand real questions.
"""
import re
from collections.abc import AsyncGenerator

from google.adk.models import BaseLlm, LlmRequest, LlmResponse
from google.genai import types

from . import dummy

HELP = "I can help with PNR status, tickets, train running status, fares and food complaints."
CITIES = rf"\b({'|'.join(city.lower() for city in dummy.CITIES)}|goa)\b"
HINDI = {"पटना": "patna", "दिल्ली": "delhi", "मुंबई": "mumbai", "ट्रेन": "train", "कहाँ": "where",
         "कहां": "where", "टिकट": "ticket", "रद्द": "cancel", "बुक": "book", "से": "to", "और": "and",
         "खाना": "food", "शिकायत": "complaint", "सीट": "seat", "लेट": "late", "किराया": "fare", "स्लीपर": "sleeper",
         "पीएनआर": "pnr"}


def _plain(text: str) -> str:
    for word, english in HINDI.items():
        text = text.replace(word, english)
    return text.lower()


def _find(pattern: str, text: str) -> str:
    match = re.search(pattern, text)
    return match.group(1) if match else ""


def _agent_for(text: str) -> str | None:
    if re.search(r"complain|food|meal|hygien|catering|stale|\bc\d{4}\b", text):
        return "food_agent"
    if re.search(r"\bpnr\b|waitlist|waiting list|coach|\bseat\b", text):
        return "pnr_agent"
    if re.search(r"\bfare|\bcost|\bprice|how much", text):
        return "fare_agent"
    if re.search(r"\bbook|cancel|ticket|trains (?:from|between)|reschedule", text):
        return "ticket_agent"
    if re.search(r"\btrain\b|\blate\b|delay|arriv|running|\b1\d{4}\b", text):
        return "status_agent"
    return None


def _calls_for(text: str, offered: set[str]) -> list[tuple[str, dict]]:
    """Choose agents (for the supervisor) or tools (for a specialist) from those on offer."""
    plain = _plain(text)
    if any(name.endswith("_agent") for name in offered):
        calls = []
        for part in re.split(r"\band\b|;|\?|\.\s", plain):
            agent = _agent_for(part)
            if agent and calls and calls[-1][0] == agent and not re.search(r"\d{4}", part):
                calls[-1][1]["request"] += " and" + part  # "where is 12301 and how late is it"
            elif agent:
                calls.append((agent, {"request": part.strip()}))
        return [c for c in calls if c[0] in offered]

    pnr, train = _find(r"\b(\d{4})\b", plain), _find(r"\b(1\d{4})\b", plain)
    cities = re.findall(CITIES, plain)
    route = {"from_city": cities[0].title(), "to_city": cities[1].title()} if len(cities) > 1 else {}
    date = _find(r"(\d{4}-\d{2}-\d{2})", plain)
    wanted: list[tuple[str, dict]] = []
    if "check_pnr_status" in offered and pnr:
        name = ("get_coach_and_seat" if re.search(r"coach|seat", plain) else
                "check_waitlist_status" if "wait" in plain else
                "check_ticket_confirmation" if "confirmed" in plain else "check_pnr_status")
        wanted.append((name, {"pnr": pnr}))
    elif "book_ticket" in offered:
        if "cancel" in plain and train:
            wanted.append(("cancel_ticket", {"ticket_id": train}))
        elif re.search(r"move|change|reschedule", plain) and train and date:
            wanted.append(("modify_booking", {"ticket_id": train, "new_date": date}))
        elif route and date:
            name = "book_ticket" if re.search(r"\bbook", plain) else "check_available_trains"
            wanted.append((name, {**route, "date": date}))
    elif "get_train_location" in offered and train:
        if cities and re.search(r"arriv|reach", plain):
            station = "New Delhi" if cities[0] == "delhi" else cities[0].title()
            wanted.append(("estimate_arrival", {"train_number": train, "station": station}))
        if "where" in plain or "location" in plain:
            wanted.append(("get_train_location", {"train_number": train}))
        if re.search(r"late|delay", plain):
            wanted.append(("get_train_delay", {"train_number": train}))
        if not wanted:
            wanted.append(("get_running_status", {"train_number": train}))
    elif "estimate_fare" in offered and route:
        kind = ("sleeper" if "sleeper" in plain else "1A" if re.search(r"\b1a\b|first", plain) else
                "2A" if re.search(r"\b2a\b|2 tier", plain) else "3A")
        wanted.append(("estimate_fare", {**route, "travel_class": kind, **({"date": date} if date else {})}))
    elif "track_complaint_status" in offered:
        complaint = _find(r"\b(c\d{4})\b", plain).upper()
        if complaint:
            wanted.append(("track_complaint_status", {"complaint_id": complaint}))
        elif pnr:
            kind = ("hygiene" if re.search(r"hygien|dirty", plain) else
                    "catering" if re.search(r"catering|staff", plain) else "food")
            wanted.append((f"register_{kind}_complaint", {"pnr": pnr, "details": text}))
    return [c for c in wanted if c[0] in offered]


def _say(result: dict) -> str:
    if "result" in result:  # a specialist's reply, already worded
        return str(result["result"])
    if "message" in result:
        return result["message"]
    return ", ".join(
        f"{key.replace('_', ' ')}: {', '.join(value) if isinstance(value, list) else value}"
        for key, value in result.items()) + "."


class StandIn(BaseLlm):
    model: str = "stand-in"

    async def generate_content_async(
        self, llm_request: LlmRequest, stream: bool = False
    ) -> AsyncGenerator[LlmResponse, None]:
        offered = {f.name for tool in llm_request.config.tools or [] for f in tool.function_declarations or []}
        contents = llm_request.contents
        start = max(i for i, c in enumerate(contents) if c.role == "user" and any(p.text for p in c.parts))
        question = " ".join(p.text for p in contents[start].parts if p.text)
        results = [p.function_response.response for c in contents[start:] for p in c.parts if p.function_response]
        calls = [] if results else _calls_for(question, offered)
        if calls:
            parts = [types.Part(function_call=types.FunctionCall(name=n, args=a)) for n, a in calls]
        elif results:
            parts = [types.Part(text=" ".join(_say(r) for r in results))]
        elif "pnr_agent" in offered or "food_agent" in offered:
            parts = [types.Part(text=HELP)]
        else:
            parts = [types.Part(text="Please give the missing detail, such as the number, the two cities or the date.")]
        words = sum(len((p.text or "").split()) for c in contents for p in c.parts)
        yield LlmResponse(
            content=types.Content(role="model", parts=parts),
            usage_metadata=types.GenerateContentResponseUsageMetadata(
                prompt_token_count=words, candidates_token_count=len(parts), total_token_count=words + len(parts)),
        )

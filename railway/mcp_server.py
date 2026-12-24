"""The railway system, offered to the agents as an MCP server with 17 tools and one confirm tool.

It listens inside the app's own container only. It keeps the tickets, so the agents can read and
prepare things but cannot change one: `confirm_change` is called by our code after the user types
"confirm", and it is never shown to the AI model.
"""
import threading
import time
import uuid
from collections import OrderedDict
from datetime import UTC, datetime, timedelta
from functools import cache
from typing import Any, Literal

import uvicorn
from mcp.server import MCPServer
from mcp.server.mcpserver import Context

from . import dummy, fares, store

CHAT_HEADER = "x-railway-chat"  # set by our code, so the model cannot choose whose tickets it sees
STAFF_HEADER = "x-railway-staff"  # set by our code too, after sign-in
CHANGE_LIVES_SECONDS = 600
MAX_CHATS = 500
ESTIMATE = "This is an estimate from made-up data, not a real fare."
INDIA = timedelta(hours=5, minutes=30)

server = MCPServer("railway", instructions="Made-up railway data for a demo.", log_level="WARNING")
_chats: OrderedDict[str, dict] = OrderedDict()


def tickets(chat: str) -> dict[str, dict]:
    """The tickets of one conversation. Every new one starts with a copy of the demo ticket."""
    return _chat(chat)["tickets"]


def _chat(chat: str) -> dict:
    if chat not in _chats:
        _chats[chat] = {"tickets": {k: dict(v) for k, v in dummy.TICKETS.items()}, "complaints": {}, "changes": {}}
        while len(_chats) > MAX_CHATS:
            _chats.popitem(last=False)
    _chats.move_to_end(chat)
    return _chats[chat]


def _of(ctx: Context) -> dict:
    chat = (ctx.headers or {}).get(CHAT_HEADER)
    if not chat:
        raise ValueError("No conversation was given")
    return _chat(chat)


def _not_found(kind: str, value: str) -> dict[str, Any]:
    return {"status": "NOT_FOUND", "message": f"No {kind} {value} in the demo data."}


def _route(from_city: str, to_city: str) -> dict | None:
    return store.find("routes", f"{from_city.strip()}-{to_city.strip()}".lower().replace("new delhi", "delhi"))


# PNR tools
@server.tool()
def check_pnr_status(pnr: str) -> dict[str, Any]:
    """Get the current booking status, train and travel date for a PNR number. It does not give the seat."""
    row = store.find("pnrs", pnr)
    return {"pnr": pnr, **{k: row[k] for k in ("status", "train", "date")}} if row else _not_found("PNR", pnr)


@server.tool()
def check_ticket_confirmation(pnr: str) -> dict[str, Any]:
    """Check whether the ticket for a PNR number is confirmed."""
    row = store.find("pnrs", pnr)
    return {"pnr": pnr, "confirmed": row["status"] == "CONFIRMED"} if row else _not_found("PNR", pnr)


@server.tool()
def check_waitlist_status(pnr: str) -> dict[str, Any]:
    """Get the waiting list position for a PNR number. Position 0 means not waitlisted."""
    row = store.find("pnrs", pnr)
    return {"pnr": pnr, "waitlist_position": row["waitlist_position"]} if row else _not_found("PNR", pnr)


@server.tool()
def get_coach_and_seat(pnr: str) -> dict[str, Any]:
    """Get the coach and seat number for a PNR number. It needs no other check first."""
    row = store.find("pnrs", pnr)
    if not row:
        return _not_found("PNR", pnr)
    if not row["coach"]:
        return {"pnr": pnr, "status": "NOT_ASSIGNED", "message": "No seat yet. The ticket is waitlisted."}
    return {"pnr": pnr, "coach": row["coach"], "seat": row["seat"]}


# Ticket tools
def _prepare(chat: dict, action: str, summary: str, **args: str) -> dict[str, Any]:
    change_id = uuid.uuid4().hex
    now = time.monotonic()
    chat["changes"] = {k: c for k, c in chat["changes"].items() if now - c["at"] < CHANGE_LIVES_SECONDS}
    chat["changes"][change_id] = {"action": action, "args": args, "at": now, "summary": summary}
    return {"status": "NEEDS_CONFIRMATION", "message": f"{summary} Type CONFIRM to go ahead.", "change_id": change_id}


def _active(chat: dict, ticket_id: str) -> bool:
    return chat["tickets"].get(ticket_id, {}).get("status") == "BOOKED"


@server.tool()
def book_ticket(from_city: str, to_city: str, date: str, ctx: Context) -> dict[str, Any]:
    """Prepare a ticket booking between two cities on a date (YYYY-MM-DD). The user must confirm it."""
    if not _route(from_city, to_city):
        return _not_found("train for", f"{from_city} to {to_city}")
    return _prepare(_of(ctx), "book", f"Book {from_city} to {to_city} on {date}.",
                    from_city=from_city, to_city=to_city, date=date)


@server.tool()
def cancel_ticket(ticket_id: str, ctx: Context) -> dict[str, Any]:
    """Prepare the cancellation of an existing ticket. The user must confirm it."""
    if not _active(_of(ctx), ticket_id):
        return _not_found("active ticket", ticket_id)
    return _prepare(_of(ctx), "cancel", f"Cancel ticket {ticket_id}.", ticket_id=ticket_id)


@server.tool()
def modify_booking(ticket_id: str, new_date: str, ctx: Context) -> dict[str, Any]:
    """Prepare a new travel date (YYYY-MM-DD) for an existing ticket. The user must confirm it."""
    if not _active(_of(ctx), ticket_id):
        return _not_found("active ticket", ticket_id)
    return _prepare(_of(ctx), "modify", f"Move ticket {ticket_id} to {new_date}.",
                    ticket_id=ticket_id, new_date=new_date)


@server.tool()
def check_available_trains(from_city: str, to_city: str, date: str) -> dict[str, Any]:
    """List trains available between two cities on a date (YYYY-MM-DD)."""
    route = _route(from_city, to_city)
    if not route:
        return _not_found("train for", f"{from_city} to {to_city}")
    return {"from": from_city, "to": to_city, "date": date, "trains": route["trains"]}


# Fare tool
@server.tool()
def estimate_fare(from_city: str, to_city: str, travel_class: Literal["sleeper", "3A", "2A", "1A"],
                  date: str = "") -> dict[str, Any]:
    """Estimate the fare between two cities in one class, on a date (YYYY-MM-DD) if there is one.

    3A is AC 3 tier, 2A is AC 2 tier and 1A is AC first class. It is an estimate from made-up data, so say that too.
    """
    route = _route(from_city, to_city)
    if not route:
        return _not_found("train for", f"{from_city} to {to_city}")
    days = 30  # with no date, the usual fare
    if date:
        try:
            days = (datetime.strptime(date, "%Y-%m-%d").date() - (datetime.now(UTC) + INDIA).date()).days
        except ValueError:
            return {"status": "WRONG_DATE", "message": "Please give the date as year-month-day, such as 2027-01-25."}
    if not 0 <= days <= 365:
        return {"status": "WRONG_DATE", "message": "I can only estimate a fare for a day in the next year."}
    fare = fares.estimate(route["km"], travel_class, days)
    return {"from": from_city, "to": to_city, "class": travel_class, "km": route["km"], "estimated_fare_rupees": fare,
            "message": f"{from_city} to {to_city} in {travel_class} would cost about ₹{fare}. {ESTIMATE}"}


def waiting(chat: str, staff: bool = False) -> list[dict[str, str]]:
    """Changes that this person can say yes to. Staff also see the cancellations that others have confirmed."""
    now, found = time.monotonic(), []
    for owner, rest in list(_chats.items()):
        for change_id, change in list(rest["changes"].items()):
            mine = owner == chat and not change.get("asked")
            if now - change["at"] < CHANGE_LIVES_SECONDS and (mine or (staff and change.get("asked"))):
                found.append({"id": change_id, "summary": change["summary"], "whose": "yours" if mine else "a visitor's"})
    return found


def settle(chat: str, change_id: str, staff: bool = False) -> dict[str, Any]:
    """Do one prepared change, once. A person says yes to their own. Money goes back only when staff say yes too."""
    mine = _chat(chat)["changes"]
    asked = next((c["changes"] for c in list(_chats.values()) if c["changes"].get(change_id, {}).get("asked")), {})
    changes = mine if change_id in mine else asked if staff else {}
    change = changes.get(change_id)
    if not change or time.monotonic() - change["at"] >= CHANGE_LIVES_SECONDS:
        return {"status": "NOT_FOUND", "message": "That change is no longer waiting. Please ask for it again."}
    if change["action"] == "cancel" and not staff:
        change["asked"] = True
        return {"status": "NEEDS_STAFF", "message": "Only staff can approve a cancellation, because it pays money back. "
                                                    "Yours now waits for them for up to 10 minutes."}
    del changes[change_id]
    owner = next(c for c in list(_chats.values()) if c["changes"] is changes)
    args, tickets_ = change["args"], owner["tickets"]
    if change["action"] == "book":
        ticket_id = f"T{1001 + len(tickets_)}"
        tickets_[ticket_id] = {"from": args["from_city"], "to": args["to_city"], "date": args["date"], "status": "BOOKED"}
        done = f"Booked. Demo ticket {ticket_id}, {args['from_city']} to {args['to_city']} on {args['date']}."
    elif not _active(owner, args["ticket_id"]):
        return _not_found("active ticket", args["ticket_id"])
    elif change["action"] == "cancel":
        tickets_[args["ticket_id"]]["status"] = "CANCELLED"
        done = f"Cancelled demo ticket {args['ticket_id']}."
    else:
        tickets_[args["ticket_id"]]["date"] = args["new_date"]
        done = f"Moved demo ticket {args['ticket_id']} to {args['new_date']}."
    return {"status": "DONE", "message": done}


@server.tool()
def confirm_change(change_id: str, ctx: Context) -> dict[str, Any]:
    """Do one prepared change. For the app's own code, never for an AI model."""
    headers = ctx.headers or {}
    _of(ctx)  # refuses a call that names no conversation
    return settle(headers[CHAT_HEADER], change_id, headers.get(STAFF_HEADER) == "yes")


# Train status tools
def _train(train_number: str, **fields: str) -> dict[str, Any]:
    row = store.find("trains", train_number)
    if not row:
        return _not_found("train", train_number)
    return {"train_number": train_number, **{name: row[key] for name, key in fields.items()}}


@server.tool()
def get_train_location(train_number: str) -> dict[str, Any]:
    """Get the last station that a train passed. Use it alone for "where is the train"."""
    return _train(train_number, last_station="last_station")


@server.tool()
def get_running_status(train_number: str) -> dict[str, Any]:
    """Get whether a train is running. It gives neither the place nor the delay."""
    return _train(train_number, running_status="status")


@server.tool()
def get_train_delay(train_number: str) -> dict[str, Any]:
    """Get how many minutes late a train is."""
    return _train(train_number, delay_minutes="delay_minutes")


@server.tool()
def estimate_arrival(train_number: str, station: str) -> dict[str, Any]:
    """Estimate when a train will arrive at a station."""
    row = store.find("trains", train_number)
    eta = row and row["eta"].get(station.lower())
    if not eta:
        return _not_found("arrival time for train", f"{train_number} at {station}")
    return {"train_number": train_number, "station": station, "eta": eta}


# Food tools
def _complaint(kind: str, pnr: str, ctx: Context) -> dict[str, Any]:
    row = store.find("pnrs", pnr)
    if not row:
        return _not_found("PNR", pnr)
    filed = _of(ctx)["complaints"]
    complaint_id = f"C{2001 + len(filed)}"
    filed[complaint_id] = "REGISTERED"
    return {"complaint_id": complaint_id, "type": kind, "meal": row["meal"], "status": "REGISTERED"}


@server.tool()
def register_food_complaint(pnr: str, details: str, ctx: Context) -> dict[str, Any]:
    """Register a complaint about food quality, such as cold or stale food."""
    return _complaint("food", pnr, ctx)


@server.tool()
def register_catering_complaint(pnr: str, details: str, ctx: Context) -> dict[str, Any]:
    """Register a complaint about catering service or staff."""
    return _complaint("catering", pnr, ctx)


@server.tool()
def register_hygiene_complaint(pnr: str, details: str, ctx: Context) -> dict[str, Any]:
    """Register a complaint about dirty or unhygienic food."""
    return _complaint("hygiene", pnr, ctx)


@server.tool()
def track_complaint_status(complaint_id: str, ctx: Context) -> dict[str, Any]:
    """Get the status of an existing complaint."""
    status = _of(ctx)["complaints"].get(complaint_id) or (store.find("complaints", complaint_id) or {}).get("status")
    return {"complaint_id": complaint_id, "status": status} if status else _not_found("complaint", complaint_id)


@cache
def start() -> str:
    """Start the server once, on a free port that only this computer can reach. Returns its address."""
    app = server.streamable_http_app(stateless_http=True, json_response=True)
    running = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=0, log_level="warning"))
    threading.Thread(target=running.run, name="railway-mcp", daemon=True).start()
    for _ in range(500):
        if running.started:
            return f"http://127.0.0.1:{running.servers[0].sockets[0].getsockname()[1]}/mcp"
        time.sleep(0.02)
    raise RuntimeError("The MCP server did not start")

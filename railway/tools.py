"""The 16 mock tools, four for each specialist agent.

Booking, cancelling and changing a ticket are never done by the model. Those tools
only record what was asked, and `apply_pending` does it after the user says "confirm".
"""
from google.adk.tools import ToolContext

from . import data

PENDING = "pending_action"
TICKETS = "tickets"


def _pnr(pnr: str) -> dict | None:
    return data.PNRS.get(pnr.strip())


def _not_found(kind: str, value: str) -> dict:
    return {"status": "NOT_FOUND", "message": f"No {kind} {value} in the demo data."}


# PNR agent
def check_pnr_status(pnr: str) -> dict:
    """Get the current booking status, train and travel date for a PNR number."""
    row = _pnr(pnr)
    if not row:
        return _not_found("PNR", pnr)
    return {"pnr": pnr, **{k: row[k] for k in ("status", "train", "date")}}


def check_ticket_confirmation(pnr: str) -> dict:
    """Check whether the ticket for a PNR number is confirmed."""
    row = _pnr(pnr)
    return {"pnr": pnr, "confirmed": row["status"] == "CONFIRMED"} if row else _not_found("PNR", pnr)


def check_waitlist_status(pnr: str) -> dict:
    """Get the waiting list position for a PNR number. Position 0 means not waitlisted."""
    row = _pnr(pnr)
    return {"pnr": pnr, "waitlist_position": row["waitlist_position"]} if row else _not_found("PNR", pnr)


def get_coach_and_seat(pnr: str) -> dict:
    """Get the coach and seat number for a PNR number."""
    row = _pnr(pnr)
    if not row:
        return _not_found("PNR", pnr)
    if not row["coach"]:
        return {"pnr": pnr, "status": "NOT_ASSIGNED", "message": "No seat yet. The ticket is waitlisted."}
    return {"pnr": pnr, "coach": row["coach"], "seat": row["seat"]}


# Ticket agent
def _ask_to_confirm(tool_context: ToolContext, action: str, summary: str, **args: str) -> dict:
    # A leftover from an earlier message is cleared before the agents run, so this one is from now.
    if tool_context.state.get(PENDING):
        return {"status": "ONE_CHANGE_AT_A_TIME",
                "message": f"Not prepared: {summary} Confirm the other change first, then ask again."}
    tool_context.state[PENDING] = {"action": action, "summary": summary, "args": args}
    return {"status": "NEEDS_CONFIRMATION", "message": f"{summary} Type CONFIRM to go ahead."}


def book_ticket(from_city: str, to_city: str, date: str, tool_context: ToolContext) -> dict:
    """Prepare a ticket booking between two cities on a date (YYYY-MM-DD). The user must confirm it."""
    if (from_city.lower(), to_city.lower()) not in data.ROUTES:
        return _not_found("train for", f"{from_city} to {to_city}")
    return _ask_to_confirm(tool_context, "book", f"Book {from_city} to {to_city} on {date}.",
                           from_city=from_city, to_city=to_city, date=date)


def cancel_ticket(ticket_id: str, tool_context: ToolContext) -> dict:
    """Prepare the cancellation of an existing ticket. The user must confirm it."""
    ticket = _tickets(tool_context.state).get(ticket_id)
    if not ticket or ticket["status"] == "CANCELLED":
        return _not_found("active ticket", ticket_id)
    return _ask_to_confirm(tool_context, "cancel", f"Cancel ticket {ticket_id}.", ticket_id=ticket_id)


def modify_booking(ticket_id: str, new_date: str, tool_context: ToolContext) -> dict:
    """Prepare a new travel date (YYYY-MM-DD) for an existing ticket. The user must confirm it."""
    ticket = _tickets(tool_context.state).get(ticket_id)
    if not ticket or ticket["status"] == "CANCELLED":
        return _not_found("active ticket", ticket_id)
    return _ask_to_confirm(tool_context, "modify", f"Move ticket {ticket_id} to {new_date}.",
                           ticket_id=ticket_id, new_date=new_date)


def check_available_trains(from_city: str, to_city: str, date: str) -> dict:
    """List trains available between two cities on a date (YYYY-MM-DD)."""
    trains = data.ROUTES.get((from_city.lower(), to_city.lower()))
    if not trains:
        return _not_found("train for", f"{from_city} to {to_city}")
    return {"from": from_city, "to": to_city, "date": date, "trains": trains}


# Train status agent
def _train(train_number: str) -> dict | None:
    return data.TRAINS.get(train_number.strip())


def get_train_location(train_number: str) -> dict:
    """Get the last station that a train passed."""
    row = _train(train_number)
    return ({"train_number": train_number, "last_station": row["last_station"]}
            if row else _not_found("train", train_number))


def get_running_status(train_number: str) -> dict:
    """Get whether a train is running."""
    row = _train(train_number)
    return ({"train_number": train_number, "running_status": row["status"]}
            if row else _not_found("train", train_number))


def get_train_delay(train_number: str) -> dict:
    """Get how many minutes late a train is."""
    row = _train(train_number)
    return ({"train_number": train_number, "delay_minutes": row["delay_minutes"]}
            if row else _not_found("train", train_number))


def estimate_arrival(train_number: str, station: str) -> dict:
    """Estimate when a train will arrive at a station."""
    row = _train(train_number)
    eta = row and row["eta"].get(station.lower())
    if not eta:
        return _not_found("arrival time for train", f"{train_number} at {station}")
    return {"train_number": train_number, "station": station, "eta": eta}


# Food agent
def _complaint(kind: str, pnr: str, tool_context: ToolContext) -> dict:
    if not _pnr(pnr):
        return _not_found("PNR", pnr)
    filed = dict(tool_context.state.get("complaints") or {})
    complaint_id = f"C{2001 + len(filed)}"
    filed[complaint_id] = "REGISTERED"
    tool_context.state["complaints"] = filed
    return {"complaint_id": complaint_id, "type": kind, "status": "REGISTERED"}


def register_food_complaint(pnr: str, details: str, tool_context: ToolContext) -> dict:
    """Register a complaint about food quality, such as cold or stale food."""
    return _complaint("food", pnr, tool_context)


def register_catering_complaint(pnr: str, details: str, tool_context: ToolContext) -> dict:
    """Register a complaint about catering service or staff."""
    return _complaint("catering", pnr, tool_context)


def register_hygiene_complaint(pnr: str, details: str, tool_context: ToolContext) -> dict:
    """Register a complaint about dirty or unhygienic food."""
    return _complaint("hygiene", pnr, tool_context)


def track_complaint_status(complaint_id: str, tool_context: ToolContext) -> dict:
    """Get the status of an existing complaint."""
    known = {**data.COMPLAINTS, **(tool_context.state.get("complaints") or {})}
    if complaint_id not in known:
        return _not_found("complaint", complaint_id)
    return {"complaint_id": complaint_id, "status": known[complaint_id]}


# Confirmed changes, done in code and not by the model
def _tickets(state) -> dict:
    return dict(state.get(TICKETS) or data.TICKETS)


def apply_pending(state) -> str:
    """Do the one action that the user has just confirmed, then forget it."""
    pending = state[PENDING]
    state[PENDING] = None
    args, tickets = pending["args"], _tickets(state)
    if pending["action"] == "book":
        ticket_id = f"T{1001 + len(tickets)}"
        tickets[ticket_id] = {"from": args["from_city"], "to": args["to_city"],
                              "date": args["date"], "status": "BOOKED"}
        reply = f"Booked. Demo ticket {ticket_id}, {args['from_city']} to {args['to_city']} on {args['date']}."
    elif pending["action"] == "cancel":
        tickets[args["ticket_id"]] = {**tickets[args["ticket_id"]], "status": "CANCELLED"}
        reply = f"Cancelled demo ticket {args['ticket_id']}."
    else:
        tickets[args["ticket_id"]] = {**tickets[args["ticket_id"]], "date": args["new_date"]}
        reply = f"Moved demo ticket {args['ticket_id']} to {args['new_date']}."
    state[TICKETS] = tickets
    return reply


PNR_TOOLS = [check_pnr_status, check_ticket_confirmation, check_waitlist_status, get_coach_and_seat]
TICKET_TOOLS = [book_ticket, cancel_ticket, modify_booking, check_available_trains]
STATUS_TOOLS = [get_train_location, get_running_status, get_train_delay, estimate_arrival]
FOOD_TOOLS = [register_food_complaint, register_catering_complaint,
              register_hygiene_complaint, track_complaint_status]

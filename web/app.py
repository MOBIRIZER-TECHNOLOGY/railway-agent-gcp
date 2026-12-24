"""The test page, its API and the public MCP server. Anyone may open the page. Questions need Google sign-in."""
import asyncio
import hashlib
import hmac
import logging
import os
import uuid
from dataclasses import asdict
from pathlib import Path
from typing import Literal

from fastapi import Cookie, Depends, FastAPI, Header, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field

from railway import agents, fares, gateway, mcp_server, router, secrets, store, tracing
from railway.assistant import Assistant

from . import people, public_mcp
from .limits import DailyLimits, FirestoreCounts, MemoryCounts, MinuteLimits, setting
from .people import NotReady, Person

log = logging.getLogger("railway")
HERE = Path(__file__).parent
KEYS = ("langfuse-public-key", "langfuse-secret-key", "google-oauth-client-secret", "railway-signing-key")
TRACED = tracing.start()
assistant = Assistant()
counts = FirestoreCounts() if people.is_live() else MemoryCounts()
minute, practice, tool_minute = MinuteLimits(), MinuteLimits(everyone=60), MinuteLimits(person=30, everyone=60)
doors = MinuteLimits(person=60, everyone=60)  # the sign-in steps of MCP clients, which nobody has signed in to yet
daily = DailyLimits("questions", setting("RAILWAY_QUESTIONS_PERSON", 20), setting("RAILWAY_QUESTIONS_EVERYONE", 300), counts)
daily_tools = DailyLimits("tool calls", setting("RAILWAY_TOOL_CALLS_PERSON", 100),
                          setting("RAILWAY_TOOL_CALLS_EVERYONE", 1000), counts)


def _outside_mcp():
    """The public MCP server, or None while a setting or key that it needs is missing."""
    url, secret = os.getenv("RAILWAY_URL", "").rstrip("/"), secrets.read("google-oauth-client-secret")
    if not (url and secret and people.client_id() and secrets.read("railway-signing-key")):
        return None
    return public_mcp.build(url, public_mcp.door(url, secret), tool_minute, daily_tools
                            ).http_app(path="/mcp", stateless_http=True, json_response=True)


outside = _outside_mcp()
app = FastAPI(title="Railway assistant demo", docs_url=None, redoc_url=None, openapi_url=None,
              lifespan=outside.lifespan if outside else None)


class Question(BaseModel):
    text: str = Field(min_length=1, max_length=2000)
    pick: Literal["", "gemini", "bert"] = ""


class Change(BaseModel):
    id: str = Field(min_length=1, max_length=64)


@app.exception_handler(NotReady)
def not_ready(_: Request, missing: NotReady) -> JSONResponse:
    log.error("sign-in is not ready: %s", missing)  # the name of a setting, never its value
    return JSONResponse({"text": "Sign-in is not set up yet.", "status": "error"}, 503)


@app.exception_handler(HTTPException)
def refused(_: Request, error: HTTPException) -> JSONResponse:
    return JSONResponse({"text": error.detail, "status": {401: "signed out", 403: "not allowed"}.get(
        error.status_code, "error")}, error.status_code)


@app.middleware("http")
async def every_answer(request: Request, call_next):
    if request.url.path in ("/register", "/authorize", "/token", "/consent", "/auth/callback", "/revoke"):
        broken = doors.refusal("")
        if broken:
            return _too_many(broken)
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    return response


def person(x_sign_in: str | None = Header(default=None)) -> Person:
    who = people.signed_in(x_sign_in)
    if not who:
        raise HTTPException(401, "Please sign in with Google first.")
    return who


def staff(who: Person = Depends(person)) -> Person:
    if not who.staff:
        raise HTTPException(403, "Only staff can see this.")
    return who


def _too_many(broken: dict) -> JSONResponse:
    if broken["wait"] > 3600:
        text = f"That's all for today. The limit is {broken['rule']}. It starts again at midnight, India time."
    else:
        text = f"Too many at once. The limit is {broken['rule']}. Try again in {broken['wait']} seconds."
    return JSONResponse({"text": text, "status": "limited"}, 429, headers={"Retry-After": str(broken["wait"])})


@app.get("/")
def page() -> FileResponse:
    # Google's sign-in window needs both of these.
    return FileResponse(HERE / "index.html", headers={"Cross-Origin-Opener-Policy": "same-origin-allow-popups",
                                                      "Referrer-Policy": "no-referrer-when-downgrade"})


@app.get("/privacy")
def privacy() -> FileResponse:
    return FileResponse(HERE / "privacy.html")


@app.get("/health")
def health() -> dict:
    return {"status": "ok", "model": assistant.model, "version": os.getenv("K_REVISION", "local")}


@app.get("/api/start")
def start() -> dict:
    """What the page needs before anyone signs in. The client ID is not a secret."""
    return {"model": assistant.model, "client_id": people.client_id(), "stand_in": people.stand_in_allowed(),
            "bert": bool(router.url()), "picks_first": router.first_choice(),
            "mcp": f"{os.getenv('RAILWAY_URL', '').rstrip('/')}/mcp" if outside else ""}


@app.get("/api/me")
def me(who: Person = Depends(person)) -> dict:
    return {"role": who.role, "changes": mcp_server.waiting(who.id, who.staff)}


@app.get("/api/parts")
async def parts(_: Person = Depends(staff)) -> dict:
    """What is switched on, for staff. It never returns a key or a part of one."""
    offered = {name for _, names in agents.team().values() for name in names}
    listed = {tool.name for tool in await mcp_server.server.list_tools()}
    return {
        "mcp": {"tools": sorted(listed & offered), "kept_from_the_model": sorted(listed - offered)},
        "data": store.name(),
        "fare_model": "private service" if fares.url() else "inside the app" if fares.ready() else "off",
        "gateway": bool(gateway.url()),
        "router": {"bert": bool(router.url()), "first": router.first_choice()},
        "outside_mcp": bool(outside),
        "armor": bool(assistant.armor.template),
        "limits": [words for *_, words in minute.rules] + daily.rules,
        "counts": "Firestore" if isinstance(counts, FirestoreCounts) else "memory",
        "secrets": {name: secrets.read(name) is not None for name in KEYS},
        "langfuse": {"on": bool(tracing.langfuse_keys()), "shares_text": tracing.shares_text(),
                     "project": tracing.langfuse_project()},
        "cloud_trace": os.getenv("RAILWAY_TRACE") == "cloud",
    }


@app.post("/api/limit-test")
def limit_test(who: Person = Depends(person)):
    """Counts like a question but calls no model, so trying the limit costs nothing."""
    broken = practice.refusal(who.id)
    return _too_many(broken) if broken else {"text": "Counted.", "status": "ok"}


@app.post("/api/changes")
def approve(change: Change, who: Person = Depends(person)) -> dict:
    """A person presses Confirm. No AI model is involved."""
    return {"text": mcp_server.settle(who.id, change.id, who.staff)["message"], "status": "ok"}


@app.post("/api/ask")
async def ask(question: Question, who: Person = Depends(person), chat: str | None = Cookie(default=None)):
    left = None
    try:
        broken = minute.refusal(who.id)
        if not broken:
            broken, left = await daily.refusal(who.id)
        if broken:
            return _too_many(broken)
    except Exception as error:  # with no count there is no cap on cost, so nothing goes to the model
        log.error("counting failed: %s", type(error).__name__)
        return JSONResponse({"text": "The daily limit can't be checked right now. Please try again.",
                             "status": "error"}, 503)
    new = None if chat else uuid.uuid4().hex
    # Traces and logs only ever see this hash, and two people on one computer never share a conversation.
    session = hmac.digest((chat or new).encode(), who.id.encode(), hashlib.sha256).hex()[:32]
    try:
        body, code = asdict(await assistant.ask(question.text, session, who.id, who.staff, question.pick)), 200
    except Exception as error:  # the page gets a plain message, the log gets the type and no question text
        log.error("question failed: %s", type(error).__name__)
        body, code = {"text": "The assistant is unavailable right now.", "status": "error"}, 503
    finally:
        if TRACED:
            await asyncio.to_thread(tracing.flush)
    answer = JSONResponse({**body, "left": left}, code)
    if new:
        answer.set_cookie("chat", new, httponly=True, secure=True, samesite="strict")
    return answer


if outside:  # last, so the page's own addresses come first
    app.mount("/", outside)

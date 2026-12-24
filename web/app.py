"""The test page and its API. Cloud Run keeps it private, and API Gateway is the only public way in."""
import asyncio
import logging
import os
import uuid
from dataclasses import asdict
from hashlib import sha256
from pathlib import Path

from fastapi import Cookie, FastAPI, Header
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field

from railway import agents, mcp_server, secrets, tracing
from railway.assistant import Assistant

from .limits import Limits

log = logging.getLogger("railway")
TRACED = tracing.start()
assistant = Assistant()
limits, practice = Limits(), Limits(everyone=60, day=5000)
app = FastAPI(title="Railway assistant demo", docs_url=None, redoc_url=None, openapi_url=None)


class Question(BaseModel):
    text: str = Field(min_length=1, max_length=2000)


def _caller(key: str | None, chat: str | None) -> str:
    """Tell callers apart by their API key, or by their conversation when there is no key. Never keep the key."""
    return sha256((key or chat or "no key").encode()).hexdigest()


def _too_many(broken: dict) -> JSONResponse:
    text = f"Too many questions. The limit is {broken['rule']}. Try again in {broken['wait']} seconds."
    return JSONResponse({"text": text, "status": "limited"}, 429, headers={"Retry-After": str(broken["wait"])})


@app.get("/")
def page() -> FileResponse:
    return FileResponse(Path(__file__).with_name("index.html"))


@app.get("/health")
def health() -> dict:
    return {"status": "ok", "model": assistant.model}


@app.get("/api/parts")
async def parts() -> dict:
    """What is switched on. It never returns a key or a part of one."""
    offered = {name for _, names in agents.SPECIALISTS.values() for name in names}
    listed = {tool.name for tool in await mcp_server.server.list_tools()}
    return {
        "model": assistant.model,
        "mcp": {"tools": sorted(listed & offered), "kept_from_the_model": sorted(listed - offered)},
        "armor": bool(assistant.armor.template),
        "limits": [words for *_, words in limits.rules],
        "secrets": {name: secrets.read(name) is not None for name in ("langfuse-public-key", "langfuse-secret-key")},
        "langfuse": {"on": bool(tracing.langfuse_keys()), "shares_text": tracing.shares_text(),
                     "project": tracing.langfuse_project()},
        "cloud_trace": os.getenv("RAILWAY_TRACE") == "cloud",
    }


@app.post("/api/limit-test")
def limit_test(x_api_key: str | None = Header(default=None), chat: str | None = Cookie(default=None)):
    """Counts like a question but calls no model, so trying the limit costs nothing."""
    broken = practice.refusal(_caller(x_api_key, chat))
    return _too_many(broken) if broken else {"text": "Counted.", "status": "ok"}


@app.post("/api/ask")
async def ask(question: Question, x_api_key: str | None = Header(default=None),
              chat: str | None = Cookie(default=None)):
    broken = limits.refusal(_caller(x_api_key, chat))
    if broken:
        return _too_many(broken)
    new = None if chat else uuid.uuid4().hex
    # The cookie opens the conversation, so traces and logs only ever see its hash.
    session = sha256((chat or new).encode()).hexdigest()[:32]
    try:
        body, code = asdict(await assistant.ask(question.text, session)), 200
    except Exception as error:  # the page gets a plain message, the log gets the type and no question text
        log.error("question failed: %s", type(error).__name__)
        body, code = {"text": "The assistant is unavailable right now.", "status": "error"}, 503
    finally:
        if TRACED:
            await asyncio.to_thread(tracing.flush)
    answer = JSONResponse(body, code)
    if new:
        answer.set_cookie("chat", new, httponly=True, secure=True, samesite="strict")
    return answer

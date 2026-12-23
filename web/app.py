"""The demo page and its API. Cloud Run keeps it private: only people you invite can open it."""
import asyncio
import logging
import time
import uuid
from collections import deque
from dataclasses import asdict
from pathlib import Path

from fastapi import Cookie, FastAPI, Response
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field

from railway import tracing
from railway.assistant import Assistant

LIMIT_PER_MINUTE = 30
log = logging.getLogger("railway")
TRACED = tracing.start()
assistant = Assistant()
app = FastAPI(title="Railway assistant demo", docs_url=None, redoc_url=None, openapi_url=None)
recent: deque[float] = deque()


class Question(BaseModel):
    text: str = Field(min_length=1, max_length=2000)


@app.get("/")
def page() -> FileResponse:
    return FileResponse(Path(__file__).with_name("index.html"))


@app.get("/health")
def health() -> dict:
    return {"status": "ok", "model": assistant.model}


@app.post("/api/ask")
async def ask(question: Question, response: Response, chat: str | None = Cookie(default=None)):
    now = time.monotonic()
    while recent and now - recent[0] >= 60:
        recent.popleft()
    if len(recent) >= LIMIT_PER_MINUTE:
        return JSONResponse({"text": "Too many questions. Try again in a minute.", "status": "error"}, 429)
    recent.append(now)
    if not chat:
        chat = uuid.uuid4().hex
        response.set_cookie("chat", chat, httponly=True, samesite="strict")
    try:
        reply = await assistant.ask(question.text, chat)
    except Exception as error:  # the page gets a plain message, the log gets the type and no question text
        log.error("question failed: %s", type(error).__name__)
        return JSONResponse({"text": "The assistant is unavailable right now.", "status": "error"}, 503)
    finally:
        if TRACED:
            await asyncio.to_thread(tracing.flush)
    return asdict(reply)

"""One door in front of Gemini, for every app of ours: limits, a daily budget, a log, and a switch of models.

Cloud Run lets only our own apps in. The gateway calls Gemini with its own account, so an app needs no
right to use Gemini, and can't go around the limits. It notes counts and costs, and never a word of
what was asked or answered.

  GATEWAY_SWAP={"gemini-3.5-flash-lite": "gemini-3.6-flash"}   answers with another model, with no change to any app
  GATEWAY_BACKUP=gemini-3.6-flash    is asked once when the first model is overloaded or down
  GATEWAY_MINUTE=60                  calls a minute for each app
  GATEWAY_DAY_DOLLARS=1              the budget of all apps together for one day
"""
import base64
import json
import logging
import os
import threading
import time
from collections import defaultdict, deque

import google.auth
import google.auth.transport.requests
import httpx
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response

PRICES = {  # US dollars for a million tokens in and out, from Google's price page, December 2026
    "gemini-3.5-flash-lite": (0.30, 2.50),
    "gemini-3.6-flash": (1.50, 7.50),
}
TRY_ANOTHER = {429, 500, 502, 503, 504}
MOST_BYTES = 1_000_000

log = logging.getLogger("gateway")
logging.basicConfig(level=logging.WARNING, format="%(message)s")
log.setLevel(logging.INFO)
app = FastAPI(title="LLM gateway", docs_url=None, redoc_url=None, openapi_url=None)
gemini = httpx.AsyncClient(timeout=60)
calls: dict[str, deque[float]] = defaultdict(deque)
today = {"day": "", "calls": 0, "tokens_in": 0, "tokens_out": 0, "dollars": 0.0}
_account, _lock = None, threading.Lock()


def access() -> str:
    """The gateway's own short-lived pass for Gemini."""
    global _account
    with _lock:
        _account = _account or google.auth.default(scopes=["https://www.googleapis.com/auth/cloud-platform"])[0]
        if not _account.valid:
            _account.refresh(google.auth.transport.requests.Request())
        return _account.token


def caller(request: Request) -> str:
    """Which of our apps is asking. Cloud Run has checked the pass before the request gets here."""
    parts = request.headers.get("authorization", "").split(".")
    try:
        name = json.loads(base64.urlsafe_b64decode(parts[1] + "=" * (-len(parts[1]) % 4)))["email"].split("@")[0]
        return name.replace("\r", "").replace("\n", "")  # nobody may write lines of their own into the log
    except (AttributeError, IndexError, KeyError, TypeError, ValueError):
        return "unknown"


def refuse(code: int, why: str) -> JSONResponse:
    """In the shape of Google's own errors, so the app's Gemini library understands it."""
    return JSONResponse({"error": {"code": code, "message": why, "status": "RESOURCE_EXHAUSTED" if code == 429 else
                                   "INVALID_ARGUMENT"}}, code)


def limit(who: str) -> str | None:
    day, now = time.strftime("%Y-%m-%d", time.gmtime()), time.monotonic()
    if today["day"] != day:
        today.update(day=day, calls=0, tokens_in=0, tokens_out=0, dollars=0.0)
    if today["dollars"] >= float(os.getenv("GATEWAY_DAY_DOLLARS", "1")):
        return "The gateway's budget for today is used up."
    recent = calls[who]
    while recent and now - recent[0] > 60:
        recent.popleft()
    if len(recent) >= int(os.getenv("GATEWAY_MINUTE", "60")):
        return "Too many calls in a minute from this app."
    recent.append(now)
    return None


async def ask(model: str, body: bytes) -> httpx.Response:
    project, place = os.environ["GOOGLE_CLOUD_PROJECT"], os.getenv("GOOGLE_CLOUD_LOCATION", "global")
    host = os.getenv("GATEWAY_GEMINI", "https://aiplatform.googleapis.com")
    return await gemini.post(
        f"{host}/v1beta1/projects/{project}/locations/{place}/publishers/google/models/{model}:generateContent",
        content=body, headers={"Authorization": f"Bearer {access()}", "Content-Type": "application/json"})


@app.get("/health")
def health() -> dict:
    return {"status": "ok", "swap": json.loads(os.getenv("GATEWAY_SWAP", "{}")), "backup": os.getenv("GATEWAY_BACKUP", ""),
            "today": {**today, "dollars": round(today["dollars"], 4)}}


@app.post("/{_:path}/models/{model}:generateContent")
async def generate(model: str, request: Request) -> Response:
    who, began = caller(request), time.perf_counter()
    wanted = json.loads(os.getenv("GATEWAY_SWAP", "{}")).get(model, model)
    chosen = next((known for known in PRICES if known == wanted), None)  # our own list's word, never the caller's
    if not chosen:
        return refuse(400, "This model is not on the gateway's list.")
    body = await request.body()
    if len(body) > MOST_BYTES:
        return refuse(400, "This request is too large.")
    why = limit(who)
    if why:
        log.info(json.dumps({"caller": who, "model": chosen, "status": 429, "why": why}))
        return refuse(429, why)
    answer = await ask(chosen, body)
    backup = os.getenv("GATEWAY_BACKUP", "")
    if answer.status_code in TRY_ANOTHER and backup in PRICES and backup != chosen:
        chosen, answer = backup, await ask(backup, body)
    used = answer.json().get("usageMetadata", {}) if answer.status_code == 200 else {}
    given = used.get("promptTokenCount", 0)
    made = used.get("totalTokenCount", 0) - given
    dollars = (given * PRICES[chosen][0] + made * PRICES[chosen][1]) / 1e6
    for name, value in (("calls", 1), ("tokens_in", given), ("tokens_out", made), ("dollars", dollars)):
        today[name] += value
    log.info(json.dumps({"caller": who, "model": chosen, "switched": chosen != model, "status": answer.status_code,
                         "tokens_in": given, "tokens_out": made, "dollars": round(dollars, 6),
                         "milliseconds": round((time.perf_counter() - began) * 1000)}))
    return Response(answer.content, answer.status_code, {"x-gateway-model": chosen}, "application/json")

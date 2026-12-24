"""The app, its LLM gateway and a fake Gemini, one behind the other. No Google account."""
import asyncio
import base64
import json
from types import SimpleNamespace

import google.auth
import httpx
import pytest
from google.oauth2.credentials import Credentials

from railway import gateway, private
from railway.assistant import Assistant
from services.gateway import app as door

LITE, FLASH = "gemini-3.5-flash-lite", "gemini-3.6-flash"
PASS = "x." + base64.urlsafe_b64encode(json.dumps({"email": "railway-app@example.com"}).encode()).decode().rstrip("=") + ".x"


@pytest.fixture
def fake(monkeypatch):
    """Gemini as the gateway sees it. `down` lists the models that are overloaded."""
    seen = SimpleNamespace(models=[], passes=[], down=[])

    def answer(request):
        name = request.url.path.split("/models/")[1].split(":")[0]
        seen.models.append(name)
        seen.passes.append(request.headers["authorization"])
        if name in seen.down:
            return httpx.Response(503, json={"error": {"code": 503, "message": "busy", "status": "UNAVAILABLE"}})
        body = json.loads(request.content)
        offered = [f["name"] for t in body.get("tools", []) for f in t["functionDeclarations"]]
        if any("functionResponse" in p for c in body["contents"] for p in c["parts"]):
            part = {"text": "PNR 2342 is confirmed."}
        elif "pnr_agent" in offered:
            part = {"functionCall": {"name": "pnr_agent", "args": {"request": "Status of PNR 2342"}}}
        else:
            part = {"functionCall": {"name": "check_pnr_status", "args": {"pnr": "2342"}}}
        return httpx.Response(200, json={
            "candidates": [{"content": {"role": "model", "parts": [part]}, "finishReason": "STOP"}],
            "usageMetadata": {"promptTokenCount": 1000, "candidatesTokenCount": 100, "totalTokenCount": 1100}})

    monkeypatch.setattr(door, "gemini", httpx.AsyncClient(transport=httpx.MockTransport(answer)))
    monkeypatch.setattr(door, "access", lambda: "the gateway's own pass")
    monkeypatch.setattr(google.auth, "default", lambda **_: (Credentials("the app's key"), "demo"))
    monkeypatch.setattr(private, "identity", lambda _: PASS)
    for name, value in {"GOOGLE_GENAI_USE_ENTERPRISE": "TRUE", "GOOGLE_CLOUD_PROJECT": "demo",
                        "GOOGLE_CLOUD_LOCATION": "global", "RAILWAY_GATEWAY_URL": "https://gateway.example"}.items():
        monkeypatch.setenv(name, value)
    real = httpx.AsyncClient
    monkeypatch.setattr(gateway.httpx, "AsyncClient", lambda **given: real(
        transport=httpx.ASGITransport(door.app), **given))
    door.calls.clear()
    door.today.update(day="", dollars=0.0, calls=0)
    return seen


def ask():
    return asyncio.run(Assistant(LITE).ask("PNR status for 2342", "s"))


def test_every_call_goes_through_the_gateway_with_the_right_passes(fake, caplog):
    caplog.set_level("INFO", logger="gateway")
    reply = ask()
    assert reply.text == "PNR 2342 is confirmed." and reply.model_calls == 4 and fake.models == [LITE] * 4
    assert set(fake.passes) == {"Bearer the gateway's own pass"}  # the app's key goes nowhere
    assert door.today["calls"] == 4 and round(door.today["dollars"], 6) == round(4 * (1000 * 0.3 + 100 * 2.5) / 1e6, 6)
    lines = [json.loads(r.message) for r in caplog.records if r.name == "gateway"]
    assert {line["caller"] for line in lines} == {"railway-app"} and "2342" not in caplog.text


def test_a_model_is_switched_without_a_change_to_the_app(fake, monkeypatch):
    monkeypatch.setenv("GATEWAY_SWAP", json.dumps({LITE: FLASH}))
    assert ask().text and set(fake.models) == {FLASH}


def test_the_backup_answers_when_the_first_model_is_down(fake, monkeypatch):
    monkeypatch.setenv("GATEWAY_BACKUP", FLASH)
    fake.down.append(LITE)
    assert ask().text == "PNR 2342 is confirmed." and fake.models[:2] == [LITE, FLASH]


@pytest.mark.parametrize("rule", [{"GATEWAY_MINUTE": "0"}, {"GATEWAY_DAY_DOLLARS": "0"}])
def test_past_a_limit_nothing_reaches_gemini(fake, monkeypatch, rule):
    for name, value in rule.items():
        monkeypatch.setenv(name, value)
    with pytest.raises(Exception, match=r"429|budget|Too many"):
        ask()
    assert fake.models == []

"""The real Gemini client, talking to a small fake server on this computer. No Google account."""
import asyncio
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import google.auth
from google.adk.models import Gemini
from google.oauth2.credentials import Credentials

from railway.assistant import Assistant

MODEL = "gemini-3.5-flash-lite"


def test_requests_to_gemini_are_well_formed(monkeypatch):
    seen = []

    class Fake(BaseHTTPRequestHandler):
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            seen.append(body)
            offered = [f["name"] for t in body.get("tools", []) for f in t["functionDeclarations"]]
            if any("functionResponse" in p for c in body["contents"] for p in c["parts"]):
                part = {"text": "PNR 2342 is confirmed."}
            elif "pnr_agent" in offered:
                part = {"functionCall": {"name": "pnr_agent", "args": {"request": "Status of PNR 2342"}}}
            else:
                part = {"functionCall": {"name": "check_pnr_status", "args": {"pnr": "2342"}}}
            answer = json.dumps({
                "candidates": [{"content": {"role": "model", "parts": [part]}, "finishReason": "STOP"}],
                "usageMetadata": {"promptTokenCount": 10, "candidatesTokenCount": 5, "totalTokenCount": 15}}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(answer)))
            self.end_headers()
            self.wfile.write(answer)

        def log_message(self, *_):
            pass

    server = HTTPServer(("127.0.0.1", 0), Fake)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setenv("GOOGLE_GENAI_USE_ENTERPRISE", "TRUE")
    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", "demo-project")
    monkeypatch.setenv("GOOGLE_CLOUD_LOCATION", "global")
    monkeypatch.setattr(google.auth, "default", lambda **_: (Credentials("fake-token"), "demo-project"))
    gemini = Gemini(model=MODEL, base_url=f"http://127.0.0.1:{server.server_port}")
    try:
        reply = asyncio.run(Assistant(gemini).ask("PNR status for 2342", "s"))
    finally:
        server.shutdown()

    assert reply.text == "PNR 2342 is confirmed." and reply.model_calls == 4
    assert [s["calls"] for s in reply.steps] == ["pnr_agent", "check_pnr_status"]
    first = seen[0]
    assert first["generationConfig"]["thinkingConfig"] == {"thinking_level": "LOW"}
    assert len(first["tools"][0]["functionDeclarations"]) == 5


def test_the_cloud_settings_point_at_google_cloud(monkeypatch):
    monkeypatch.setenv("GOOGLE_GENAI_USE_ENTERPRISE", "TRUE")
    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", "demo-project")
    monkeypatch.setenv("GOOGLE_CLOUD_LOCATION", "global")
    monkeypatch.setattr(google.auth, "default", lambda **_: (Credentials("fake-token"), "demo-project"))
    client = Gemini(model=MODEL).api_client
    assert client.vertexai and client._api_client.project == "demo-project"
    assert client._api_client.location == "global"
    assert client._api_client._http_options.base_url.rstrip("/") == "https://aiplatform.googleapis.com"

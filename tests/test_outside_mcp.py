"""The public MCP server, with a small stand-in for Google. Nothing here leaves this computer."""
import asyncio
import base64
import hashlib
import re
from urllib.parse import parse_qs, urlparse

import httpx2
import pytest
from fastapi import FastAPI
from fastmcp.server.auth.providers import google as fastmcp_google
from key_value.aio.stores.memory import MemoryStore
from starlette.testclient import TestClient

from railway import agents, mcp_server
from web import people, public_mcp
from web.limits import DailyLimits, MemoryCounts, MinuteLimits

URL, CLIENT, BACK = "https://railway.example.com", "ours.apps.googleusercontent.com", "https://client.example.com/back"
REAL_CLIENT = httpx2.AsyncClient


class Google:
    """Answers as Google's token pages do."""
    aud, email = CLIENT, "visitor@gmail.com"

    def __call__(self, request):
        if request.url.path == "/token":
            return httpx2.Response(200, json={"access_token": "google-token", "refresh_token": "google-refresh",
                                              "expires_in": 3600, "token_type": "Bearer", "scope": f"openid {public_mcp.EMAIL}"})
        if request.url.path == "/tokeninfo":
            return httpx2.Response(200, json={"aud": self.aud, "sub": "1234567890", "email": self.email, "expires_in": 3600,
                                              "email_verified": "true", "scope": f"openid {public_mcp.EMAIL}"})
        return httpx2.Response(200, json={"email": self.email, "verified_email": True, "name": "A Visitor"})


@pytest.fixture
def google(monkeypatch):
    monkeypatch.setenv("RAILWAY_GOOGLE_CLIENT_ID", CLIENT)
    fake = Google()
    monkeypatch.setattr(httpx2, "AsyncClient", lambda **kw: REAL_CLIENT(transport=httpx2.MockTransport(fake), **kw))
    return fake


def app(storage=None, url=URL, person=30, a_day=100):
    server = public_mcp.build(url, public_mcp.door(url, "google-secret", storage or MemoryStore()),
                              MinuteLimits(person=person, everyone=60), DailyLimits("tool calls", a_day, 1000, MemoryCounts()))
    inner = server.http_app(path="/mcp", stateless_http=True, json_response=True)
    outer = FastAPI(lifespan=inner.lifespan)  # as in web/app.py
    outer.mount("/", inner)
    return outer


def sign_in(client, url=URL) -> str:
    """Walk through the whole sign-in as an MCP client and its person do. Returns the client's own token."""
    client_id = client.post("/register", json={"redirect_uris": [BACK], "client_name": "Test", "grant_types": [
        "authorization_code", "refresh_token"], "token_endpoint_auth_method": "none"}).json()["client_id"]
    secret = "v" * 64
    challenge = base64.urlsafe_b64encode(hashlib.sha256(secret.encode()).digest()).rstrip(b"=").decode()
    start = client.get("/authorize", params={
        "response_type": "code", "client_id": client_id, "redirect_uri": BACK, "state": "s", "resource": f"{url}/mcp",
        "code_challenge": challenge, "code_challenge_method": "S256"}, follow_redirects=False)
    asked = client.get(start.headers["location"], follow_redirects=False)
    assert asked.status_code == 200 and urlparse(BACK).hostname in asked.text  # the person sees who is asking
    form = dict(re.findall(r'name="(\w+)" value="([^"]*)"', asked.text)) | {"action": "approve"}
    to_google = client.post(start.headers["location"], data=form, follow_redirects=False).headers["location"]
    sent = parse_qs(urlparse(to_google).query)
    assert to_google.startswith("https://accounts.google.com/") and sent["redirect_uri"] == [f"{url}/auth/callback"]
    back = client.get("/auth/callback", params={"code": "from-google", "state": sent["state"][0]}, follow_redirects=False)
    code = parse_qs(urlparse(back.headers["location"]).query)["code"][0]
    answer = client.post("/token", data={"grant_type": "authorization_code", "code": code, "redirect_uri": BACK,
                                         "client_id": client_id, "code_verifier": secret, "resource": f"{url}/mcp"})
    assert "google-" not in answer.text  # Google's own token never leaves the server
    return answer.json()["access_token"]


def call(client, token, method="tools/list", **params):
    return client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params}, headers={
        "Accept": "application/json, text/event-stream", "MCP-Protocol-Version": "2025-06-18",
        **({"Authorization": f"Bearer {token}"} if token else {})})


def use(client, token, tool, **given):
    result = call(client, token, "tools/call", name=tool, arguments=given).json()["result"]
    return result.get("structuredContent") or result


def test_no_token_gets_401_and_the_way_to_sign_in(google):
    with TestClient(app(), base_url=URL) as client:
        refused = call(client, None)
        where = re.search(r'resource_metadata="([^"]+)"', refused.headers["www-authenticate"]).group(1)
        assert refused.status_code == 401 and where.startswith(URL)
        about = client.get(where).json()
        assert about["resource"] == f"{URL}/mcp"
        server = client.get("/.well-known/oauth-authorization-server").json()
        assert server["code_challenge_methods_supported"] == ["S256"] and server["registration_endpoint"]


def test_a_signed_in_client_can_use_the_tools(google):
    with TestClient(app(), base_url=URL) as client:
        token = sign_in(client)
        tools = {t["name"]: t for t in call(client, token).json()["result"]["tools"]}
        assert set(tools) == {name for _, names in agents.SPECIALISTS.values() for name in names}
        assert tools["check_pnr_status"]["annotations"]["readOnlyHint"]
        assert not tools["cancel_ticket"]["annotations"]["readOnlyHint"]
        assert list(tools["check_pnr_status"]["inputSchema"]["properties"]) == ["pnr"]
        assert use(client, token, "check_pnr_status", pnr="2342")["status"] == "CONFIRMED"


def test_a_change_waits_for_the_person_on_the_page(google):
    with TestClient(app(), base_url=URL) as client:
        token = sign_in(client)
        answer = use(client, token, "book_ticket", from_city="Patna", to_city="Delhi", date="2027-01-25")
        me = people.from_google({"sub": "1234567890"}).id
        change = mcp_server.waiting(me)[-1]
        assert URL in answer["message"] and "change_id" not in answer and change["id"] not in str(answer)
        assert "confirm_change" in str(use(client, token, "confirm_change", change_id=change["id"]))  # no such tool
        assert mcp_server.waiting(me)
        assert "Booked" in mcp_server.settle(me, change["id"])["message"]


def test_a_token_for_another_place_is_refused(google):
    with TestClient(app(url="https://other.example.com"), base_url="https://other.example.com") as other:
        elsewhere = sign_in(other, "https://other.example.com")  # signed with the same key, made for another server
    with TestClient(app(), base_url=URL) as client:
        assert call(client, elsewhere).status_code == 401
        assert call(client, "google-token").status_code == 401
        token = sign_in(client)
        assert call(client, token).status_code == 200
    google.aud = "someone-else.apps.googleusercontent.com"
    with TestClient(app(), base_url=URL) as client:
        assert call(client, sign_in(client)).status_code == 401  # Google made its token for another app


def test_a_restart_keeps_people_signed_in_and_stores_nothing_readable(google):
    storage = MemoryStore()
    with TestClient(app(storage), base_url=URL) as client:
        token = sign_in(client)
    with TestClient(app(storage), base_url=URL) as client:
        assert call(client, token).status_code == 200
    assert "google-token" not in str(vars(storage)) and "visitor@" not in str(vars(storage))


def test_the_limits_hold_for_tools_too(google):
    with TestClient(app(a_day=2), base_url=URL) as client:
        token = sign_in(client)
        answers = [str(use(client, token, "check_pnr_status", pnr="2342")) for _ in range(3)]
        assert "a day" not in answers[1] and "a day" in answers[2]


def test_the_library_can_read_google_as_we_expect(google):
    checked = asyncio.run(fastmcp_google.GoogleTokenVerifier(audience=CLIENT).verify_token("google-token"))
    assert people.from_google(checked.claims).id == people.from_google({"sub": "1234567890"}).id

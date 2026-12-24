import time

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient

from web import app as web
from web import people

OURS, OTHER = rsa.generate_private_key(65537, 2048), rsa.generate_private_key(65537, 2048)
CLIENT = "ours.apps.googleusercontent.com"
VISITOR, STAFF = {"x-sign-in": "stand-in visitor"}, {"x-sign-in": "stand-in staff"}


def ask(client, text, who=VISITOR):
    return client.post("/api/ask", json={"text": text}, headers=who)


def pass_from_google(key=OURS, **changes) -> dict:
    claims = {"iss": "https://accounts.google.com", "aud": CLIENT, "sub": "1234567890", "iat": time.time(),
              "exp": time.time() + 3600, "email": "visitor@gmail.com", "email_verified": True, **changes}
    return {"x-sign-in": jwt.encode({k: v for k, v in claims.items() if v is not None}, key, "RS256")}


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(web, "minute", web.MinuteLimits())
    monkeypatch.setattr(web, "daily", web.DailyLimits("questions", 20, 300, web.MemoryCounts()))
    return TestClient(web.app, base_url="https://testserver")


@pytest.fixture
def google(monkeypatch, tmp_path):
    """Real sign-in, with a key of ours in place of Google's."""
    (tmp_path / "railway-signing-key").mkdir()
    (tmp_path / "railway-signing-key/value").write_text("a stored key")
    monkeypatch.setenv("RAILWAY_SECRETS", str(tmp_path))
    monkeypatch.setenv("RAILWAY_GOOGLE_CLIENT_ID", CLIENT)
    monkeypatch.setattr(people.GOOGLE_KEYS, "get_signing_key_from_jwt",
                        lambda _: type("Key", (), {"key": OURS.public_key()}))


def test_the_page_opens_for_anyone(client):
    page = client.get("/")
    assert "Railway assistant test page" in page.text and page.headers["x-frame-options"] == "DENY"
    assert client.get("/privacy").status_code == 200
    assert client.get("/health").json() == {"status": "ok", "model": "stand-in", "version": "local"}


def test_the_cookie_keeps_a_conversation(client):
    asked = ask(client, "Book a ticket from Patna to Delhi on 2027-01-25")
    assert "CONFIRM" in asked.json()["text"] and "httponly" in asked.headers["set-cookie"].lower()
    assert "Booked" in ask(client, "confirm").json()["text"]


def test_bad_input_and_limit(client):
    assert ask(client, "").status_code == 422
    codes = [ask(client, "Hello").status_code for _ in range(11)]
    assert codes[-1] == 429 and set(codes[:-1]) == {200}


def test_a_failure_does_not_show_details(client, monkeypatch):
    async def broken(*_):
        raise RuntimeError("secret detail")
    monkeypatch.setattr(web.assistant, "ask", broken)
    answer = ask(client, "Hello")
    assert answer.status_code == 503 and "secret" not in answer.text


# Sign-in: who is it?
def test_no_question_without_sign_in(client, google):
    for who in ({}, {"x-sign-in": "junk"}, STAFF):  # the stand-in is shut once a client ID is set
        assert ask(client, "Hello", who).status_code == 401
    answer = ask(client, "PNR status for 2342", pass_from_google())
    assert answer.status_code == 200 and answer.json()["left"] == 19


@pytest.mark.parametrize("change", [
    {"aud": "someone-else.apps.googleusercontent.com"}, {"iss": "https://example.com"}, {"exp": time.time() - 60},
    {"sub": None}, {"exp": None}, {"key": OTHER}])
def test_a_wrong_sign_in_is_refused(client, google, change):
    assert ask(client, "Hello", pass_from_google(**change)).status_code == 401


@pytest.mark.parametrize("name, value", [("K_SERVICE", "railway"), ("RAILWAY_MODEL", "gemini-3.5-flash-lite")])
def test_the_stand_in_never_opens_a_live_app(client, monkeypatch, name, value):
    monkeypatch.setenv(name, value)
    assert not client.get("/api/start").json()["stand_in"]
    assert ask(client, "Hello", STAFF).status_code == 503


def test_a_live_app_needs_the_stored_key(google, monkeypatch, tmp_path):
    monkeypatch.setenv("K_SERVICE", "railway")
    assert people.key("people")
    (tmp_path / "railway-signing-key/value").unlink()
    with pytest.raises(people.NotReady):
        people.key("people")


def test_the_account_and_email_are_not_kept(google):
    who = people.from_google({"sub": "1234567890", "email": "visitor@gmail.com", "email_verified": True})
    assert "1234567890" not in who.id and "visitor@" not in repr(who)


# Authorization: what may they do?
def test_only_a_listed_and_verified_account_is_staff(client, google, monkeypatch):
    monkeypatch.setenv("RAILWAY_STAFF", "boss@gmail.com chief@example.com")

    def role(**claims):
        return client.get("/api/me", headers=pass_from_google(**claims)).json()["role"]
    assert role() == "visitor" and role(email="Boss@gmail.com") == "staff"
    assert role(email="boss@gmail.com", email_verified=False) == "visitor"
    assert role(email="chief@example.com") == "visitor"  # Google does not run this address
    assert role(email="chief@example.com", hd="example.com") == "staff"


def test_only_staff_see_what_is_switched_on(client):
    assert client.get("/api/parts").status_code == 401
    assert client.get("/api/parts", headers=VISITOR).status_code == 403
    assert client.get("/api/parts", headers=STAFF).status_code == 200


def test_a_cancellation_needs_staff(client):
    ask(client, "Cancel ticket 12345")
    assert "Only staff" in ask(client, "confirm").json()["text"]
    assert not client.get("/api/me", headers=VISITOR).json()["changes"]  # the visitor has said yes already
    waiting = client.get("/api/me", headers=STAFF).json()["changes"]
    assert [c["whose"] for c in waiting] == ["a visitor's"]
    change = {"id": waiting[0]["id"]}
    assert "Only staff" in client.post("/api/changes", json=change, headers=VISITOR).json()["text"]
    assert "Cancelled" in client.post("/api/changes", json=change, headers=STAFF).json()["text"]
    assert "no longer waiting" in client.post("/api/changes", json=change, headers=STAFF).json()["text"]

import pytest
from fastapi.testclient import TestClient

from web import app as web


@pytest.fixture
def client():
    web.recent.clear()
    return TestClient(web.app, base_url="https://testserver")


def test_page_and_health(client):
    assert "Railway assistant demo" in client.get("/").text
    assert client.get("/health").json() == {"status": "ok", "model": "stand-in"}


def test_the_cookie_keeps_a_conversation(client):
    asked = client.post("/api/ask", json={"text": "Cancel ticket 12345"})
    assert "CONFIRM" in asked.json()["text"] and "httponly" in asked.headers["set-cookie"].lower()
    assert "Cancelled" in client.post("/api/ask", json={"text": "confirm"}).json()["text"]


def test_bad_input_and_limit(client):
    assert client.post("/api/ask", json={"text": ""}).status_code == 422
    codes = [client.post("/api/ask", json={"text": "Hello"}).status_code for _ in range(web.LIMIT_PER_MINUTE + 1)]
    assert codes[-1] == 429 and set(codes[:-1]) == {200}


def test_a_failure_does_not_show_details(client, monkeypatch):
    async def broken(*_):
        raise RuntimeError("secret detail")
    monkeypatch.setattr(web.assistant, "ask", broken)
    answer = client.post("/api/ask", json={"text": "Hello"})
    assert answer.status_code == 503 and "secret" not in answer.text

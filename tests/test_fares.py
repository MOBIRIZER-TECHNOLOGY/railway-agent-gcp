"""The fare model, the private service around it, and the tool that asks it."""
import asyncio
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from fastapi.testclient import TestClient

from railway import agents, dummy, fares, mcp_server, private
from railway.assistant import Assistant
from services.fare import app as service
from services.fare import model


def test_the_model_is_close_on_fares_it_has_not_seen():
    trained = model.load()
    unseen = [row for n, row in enumerate(dummy.build()["fares"].values()) if n % 5 == 0]
    off = [abs(model.predict(trained, r["km"], r["class"], r["days_before"]) - r["fare"]) for r in unseen]
    assert round(sum(off) / len(off)) == trained["test"]["average_error_rupees"]  # the file tells the truth
    assert sum(off) / len(off) < trained["test"]["simple_guess_error_rupees"] / 4


def test_the_service_refuses_a_trip_that_makes_no_sense():
    client = TestClient(service.app)
    assert client.get("/health").json()["test"]["fares"] == 120
    trip = {"km": 1000, "travel_class": "3A", "days_before": 30}
    assert 1200 < client.post("/predict", json=trip).json()["fare"] < 1500
    for wrong in ({"km": -1}, {"travel_class": "4Z"}, {"days_before": 999}):
        assert client.post("/predict", json=trip | wrong).status_code == 422


def test_the_tool_checks_the_route_and_the_date():
    today = (datetime.now(UTC) + mcp_server.INDIA).date()
    ask = mcp_server.estimate_fare
    usual, late = ask("Patna", "Delhi", "3A"), ask("Patna", "New Delhi", "3A", str(today))
    assert usual["estimated_fare_rupees"] < late["estimated_fare_rupees"] and "made-up data" in usual["message"]
    assert ask("Patna", "Goa", "3A")["status"] == "NOT_FOUND"
    for day in ("soon", str(today - timedelta(days=1)), "2099-01-01"):
        assert ask("Patna", "Delhi", "3A", day)["status"] == "WRONG_DATE"


def test_the_private_service_is_called_with_a_pass_of_our_own(monkeypatch):
    sent = []

    def post(address, json, headers, timeout):
        sent.append((address, headers["Authorization"]))
        return httpx.Response(200, json={"fare": 777}, request=httpx.Request("POST", address))

    monkeypatch.setenv("RAILWAY_FARE_URL", "https://fare.example/")
    monkeypatch.setattr("google.oauth2.id_token.fetch_id_token", lambda _, audience: f"pass for {audience}")
    monkeypatch.setattr(private.httpx, "post", post)
    assert fares.estimate(1000, "3A", 30) == 777
    assert sent == [("https://fare.example/predict", "Bearer pass for https://fare.example")]


def test_without_its_model_the_fare_agent_is_not_offered(monkeypatch):
    monkeypatch.setattr(fares, "find_spec", lambda _: None)
    assert "fare_agent" not in agents.team() and len(agents.team()) == 4


@pytest.mark.parametrize("broken", [False, True])
def test_the_answer_always_says_that_it_is_an_estimate(monkeypatch, broken):
    if broken:
        monkeypatch.setattr(fares, "estimate", lambda *_: 1 / 0)
    reply = asyncio.run(Assistant().ask("Fare from Patna to Delhi in 3A?", "fare"))
    assert "estimate" in reply.text and ("₹" in reply.text) != broken

"""BERT may pick the agent, but only when it is sure, and Gemini takes over in every other case."""
import asyncio
import json
import re
from pathlib import Path

import pytest

from railway import router
from railway.assistant import Assistant

DATA = Path(__file__).parents[1] / "training/data"


@pytest.fixture
def bert(monkeypatch):
    """Stands in for the private service, and notes what it was asked."""
    asked, answer = [], {"agent": "pnr_agent", "chance": 0.97, "sure": True, "milliseconds": 30, "model": "test"}

    def ask(text):
        asked.append(text)
        if answer["agent"] == "broken":
            raise OSError("asleep")
        return answer

    monkeypatch.setenv("RAILWAY_ROUTER_URL", "https://router.example")
    monkeypatch.setattr(router, "ask", ask)
    return asked, answer


def talk(*lines, pick="bert"):
    async def run():
        assistant = Assistant()
        return [await assistant.ask(line, "s", staff=True, pick=pick) for line in lines]
    return asyncio.run(run())


def test_a_sure_answer_saves_both_calls_of_the_supervisor(bert):
    ours, = talk("PNR status for 2342")
    geminis, = talk("PNR status for 2342", pick="gemini")
    assert ours.text == geminis.text and "CONFIRMED" in ours.text
    assert (ours.model_calls, geminis.model_calls) == (2, 4)
    assert ours.router["by"] == "bert" and geminis.router == {} and bert[0] == ["PNR status for 2342"]


@pytest.mark.parametrize("answer", [{"sure": False}, {"agent": "gemini"}, {"agent": "broken"}, {"agent": "no_such_agent"}])
def test_gemini_decides_in_every_other_case(bert, answer):
    bert[1].update(answer)
    reply, = talk("PNR status for 2342")
    assert "CONFIRMED" in reply.text and reply.model_calls == 4 and reply.router["by"] == "gemini"


def test_a_change_still_needs_the_persons_yes(bert):
    bert[1]["agent"] = "ticket_agent"
    first, second = talk("Cancel ticket 12345", "confirm")
    assert "CONFIRM" in first.text and "Cancelled" in second.text
    assert len(bert[0]) == 1 and second.model_calls == 0  # a "confirm" never reaches a model of any kind


def test_without_its_service_the_switch_does_nothing(monkeypatch):
    monkeypatch.setenv("RAILWAY_ROUTER", "bert")
    reply, = talk("PNR status for 2342")
    assert reply.model_calls == 4 and reply.router == {} and router.first_choice() == "gemini"


def test_training_test_and_evaluation_questions_stay_apart():
    def plain(text):
        return re.sub(r"\{\w+\}|\d+|[^\w\s]", " ", text.lower()).split()

    def written(name):
        lines = (DATA / name).read_text(encoding="utf8").splitlines()
        return [plain(line) for line in lines if line and line[0] not in "#["]

    train, test = written("router_train.txt"), written("router_test.txt")
    cases = json.loads((Path(__file__).parents[1] / "evals/cases.json").read_text(encoding="utf8"))
    asked = [plain(line) for case in cases for line in case["ask"] if line not in ("confirm", "no", "हाँ")]
    assert (len(train), len(test)) == (192, 72)
    assert not [q for q in test + asked if q in train] and not [q for q in asked if q in test]

"""The numbers behind the Grafana dashboard, and the setup that shows them."""
import json
import re
from pathlib import Path

import yaml
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import InMemoryMetricReader

from railway import tracing
from railway.assistant import Reply

FOLDER = Path(__file__).parents[1] / "observability"


def counted(monkeypatch, *replies) -> dict:
    reader = InMemoryMetricReader()
    provider = MeterProvider([reader])
    monkeypatch.setattr(tracing.metrics, "get_meter", provider.get_meter)
    for reply in replies:
        tracing.count(reply, 0.5)
    found = reader.get_metrics_data().resource_metrics[0].scope_metrics[0].metrics
    return {m.name: [(dict(p.attributes), getattr(p, "value", None)) for p in m.data.data_points] for m in found}


def test_each_question_is_counted_with_its_cost_and_without_its_words(monkeypatch):
    numbers = counted(monkeypatch, Reply(
        "PNR 2342 is confirmed", steps=[{"agent": "x", "calls": "pnr_agent", "with": {"request": "2342"}, "kind": "agent"}],
        checks=[{"where": "Message rules", "result": "passed"}], router={"by": "bert"}, model_calls=2,
        input_tokens=1_000_000, output_tokens=1_000_000, model="gemini-3.5-flash-lite"))
    assert numbers["railway.questions"] == [({"status": "ok", "picked_by": "bert"}, 1)]
    assert numbers["railway.cost.dollars"][0][1] == 2.8
    assert "2342" not in str(numbers)


def test_the_dashboard_asks_only_for_numbers_that_exist(monkeypatch):
    numbers = counted(monkeypatch, Reply("x", steps=[{"calls": "a", "kind": "agent"}], model="gemini-3.5-flash-lite",
                                         checks=[{"where": "Message rules", "result": "passed"}]))
    known = {name.replace(".", "_") for name in numbers}
    shown = (FOLDER / "grafana/dashboards/railway.json").read_text(encoding="utf8")
    asked = {re.sub(r"_(total|bucket)$", "", name) for name in re.findall(r"railway_\w+", shown)}
    assert asked <= known and len(json.loads(shown)["panels"]) == 12


def test_the_dashboard_is_pinned_and_open_to_this_computer_only():
    services = yaml.safe_load((FOLDER / "compose.yaml").read_text(encoding="utf8"))["services"]
    for name, service in services.items():
        assert "build" in service or "@sha256:" in service["image"], name
        assert all(str(port).startswith("127.0.0.1:") for port in service.get("ports", [])), name

"""Who can put a new version live, and what has to pass first."""
from pathlib import Path

import yaml

WORKFLOWS = {f.stem: yaml.safe_load(f.read_text(encoding="utf8"))
             for f in (Path(__file__).parents[1] / ".github/workflows").glob("*.yml")}


def test_only_main_goes_live_and_only_after_the_checks():
    deploy = WORKFLOWS["deploy"]
    assert deploy[True] == {"push": {"branches": ["main"]}, "workflow_dispatch": None}  # YAML reads "on" as true
    live = deploy["jobs"]["live"]
    assert "checks" in live["needs"] and "needs.checks.result == 'success'" in live["if"]
    for job in ("models", "live"):
        assert "github.ref == 'refs/heads/main'" in deploy["jobs"][job]["if"], job
    steps = [step.get("name") for step in live["steps"]]
    assert steps.index("Check the new version before anyone sees it") < steps.index("Send everyone to the new version")


def test_a_strangers_pull_request_gets_no_way_into_google():
    for name, workflow in WORKFLOWS.items():
        assert "pull_request_target" not in workflow[True] and "workflow_run" not in workflow[True], name
    checks = WORKFLOWS["checks"]
    assert checks["permissions"] == {"contents": "read"}
    assert not any("permissions" in job for job in checks["jobs"].values())

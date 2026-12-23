import google.auth
from google.auth.credentials import AnonymousCredentials

from railway import tracing


def test_off_by_default(monkeypatch):
    monkeypatch.delenv("RAILWAY_TRACE", raising=False)
    assert tracing.start() is False


def test_cloud_setting_builds_the_google_exporter(monkeypatch):
    seen = {}
    monkeypatch.setenv("RAILWAY_TRACE", "cloud")
    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", "demo-project")
    monkeypatch.setattr(google.auth, "default", lambda **_: (AnonymousCredentials(), "demo-project"))
    monkeypatch.setattr("google.adk.telemetry.setup.maybe_set_otel_providers",
                        lambda hooks, resource: seen.update(hooks=hooks, resource=resource))
    assert tracing.start() is True
    assert len(seen["hooks"][0].span_processors) == 1
    assert seen["resource"].attributes["gcp.project_id"] == "demo-project"

"""Send one trace per question to Cloud Trace when RAILWAY_TRACE=cloud. Off everywhere else."""
import os


def start() -> bool:
    # Keep questions and answers out of traces. Only names, timings and token counts are sent.
    os.environ.setdefault("ADK_CAPTURE_MESSAGE_CONTENT_IN_SPANS", "false")
    if os.getenv("RAILWAY_TRACE") != "cloud":
        return False
    from google.adk.telemetry.google_cloud import get_gcp_exporters
    from google.adk.telemetry.setup import maybe_set_otel_providers
    from opentelemetry.sdk.resources import Resource

    resource = Resource.create({
        "service.name": os.getenv("K_SERVICE", "railway-assistant"),
        "gcp.project_id": os.environ["GOOGLE_CLOUD_PROJECT"],
    })
    maybe_set_otel_providers([get_gcp_exporters(enable_cloud_tracing=True)], resource)
    return True


def flush() -> None:
    """Cloud Run pauses the CPU between requests, so send the trace before the request ends."""
    from opentelemetry import trace

    trace.get_tracer_provider().force_flush(2000)

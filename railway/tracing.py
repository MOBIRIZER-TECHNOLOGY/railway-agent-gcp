"""One trace for each question, sent to every place that is switched on, or to none.

Collector: on when RAILWAY_OTLP_URL holds the address of an OpenTelemetry collector, such as
http://localhost:4318. It gets names, times and counts, for the Grafana dashboard in observability/.
Cloud Trace: on when RAILWAY_TRACE=cloud. Names, times and token counts only.
Langfuse: on when both of its keys are in Secret Manager. It also gets the price of each model call,
and the words of the question and the answer only when RAILWAY_LANGFUSE_TEXT=on.
"""
import json
import os
import time
from base64 import b64encode
from collections import OrderedDict
from contextlib import contextmanager

from opentelemetry import metrics, trace
from opentelemetry.exporter.otlp.proto.http.metric_exporter import OTLPMetricExporter
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.metrics.export import PeriodicExportingMetricReader
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import ReadableSpan, SpanProcessor
from opentelemetry.sdk.trace.export import BatchSpanProcessor

from . import secrets

PRICE = {"gemini-3.5-flash-lite": (0.30, 2.50)}  # US dollars for a million tokens in and out, read on 24 Dec 2026
LANGFUSE = "https://cloud.langfuse.com"  # Europe. Set LANGFUSE_BASE_URL for the US or Japan
_words: OrderedDict[str, dict[str, str]] = OrderedDict()  # waits here for the Langfuse sender only


def langfuse_keys() -> tuple[str, str] | None:
    public, secret = secrets.read("langfuse-public-key"), secrets.read("langfuse-secret-key")
    return (public, secret) if public and secret else None


def langfuse_address() -> str:
    return os.getenv("LANGFUSE_BASE_URL", LANGFUSE).rstrip("/")


def langfuse_project() -> str | None:
    """The project's page in Langfuse. The ID is no secret, and only people signed in to Langfuse can open it."""
    project = os.getenv("LANGFUSE_PROJECT_ID")
    return f"{langfuse_address()}/project/{project}" if project and langfuse_keys() else None


def shares_text() -> bool:
    return bool(langfuse_keys()) and os.getenv("RAILWAY_LANGFUSE_TEXT") == "on"


class Useful(SpanProcessor):
    """Leaves out the MCP libraries' own spans. The agent framework already records each tool call, and the
    spans of the public MCP server would carry the Google account number of the person who signed in."""

    def __init__(self, inner: SpanProcessor):
        self.inner = inner

    def on_end(self, span: ReadableSpan) -> None:
        if span.instrumentation_scope.name not in ("mcp-python-sdk", "fastmcp"):
            self.inner.on_end(span)

    def shutdown(self) -> None:
        self.inner.shutdown()

    def force_flush(self, timeout_millis: int = 30000) -> bool:
        return self.inner.force_flush(timeout_millis)


class LangfuseExporter(OTLPSpanExporter):
    """Adds prices, and the words if they are switched on, to Langfuse's own copy of each span."""

    def export(self, spans):
        return super().export([self._copy(span) for span in spans])

    def _copy(self, span: ReadableSpan) -> ReadableSpan:
        extra = {}
        price = PRICE.get(span.attributes.get("gen_ai.request.model", ""))
        tokens = [span.attributes.get(f"gen_ai.usage.{way}_tokens") for way in ("input", "output")]
        if price and None not in tokens:
            cost = {way: count * each / 1e6 for way, count, each in zip(("input", "output"), tokens, price, strict=True)}
            extra["langfuse.observation.cost_details"] = json.dumps(cost)
        if span.parent is None:
            words = _words.pop(trace.format_trace_id(span.context.trace_id), {})
            extra |= {f"langfuse.observation.{side}": text for side, text in words.items()}
        if not extra:
            return span
        return ReadableSpan(
            name=span.name, context=span.context, parent=span.parent, resource=span.resource,
            attributes={**span.attributes, **extra}, events=span.events, links=span.links, kind=span.kind,
            status=span.status, start_time=span.start_time, end_time=span.end_time,
            instrumentation_scope=span.instrumentation_scope)


def start() -> bool:
    # Keep the words out of every span. Langfuse gets them separately, and only when that is switched on.
    os.environ.setdefault("ADK_CAPTURE_MESSAGE_CONTENT_IN_SPANS", "false")
    from google.adk.telemetry.setup import OTelHooks, maybe_set_otel_providers

    places, readers, about = [], [], {"service.name": os.getenv("K_SERVICE", "railway-assistant")}
    if os.getenv("RAILWAY_TRACE") == "cloud":
        from google.adk.telemetry.google_cloud import get_gcp_exporters

        about["gcp.project_id"] = os.environ["GOOGLE_CLOUD_PROJECT"]
        places += get_gcp_exporters(enable_cloud_tracing=True).span_processors
    collector = os.getenv("RAILWAY_OTLP_URL", "").rstrip("/")
    if collector:
        places.append(BatchSpanProcessor(OTLPSpanExporter(endpoint=f"{collector}/v1/traces")))
        readers.append(PeriodicExportingMetricReader(OTLPMetricExporter(endpoint=f"{collector}/v1/metrics"), 5000))
    keys = langfuse_keys()
    if keys:
        places.append(BatchSpanProcessor(LangfuseExporter(
            endpoint=f"{langfuse_address()}/api/public/otel/v1/traces",
            headers={"Authorization": "Basic " + b64encode(":".join(keys).encode()).decode(),
                     "x-langfuse-ingestion-version": "4"})))
    if places:
        maybe_set_otel_providers([OTelHooks([Useful(p) for p in places], readers)], Resource.create(about))
    if collector:
        # A counter that starts at zero lets the dashboard see the first question too.
        for picked in ("gemini", "bert"):
            for status in ("ok", "blocked", "error"):
                metrics.get_meter("railway").create_counter("railway.questions").add(0, {"status": status, "picked_by": picked})
    return bool(places)


def count(reply, seconds: float) -> None:
    """The numbers behind the dashboard. They hold no question, no answer and no person."""
    meter = metrics.get_meter("railway")
    picked = "bert" if reply.router.get("by") == "bert" else "gemini"
    meter.create_counter("railway.questions").add(1, {"status": reply.status, "picked_by": picked})
    meter.create_histogram("railway.answer.seconds", unit="s", explicit_bucket_boundaries_advisory=[
        0.01, 0.05, 0.1, 0.25, 0.5, 1, 2, 3, 5, 8, 13, 21]).record(seconds, {"picked_by": picked})
    tokens = meter.create_counter("railway.tokens")
    tokens.add(reply.input_tokens, {"way": "in"})
    tokens.add(reply.output_tokens, {"way": "out"})
    meter.create_counter("railway.model.calls").add(reply.model_calls)
    price = PRICE.get(reply.model)
    if price:
        meter.create_counter("railway.cost.dollars").add(
            (reply.input_tokens * price[0] + reply.output_tokens * price[1]) / 1e6)
    for step in reply.steps:
        meter.create_counter("railway.steps").add(1, {"kind": step["kind"], "name": step["calls"]})
    for check in reply.checks:
        meter.create_counter("railway.checks").add(1, {"where": check["where"], "result": check["result"]})


@contextmanager
def question(text: str):
    """Put everything that one question causes under one span, and note its trace ID on the reply."""
    began = time.perf_counter()
    with trace.get_tracer("railway").start_as_current_span("railway question") as span:
        trace_id = trace.format_trace_id(span.get_span_context().trace_id)

        def record(reply) -> None:
            reply.trace = trace_id if span.is_recording() else ""
            for check in reply.checks:
                span.set_attribute(f"railway.check.{check['where'].lower().replace(', ', '.').replace(' ', '_')}",
                                   check["result"])
            count(reply, time.perf_counter() - began)
            if span.is_recording() and shares_text():
                _words[trace_id] = {"input": text, "output": reply.text}
                while len(_words) > 100:
                    _words.popitem(last=False)

        yield record


def flush() -> None:
    """Cloud Run pauses the CPU between requests, so send the trace before the request ends."""
    trace.get_tracer_provider().force_flush(2000)

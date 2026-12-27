"""Process-local Prometheus metrics and opt-in OpenTelemetry tracing.

Use a collector per metric family and bounded route-template labels. Percentile
gauges describe the most recent 512 requests per route in this process.
"""
from __future__ import annotations

import json
import logging
import math
import os
import threading
import time
from collections import defaultdict, deque
from contextlib import contextmanager
from typing import Iterator

from prometheus_client import CollectorRegistry, Counter, Gauge, Histogram, generate_latest

log = logging.getLogger(__name__)


class Metrics:
    def __init__(self) -> None:
        self.registry = CollectorRegistry()
        self.http_count = Counter("inorah_http_requests", "HTTP requests", ["method", "route", "status"], registry=self.registry)
        self.http_latency = Histogram("inorah_http_request_seconds", "HTTP request duration", ["method", "route"], registry=self.registry)
        self.percentile = Gauge("inorah_http_request_percentile_seconds", "Rolling request latency", ["method", "route", "quantile"], registry=self.registry)
        self.llm_latency = Histogram("inorah_llm_call_seconds", "LLM call duration", ["provider", "model", "outcome"], registry=self.registry)
        self.tokens = Counter("inorah_llm_tokens", "Reported or estimated LLM tokens", ["provider", "model", "kind", "estimated"], registry=self.registry)
        self.cost = Counter("inorah_llm_estimated_usd", "Estimated cost using configured prices", ["provider", "model"], registry=self.registry)
        self.retrieval = Histogram("inorah_retrieval_seconds", "Retrieval duration", registry=self.registry)
        self.citations = Counter("inorah_citation_checks", "Generated answer citation checks", ["outcome"], registry=self.registry)
        self.vetoes = Counter("inorah_compliance_vetoes", "Compliance vetoes", ["pack"], registry=self.registry)
        self._samples: dict[tuple[str, str], deque] = defaultdict(lambda: deque(maxlen=512))
        self._lock = threading.Lock()
        try:
            prices = json.loads(os.getenv("INORAH_LLM_PRICING_JSON", "{}"))
            self.prices = prices if isinstance(prices, dict) else {}
        except (ValueError, TypeError):
            self.prices = {}

    def request(self, method: str, route: str, status: int, seconds: float) -> None:
        self.http_count.labels(method, route, str(status)).inc()
        self.http_latency.labels(method, route).observe(seconds)
        with self._lock:
            samples = self._samples[method, route]
            samples.append(seconds)
            ordered = sorted(samples)
            for q in (0.5, 0.95):
                index = max(0, math.ceil(q * len(ordered)) - 1)
                self.percentile.labels(method, route, str(q)).set(ordered[index])

    def llm(self, provider: str, model: str, seconds: float, outcome: str,
            usage: dict | None = None) -> None:
        model = model or "unknown"
        self.llm_latency.labels(provider, model, outcome).observe(seconds)
        if not usage:
            return
        counts = [max(0, int(usage.get(key) or 0)) for key in ("prompt_tokens", "completion_tokens")]
        for kind, count in zip(("prompt", "completion"), counts):
            self.tokens.labels(provider, model, kind, str(bool(usage.get("estimated"))).lower()).inc(count)
        # Optional rates in USD per million tokens, keyed by provider/model.
        rates = self.prices.get(f"{provider}/{model}", {})
        if isinstance(rates, dict):
            try:
                amount = sum(count * max(0, float(rates.get(kind, 0)))
                             for kind, count in zip(("prompt", "completion"), counts)) / 1_000_000
                if amount:
                    self.cost.labels(provider, model).inc(amount)
            except (TypeError, ValueError, OverflowError):
                log.warning("Invalid configured LLM pricing for %s/%s", provider, model)

    def render(self) -> bytes:
        return generate_latest(self.registry)


metrics = Metrics()
_tracer = None
_tracer_configured = False
_trace_lock = threading.Lock()


def configure_tracing() -> None:
    """Enable OTLP/HTTP only when an endpoint is explicitly configured."""
    global _tracer, _tracer_configured
    with _trace_lock:
        if _tracer_configured:
            return
        _tracer_configured = True
        if not os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT") and not os.getenv("OTEL_EXPORTER_OTLP_TRACES_ENDPOINT"):
            return
        try:
            from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
            from opentelemetry.sdk.resources import Resource
            from opentelemetry.sdk.trace import TracerProvider
            from opentelemetry.sdk.trace.export import BatchSpanProcessor

            provider = TracerProvider(resource=Resource.create({"service.name": os.getenv("OTEL_SERVICE_NAME", "inorah")}))
            provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter()))
            _tracer = provider.get_tracer("inorah")
        except Exception as exc:
            log.warning("OpenTelemetry unavailable; continuing without export (%s)", type(exc).__name__)


@contextmanager
def otel_span(name: str, *, carrier: dict | None = None) -> Iterator[None]:
    """Tracing failures must never prevent application work."""
    configure_tracing()
    if _tracer is None:
        yield
        return
    context = None
    try:
        if carrier is not None:
            from opentelemetry.propagate import extract
            context = extract(carrier)
        manager = _tracer.start_as_current_span(name, context=context)
        manager.__enter__()
    except Exception as exc:
        log.warning("OpenTelemetry span unavailable (%s)", type(exc).__name__)
        yield
        return
    try:
        yield
    except BaseException as exc:
        try:
            manager.__exit__(type(exc), exc, exc.__traceback__)
        except Exception:
            log.warning("OpenTelemetry span close failed")
        raise
    else:
        try:
            manager.__exit__(None, None, None)
        except Exception:
            log.warning("OpenTelemetry span close failed")


class ObservabilityMiddleware:
    """Measure the complete ASGI response, including streamed response bodies."""
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        started = time.perf_counter()
        status = 500

        async def observe_send(message):
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
            await send(message)

        carrier = {key.decode("latin1"): value.decode("latin1")
                   for key, value in scope.get("headers", [])}
        try:
            with otel_span("http.request", carrier=carrier):
                await self.app(scope, receive, observe_send)
        finally:
            route = getattr(scope.get("route"), "path", "<unmatched>")
            method = scope.get("method", "OTHER")
            if method not in {"GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"}:
                method = "OTHER"
            metrics.request(method, route, status, time.perf_counter() - started)

"""Offline probes, Prometheus instrumentation and tracing tests."""
from contextlib import contextmanager

from fastapi.testclient import TestClient

from app import observability
from app.agent.multi import review_draft_compliance
from app.main import create_app
from app.rag import ask


def test_probes_and_metrics(client):
    assert client.get("/healthz").json() == {"status": "ok"}
    assert client.get("/readyz").json() == {"status": "ready"}
    response = client.get("/metrics")
    assert response.status_code == 200
    assert "text/plain" in response.headers["content-type"]
    assert "inorah_http_requests_total" in response.text


def test_readiness_reports_store_and_configuration_failure(settings, store, embedder, monkeypatch):
    application = create_app(settings=settings, store=store, embedder=embedder)
    with TestClient(application) as client:
        monkeypatch.setattr(store, "count", lambda: (_ for _ in ()).throw(RuntimeError("unavailable")))
        assert client.get("/healthz").status_code == 200
        assert client.get("/readyz").status_code == 503
    monkeypatch.undo()
    settings.chunk_overlap = settings.chunk_size
    application = create_app(settings=settings, store=store, embedder=embedder)
    with TestClient(application) as client:
        assert client.get("/readyz").status_code == 503


def test_route_template_counts_and_percentiles(client):
    client.get("/traces/unknown-id")
    client.get("/traces/another-id")
    registry = observability.metrics.registry
    labels = {"method": "GET", "route": "/traces/{trace_id}", "status": "404"}
    assert registry.get_sample_value("inorah_http_requests_total", labels) >= 2
    assert registry.get_sample_value("inorah_http_request_percentile_seconds", {
        "method": "GET", "route": "/traces/{trace_id}", "quantile": "0.95",
    }) is not None


def test_counters_and_cost_are_recorded(searcher, settings, monkeypatch):
    local = observability.Metrics()
    local.prices = {"example/model": {"prompt": 2, "completion": 4}}
    local.llm("example", "model", 0.1, "success",
              {"prompt_tokens": 100, "completion_tokens": 50, "estimated": True})
    assert local.registry.get_sample_value("inorah_llm_estimated_usd_total", {
        "provider": "example", "model": "model",
    }) == 0.0004
    before = observability.metrics.registry.get_sample_value("inorah_retrieval_seconds_count") or 0
    ask("How do I reset my password?", searcher, settings)
    assert observability.metrics.registry.get_sample_value("inorah_retrieval_seconds_count") > before
    assert observability.metrics.registry.get_sample_value("inorah_citation_checks_total", {"outcome": "pass"}) >= 1
    review_draft_compliance("No citation", evidence_count=1, gaps=[], pack="test-pack")
    assert observability.metrics.registry.get_sample_value("inorah_compliance_vetoes_total", {"pack": "test-pack"}) >= 1


def test_optional_tracing_no_endpoint_and_span_hooks(monkeypatch):
    monkeypatch.delenv("OTEL_EXPORTER_OTLP_ENDPOINT", raising=False)
    monkeypatch.delenv("OTEL_EXPORTER_OTLP_TRACES_ENDPOINT", raising=False)
    monkeypatch.setattr(observability, "_tracer_configured", False)
    monkeypatch.setattr(observability, "_tracer", None)
    with observability.otel_span("offline"):
        pass
    assert observability._tracer is None
    spans = []

    class Tracer:
        @contextmanager
        def start_as_current_span(self, name, context=None):
            spans.append(name)
            yield

    monkeypatch.setattr(observability, "_tracer", Tracer())
    with observability.otel_span("test"):
        pass
    assert spans == ["test"]


def test_disabled_local_tracing_does_not_recurse(searcher, settings):
    settings.trace_enabled = False
    assert searcher.search("password", top_k=1)


def test_router_estimates_missing_provider_usage(settings, monkeypatch):
    from app import routing

    class Provider:
        name = "metrics-test"
        model = "sample"
        last_usage = None

        def is_configured(self):
            return True

        def generate(self, prompt, system=None):
            return "one two"

    local = observability.Metrics()
    monkeypatch.setattr(routing, "metrics", local)
    monkeypatch.setattr(routing, "provider_chain", lambda _: [Provider()])
    routing.Router(settings).generate("three four five")
    assert local.registry.get_sample_value("inorah_llm_tokens_total", {
        "provider": "metrics-test", "model": "sample", "kind": "prompt",
        "estimated": "true",
    }) == 3

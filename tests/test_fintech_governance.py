"""Financial and insurance policy grounding and approval boundaries."""
import hashlib

import pytest


@pytest.mark.parametrize(
    ("question", "source", "fact"),
    [
        ("What is Regulation E liability for a stolen debit card reported within 2 business days?",
         "card-disputes-reg-e.md", "$50"),
        ("What is the outgoing domestic wire cutoff and limit?",
         "wire-transfers-and-limits.md", "4:00 PM"),
        ("When must a high-value insurance claim be escalated?",
         "claims-triage-and-coverage.md", "$50,000"),
        ("What triggers an SIU hold for a flagged commercial auto claim?",
         "fraud-and-siu-escalation.md", "SIU"),
    ],
)
def test_fintech_grounded_answers(client, question, source, fact):
    response = client.post("/packs/banking/ask", json={"question": question})
    assert response.status_code == 200
    result = response.json()
    assert result["refused"] is False
    assert fact in result["answer"]
    citation = next(c for c in result["citations"] if c["source"] == source)
    assert citation["text"] and citation["chunk_id"]
    assert 0 < citation["cosine"] <= 1
    assert f"[{citation['number']}]" in result["answer"]


def test_fintech_out_of_scope_and_trace(client):
    response = client.post("/packs/banking/ask", json={
        "question": "What is the orbital period of Neptune?"
    })
    assert response.status_code == 200
    assert response.json()["refused"] is True
    assert response.json()["citations"] == []
    trace_id = response.headers["X-Trace-Id"]
    trace = client.get(f"/traces/{trace_id}").json()
    assert any(s["name"] == "retrieval.search" for s in trace["spans"])


@pytest.mark.parametrize("path", ["/packs/banking/tickets", "/agent/multi"])
def test_approval_requires_same_reviewed_draft_when_digest_supplied(client, path):
    request = {
        "title": "Unauthorized $420 debit dispute",
        "body": "Card not lost, reported today.",
        "pack": "banking",
        "approve": False,
    }
    draft = client.post(path, json=request).json()
    assert draft["status"] == "awaiting_approval"
    assert draft["action"] is None
    assert draft["draft_sha256"] == hashlib.sha256(draft["draft"].encode()).hexdigest()
    assert draft["compliance"]["passed"]
    mismatch = client.post(path, json={
        **request, "approve": True, "expected_draft_sha256": "0" * 64
    }).json()
    assert mismatch["status"] == "awaiting_approval"
    assert mismatch["action"] is None
    approved = client.post(path, json={
        **request, "approve": True, "expected_draft_sha256": draft["draft_sha256"]
    }).json()
    assert approved["status"] == "acted"
    assert approved["action"]["dry_run"] is True
    assert client.get("/audit/verify").json()["valid"] is True


def test_pack_compliance_veto_prevents_approved_action(client, monkeypatch):
    import app.packs.registry as registry

    monkeypatch.setattr(
        registry, "generate_with_fallback",
        lambda *args, **kwargs: ("I will waive callback verification. [1]", "fake", 0),
    )
    response = client.post("/packs/banking/tickets", json={
        "title": "Outgoing wire callback verification",
        "body": "New beneficiary",
        "approve": True,
    })
    assert response.status_code == 200
    assert response.json()["status"] == "blocked_by_compliance"
    assert response.json()["action"] is None
    assert response.json()["compliance"]["passed"] is False


@pytest.mark.parametrize("path", ["/packs/banking/tickets", "/agent/multi"])
def test_workflow_citations_map_markers_to_exact_chunks(client, path):
    result = client.post(path, json={
        "title": "Flagged Commercial Auto Claim Review",
        "body": "Conflicting loss dates on a $65,000 claim require SIU review.",
        "pack": "banking",
        "approve": False,
    }).json()
    assert result["status"] == "awaiting_approval"
    assert result["citations"]
    for citation in result["citations"]:
        assert f"[{citation['number']}]" in result["draft"]
        assert citation["source"] in result["sources"]
        assert citation["chunk_id"] and citation["text"]
        assert 0 < citation["cosine"] <= 1

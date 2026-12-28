"""Comprehensive acceptance & regression tests for the Inorah AI Engineering Workbench.

Covers all 7 workbench areas, flagship Visual Inspection Run, 3 reusable
secondary workflows, disposable DB migration/restart recovery, approvals,
idempotency, cancellation, timeouts, absent frames, streaming chat/voice,
audio cue sheet + honest unconfigured live-provider state, and >= 20%
measured p95 optimization.
"""

from __future__ import annotations

import base64
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.retrieval.embeddings import FakeEmbedder
from app.retrieval.store import InMemoryStore
from app.workbench.engine import WorkbenchEngine
from app.workbench.profiler import run_controlled_benchmark
from app.workbench.store import WorkbenchStore


def _make_client(tmp_path: Path) -> TestClient:
    db_file = tmp_path / "workbench_test.db"
    settings = Settings(llm_provider="fake", api_key="", rate_limit_per_min=1000)
    app = create_app(
        settings=settings,
        store=InMemoryStore(),
        embedder=FakeEmbedder(),
        workbench_db_path=db_file,
    )
    return TestClient(app)


def test_disposable_migration_and_restart_recovery(tmp_path: Path) -> None:
    db_file = tmp_path / "disposable_migration.db"
    store1 = WorkbenchStore(db_path=db_file)
    assert store1.schema_version() == 2

    projects = store1.list_projects()
    ids = {p["id"] for p in projects}
    assert {
        "proj-visual-inspection",
        "proj-agent-eval",
        "proj-runtime-bench",
        "proj-audio-brief",
    }.issubset(ids)

    # Simulate an unfinished running job left behind before restart
    run = store1.create_run(
        project_id="proj-visual-inspection",
        workflow_version_id="wf-visual-inspection-v1",
        target_id="target-offline-fixture",
        mode="optimized",
        actor="operator",
        scopes=["run:read", "run:execute"],
        seed=42,
        budgets={"max_steps": 8},
        input_payload={},
    )
    store1.update_run(run["id"], status="running")

    # Reopen store + engine on the same DB -> unfinished run becomes interrupted
    store2 = WorkbenchStore(db_path=db_file)
    engine2 = WorkbenchEngine(store2)
    recovered = store2.get_run(run["id"])
    assert recovered is not None
    assert recovered["status"] == "interrupted"

    # Reopened project still sees its prior run
    reopened_runs = store2.list_runs(project_id="proj-visual-inspection")
    assert any(r["id"] == run["id"] for r in reopened_runs)
    assert engine2.get_hardware_profile()["source"] == "measured"


def test_flagship_visual_inspection_end_to_end_and_approval_idempotency(tmp_path: Path) -> None:
    client = _make_client(tmp_path)

    # Start flagship Visual Inspection Run with idempotency key
    resp = client.post(
        "/api/workbench/runs",
        json={
            "project_id": "proj-visual-inspection",
            "mode": "optimized",
            "seed": 42,
            "idempotency_key": "idem-vis-001",
        },
    )
    assert resp.status_code == 200, resp.text
    dossier = resp.json()
    run_id = dossier["run"]["id"]
    assert dossier["run"]["status"] == "awaiting_approval"

    # Idempotent run retry returns the exact same run_id
    resp_dup = client.post(
        "/api/workbench/runs",
        json={
            "project_id": "proj-visual-inspection",
            "mode": "optimized",
            "seed": 42,
            "idempotency_key": "idem-vis-001",
        },
    )
    assert resp_dup.status_code == 200
    assert resp_dup.json()["run"]["id"] == run_id

    # Verify all linked artifacts exist for the same run_id
    art_types = {a["artifact_type"] for a in dossier["artifacts"]}
    assert {
        "sensor_sequence",
        "inspection_report",
        "eval_scorecard",
        "performance_profile",
        "media_sync_manifest",
    }.issubset(art_types)

    # Verify non-actuating isolation and explicit frame references
    report = next(a["data"] for a in dossier["artifacts"] if a["artifact_type"] == "inspection_report")
    assert report["findings"]["actuation_allowed"] is False
    assert report["findings"]["defects"][0]["frame_id"] == "frame-002"
    assert report["findings"]["uncertain_evidence"][0]["frame_id"] == "frame-003"

    scorecard = next(a["data"] for a in dossier["artifacts"] if a["artifact_type"] == "eval_scorecard")
    assert scorecard["gate_pass"] is True

    # Approval gate checks: tampered payload digest must be rejected (409)
    appr = dossier["approvals"][0]
    bad_appr = client.post(
        f"/api/workbench/runs/{run_id}/approvals/{appr['id']}",
        json={
            "approve": True,
            "expected_payload_sha256": "0" * 64,
            "actor": "reviewer",
        },
    )
    assert bad_appr.status_code == 409

    # Missing approval scope must be rejected (403)
    no_scope = client.post(
        f"/api/workbench/runs/{run_id}/approvals/{appr['id']}",
        json={
            "approve": True,
            "expected_payload_sha256": appr["payload_sha256"],
            "actor": "reviewer",
            "scopes": ["run:read"],
        },
    )
    assert no_scope.status_code == 403

    # Valid approval dispatches simulated review queue entry
    good_appr = client.post(
        f"/api/workbench/runs/{run_id}/approvals/{appr['id']}",
        json={
            "approve": True,
            "expected_payload_sha256": appr["payload_sha256"],
            "actor": "reviewer",
            "decision_note": "Confirmed J4-CAP fracture on frame-002.",
        },
    )
    assert good_appr.status_code == 200
    body = good_appr.json()
    assert body["approval"]["status"] == "approved"
    assert body["run"]["status"] == "completed"
    assert body["idempotent_replay"] is False
    queue_id = body["approval"]["executed_result"]["simulated_queue_entry_id"]

    # Repeating the exact approval is idempotent (no duplicate queue entry)
    repeat_appr = client.post(
        f"/api/workbench/runs/{run_id}/approvals/{appr['id']}",
        json={
            "approve": True,
            "expected_payload_sha256": appr["payload_sha256"],
            "actor": "reviewer",
        },
    )
    assert repeat_appr.status_code == 200
    assert repeat_appr.json()["idempotent_replay"] is True
    assert repeat_appr.json()["approval"]["executed_result"]["simulated_queue_entry_id"] == queue_id


def test_policy_blocking_cancellation_timeout_absent_frame_and_runtime_failure(tmp_path: Path) -> None:
    client = _make_client(tmp_path)

    # 1. Unauthorized actor blocked
    r_unauth = client.post(
        "/api/workbench/runs",
        json={"project_id": "proj-visual-inspection", "actor": "intruder"},
    )
    assert r_unauth.status_code == 403

    # 2. Actuating tool strictly blocked by non-actuating safety policy
    r_actuate = client.post(
        "/api/workbench/runs",
        json={
            "project_id": "proj-visual-inspection",
            "attempted_blocked_tool": "actuate_conveyor_stop",
        },
    )
    assert r_actuate.status_code == 403

    # 3. Absent frame scenario explicitly flags missing evidence
    r_absent = client.post(
        "/api/workbench/runs",
        json={
            "project_id": "proj-visual-inspection",
            "input_overrides": {"drop_frame_id": "frame-003"},
        },
    )
    assert r_absent.status_code == 200
    rep = next(a["data"] for a in r_absent.json()["artifacts"] if a["artifact_type"] == "inspection_report")
    assert len(rep["findings"]["absent_frames"]) == 1
    assert rep["findings"]["absent_frames"][0]["frame_id"] == "frame-003"

    # 4. Cancellation after step 1 + cancellation of awaiting_approval run blocks approval
    r_cancel = client.post(
        "/api/workbench/runs",
        json={"project_id": "proj-visual-inspection", "simulate_cancel_after_step": 1},
    )
    assert r_cancel.status_code == 200
    assert r_cancel.json()["run"]["status"] == "cancelled"

    run_await = r_absent.json()["run"]["id"]
    appr_await = r_absent.json()["approvals"][0]
    c_resp = client.post(f"/api/workbench/runs/{run_await}/cancel", json={"actor": "operator"})
    assert c_resp.status_code == 200
    assert c_resp.json()["run"]["status"] == "cancelled"
    post_cancel_appr = client.post(
        f"/api/workbench/runs/{run_await}/approvals/{appr_await['id']}",
        json={"approve": True, "expected_payload_sha256": appr_await["payload_sha256"]},
    )
    assert post_cancel_appr.status_code == 409

    # 5. Timeout handling
    r_to = client.post(
        "/api/workbench/runs",
        json={"project_id": "proj-visual-inspection", "simulate_timeout": True},
    )
    assert r_to.status_code == 200
    assert r_to.json()["run"]["status"] == "timed_out"

    # 6. Unconfigured runtime fails cleanly without fallback, or names fallback when permitted
    r_fail_rt = client.post(
        "/api/workbench/runs",
        json={
            "project_id": "proj-visual-inspection",
            "target_id": "target-vllm-remote",
            "allow_fallback_to_fixture": False,
        },
    )
    assert r_fail_rt.status_code == 200
    assert r_fail_rt.json()["run"]["status"] == "failed"

    r_fb = client.post(
        "/api/workbench/runs",
        json={
            "project_id": "proj-visual-inspection",
            "target_id": "target-vllm-remote",
            "allow_fallback_to_fixture": True,
        },
    )
    assert r_fb.status_code == 200
    assert r_fb.json()["run"]["status"] == "awaiting_approval"
    assert "Fallback" in (r_fb.json()["events"][0]["payload"]["fallback_used"] or "")


def test_workflow_revisions_diff_replay_and_streaming_voice_chat(tmp_path: Path) -> None:
    client = _make_client(tmp_path)

    # Create v2 workflow revision & diff v1 -> v2
    wf_resp = client.post(
        "/api/workbench/projects/proj-visual-inspection/workflows",
        json={
            "label": "v2 — Stricter Glare Prompt",
            "prompt_template": "Inspect synthetic PCB frames for {objective}. Always cite frame_id and glare lux.",
            "system_instructions": "Non-actuating mode strictly enforced.",
            "activate": True,
        },
    )
    assert wf_resp.status_code == 200
    wf2_id = wf_resp.json()["workflow_version"]["id"]

    diff_resp = client.get(
        "/api/workbench/workflows/diff",
        params={"from_id": "wf-visual-inspection-v1", "to_id": wf2_id},
    )
    assert diff_resp.status_code == 200
    assert len(diff_resp.json()["prompt_diff"]) > 0

    # Baseline run vs Replay optimized run + comparison
    r1 = client.post(
        "/api/workbench/runs",
        json={"project_id": "proj-visual-inspection", "mode": "baseline", "seed": 99},
    ).json()
    r2 = client.post(
        f"/api/workbench/runs/{r1['run']['id']}/replay",
        json={"mode": "optimized"},
    ).json()
    cmp = client.get(
        f"/api/workbench/runs/compare/{r1['run']['id']}/{r2['run']['id']}"
    )
    assert cmp.status_code == 200
    assert cmp.json()["same_seed"] is True
    assert cmp.json()["deltas"]["tokens"]["delta"] < 0

    # Streaming chat bound to run_id with provisional deltas + committed findings
    stream_resp = client.post(
        f"/api/workbench/runs/{r2['run']['id']}/chat/stream",
        json={"question": "Which frame had the defect?", "selected_frame_id": "frame-002"},
    )
    assert stream_resp.status_code == 200
    text = stream_resp.text
    assert "event: delta" in text
    assert "event: committed" in text
    assert "frame-002" in text

    # Voice turn with TTS synthesis & measured eos_to_first_audio_ms
    voice_resp = client.post(
        f"/api/workbench/runs/{r2['run']['id']}/chat",
        json={"question": "Summarize the inspection outcome", "synthesize_audio": True},
    )
    assert voice_resp.status_code == 200
    vb = voice_resp.json()
    assert vb["audio_wav_base64"] is not None
    assert vb["eos_to_first_audio_ms"] >= 0
    raw_wav = base64.b64decode(vb["audio_wav_base64"])
    assert raw_wav[:4] == b"RIFF"


def test_secondary_workflows_audio_workspace_and_benchmarks(tmp_path: Path) -> None:
    client = _make_client(tmp_path)

    # 1. Text-only Agent Eval (including explicit failing fixture identification)
    ev_fail = client.post(
        "/api/workbench/runs",
        json={"project_id": "proj-agent-eval", "input_overrides": {"force_fail_case": True}},
    )
    assert ev_fail.status_code == 200
    sc = next(a["data"] for a in ev_fail.json()["artifacts"] if a["artifact_type"] == "eval_scorecard")
    assert sc["gate_pass"] is False
    assert any(not c["passed"] and c.get("failure_reason") for c in sc["cases"])

    # 2. Audio-only project + cue edit + honest live-unconfigured handling + cancellation
    au = client.post("/api/workbench/runs", json={"project_id": "proj-audio-brief"})
    assert au.status_code == 200
    au_run_id = au.json()["run"]["id"]
    job = au.json()["audio_jobs"][0]
    assert job["provider_mode"] == "offline_procedural_fixture"
    assert job["wav_base64"] is not None

    # Edit cue timing & mute second cue
    cues = list(job["cue_sheet"]["cues"])
    cues[0]["duration_ms"] = 1200
    cues[1]["muted"] = True
    upd = client.post(f"/api/workbench/runs/{au_run_id}/audio", json={"cues": cues})
    assert upd.status_code == 200
    assert upd.json()["audio_job"]["cue_sheet"]["cues"][0]["version"] >= 2

    # Requesting unconfigured live sound provider reports honest failure & preserves cue sheet
    live_fail = client.post(
        f"/api/workbench/runs/{au_run_id}/audio",
        json={"requested_provider": "live_sound_gen"},
    )
    assert live_fail.status_code == 200
    assert live_fail.json()["audio_job"]["status"] == "failed"
    assert live_fail.json()["audio_job"]["provider_mode"] == "live_unconfigured"
    assert len(live_fail.json()["audio_job"]["cue_sheet"]["cues"]) == len(cues)

    # Cancel audio job
    canc = client.post(f"/api/workbench/audio/{upd.json()['audio_job']['id']}/cancel")
    assert canc.status_code == 200
    assert canc.json()["audio_job"]["status"] == "cancelled"

    # 3. Runtime Benchmark + Portable External Import + CSV/JSON export
    b_run = client.post(
        "/api/workbench/benchmarks/run",
        json={"label": "Local M-Series Optimized", "mode": "optimized", "iterations": 8, "concurrency": 2},
    )
    assert b_run.status_code == 200
    assert b_run.json()["report"]["source"] == "measured"

    b_imp = client.post(
        "/api/workbench/benchmarks/import",
        json={
            "label": "External H100 vLLM FP8 Reference",
            "target_id": "target-vllm-remote",
            "hardware": {"accelerator": "NVIDIA H100 80GB SXM"},
            "workload": {"name": "visual_inspection_multi_step_agent", "mode": "fp8"},
            "metrics": {"p50_latency_ms": 14.2, "p95_latency_ms": 21.8, "tokens_per_sec": 1420.0},
        },
    )
    assert b_imp.status_code == 200
    assert b_imp.json()["report"]["source"] == "imported"

    csv_resp = client.get("/api/workbench/benchmarks/export.csv")
    assert csv_resp.status_code == 200
    assert "External H100 vLLM FP8 Reference" in csv_resp.text


def test_measured_benchmark_achieves_at_least_20pct_p95_improvement() -> None:
    baseline = run_controlled_benchmark(mode="baseline", iterations=12, concurrency=4, warmup=2, seed=42)
    optimized = run_controlled_benchmark(mode="optimized", iterations=12, concurrency=4, warmup=2, seed=42)

    b_p95 = baseline["metrics"]["p95_latency_ms"]
    o_p95 = optimized["metrics"]["p95_latency_ms"]
    improvement_pct = ((b_p95 - o_p95) / b_p95) * 100.0

    assert baseline["metrics"]["quality_gate_preserved"] is True
    assert optimized["metrics"]["quality_gate_preserved"] is True
    assert improvement_pct >= 20.0, f"Expected >= 20% p95 reduction, got {improvement_pct:.2f}%"

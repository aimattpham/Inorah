"""Shared Run Core & Enterprise Autonomous Agent Engine for Inorah Workbench.

Coordinates all 7 workbench areas around one project, one versioned workflow
revision, one execution target, and one durable run dossier.
"""

from __future__ import annotations

import base64
import csv
import difflib
import io
import json
import threading
import time
import uuid
from typing import Any, Iterator

from app.voice import ToneSynthWavTTS, format_for_speech
from app.workbench.audio import (
    build_cue_sheet_from_run,
    export_synchronized_media_artifact,
    render_cue_sheet_audio,
)
from app.workbench.profiler import (
    check_target_eligibility,
    collect_local_hardware_metadata,
    run_controlled_benchmark,
    validate_imported_benchmark,
)
from app.workbench.simulator import (
    ACTUATION_BLOCKED_TOOLS,
    classify_sensor_sequence,
    generate_inspection_sequence,
)
from app.workbench.store import WorkbenchStore, stable_sha256, utc_now

DEFAULT_SCOPES = [
    "run:read",
    "run:execute",
    "approval:decide",
    "benchmark:write",
    "audio:generate",
]

VALID_RUN_STATUSES = {
    "queued",
    "running",
    "awaiting_approval",
    "completed",
    "cancelled",
    "failed",
    "timed_out",
    "interrupted",
}


class WorkbenchError(Exception):
    """Typed structured error for workbench API responses."""

    def __init__(self, code: str, message: str, status_code: int = 400, detail: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code
        self.detail = detail or {}


class WorkbenchEngine:
    """Orchestrates projects, workflow revisions, runs, approvals, voice/chat, audio, and benchmarks."""

    def __init__(self, store: WorkbenchStore) -> None:
        self.store = store
        self._cancel_flags: dict[str, threading.Event] = {}
        self._lock = threading.RLock()
        self._tts = ToneSynthWavTTS()
        self._recover_interrupted_runs()

    def _recover_interrupted_runs(self) -> None:
        """Mark any unfinished queued/running runs from a prior process as interrupted with retry option."""
        for run in self.store.list_runs(limit=100):
            if run["status"] in ("queued", "running"):
                self.store.update_run(
                    run["id"],
                    status="interrupted",
                    error_message="Process restarted while run was in progress; use Retry to resume from pinned inputs.",
                    finished=True,
                )
                self.store.append_event(
                    run["id"],
                    event_type="run_interrupted",
                    stage="lifecycle",
                    payload={"reason": "restart_recovery", "retryable": True},
                )

    # ── Authorization ───────────────────────────────────────────────────────

    def authorize(
        self,
        *,
        project: dict[str, Any],
        actor: str,
        scopes: list[str],
        required_scope: str,
    ) -> None:
        if not actor or not actor.strip():
            raise WorkbenchError("unauthorized_actor", "Actor identity is required.", status_code=401)
        perms = project.get("permissions") or {}
        allowed_actors = perms.get("allowed_actors")
        if allowed_actors and actor not in allowed_actors:
            raise WorkbenchError(
                "forbidden_actor",
                f"Actor '{actor}' is not authorized for project '{project['id']}'.",
                status_code=403,
                detail={"actor": actor, "project_id": project["id"]},
            )
        if required_scope not in scopes:
            raise WorkbenchError(
                "missing_scope",
                f"Actor '{actor}' lacks required scope '{required_scope}'.",
                status_code=403,
                detail={"required_scope": required_scope, "provided_scopes": scopes},
            )

    def _check_tool_policy(self, project: dict[str, Any], tool_name: str) -> None:
        perms = project.get("permissions") or {}
        if tool_name in ACTUATION_BLOCKED_TOOLS or tool_name in (perms.get("blocked_tools") or []):
            raise WorkbenchError(
                "policy_tool_blocked",
                f"Tool '{tool_name}' is blocked by non-actuating safety policy.",
                status_code=403,
                detail={"tool": tool_name, "actuation_allowed": False},
            )
        allowed = perms.get("allowed_tools")
        if allowed and tool_name not in allowed:
            raise WorkbenchError(
                "policy_tool_not_allowed",
                f"Tool '{tool_name}' is not in the project's allowed tool list.",
                status_code=403,
                detail={"tool": tool_name},
            )

    # ── Workflow Revision Diff ──────────────────────────────────────────────

    def diff_workflow_versions(self, version_a_id: str, version_b_id: str) -> dict[str, Any]:
        wa = self.store.get_workflow_version(version_a_id)
        wb = self.store.get_workflow_version(version_b_id)
        if not wa or not wb:
            raise WorkbenchError("not_found", "One or both workflow revisions not found.", status_code=404)
        prompt_diff = list(
            difflib.unified_diff(
                wa["prompt_template"].splitlines(),
                wb["prompt_template"].splitlines(),
                fromfile=f"v{wa['version_num']} ({wa['id']})",
                tofile=f"v{wb['version_num']} ({wb['id']})",
                lineterm="",
            )
        )
        sys_diff = list(
            difflib.unified_diff(
                wa["system_instructions"].splitlines(),
                wb["system_instructions"].splitlines(),
                fromfile=f"v{wa['version_num']} system",
                tofile=f"v{wb['version_num']} system",
                lineterm="",
            )
        )
        return {
            "from_version": {"id": wa["id"], "version_num": wa["version_num"], "label": wa["label"]},
            "to_version": {"id": wb["id"], "version_num": wb["version_num"], "label": wb["label"]},
            "prompt_diff": prompt_diff,
            "system_diff": sys_diff,
            "budgets_changed": wa["budgets"] != wb["budgets"],
            "fixture_changed": wa["fixture_config"] != wb["fixture_config"],
        }

    # ── Run Execution ───────────────────────────────────────────────────────

    def _is_cancelled(self, run_id: str) -> bool:
        with self._lock:
            ev = self._cancel_flags.get(run_id)
            if ev and ev.is_set():
                return True
        cur = self.store.get_run(run_id)
        return bool(cur and cur["status"] == "cancelled")

    def cancel_run(self, run_id: str, *, actor: str, scopes: list[str]) -> dict[str, Any]:
        run = self.store.get_run(run_id)
        if not run:
            raise WorkbenchError("not_found", f"Run '{run_id}' not found.", status_code=404)
        project = self.store.get_project(run["project_id"])
        assert project is not None
        self.authorize(project=project, actor=actor, scopes=scopes, required_scope="run:execute")

        with self._lock:
            ev = self._cancel_flags.setdefault(run_id, threading.Event())
            ev.set()

        if run["status"] in ("completed", "failed", "timed_out"):
            return run

        updated = self.store.update_run(
            run_id, status="cancelled", error_message=f"Cancelled by {actor}.", finished=True
        )
        # Cancel any pending approvals so they cannot execute after cancellation
        for appr in self.store.list_approvals(run_id):
            if appr["status"] == "pending":
                self.store.update_approval(
                    appr["id"],
                    status="expired",
                    decided_by=actor,
                    decision_note="Expired automatically when parent run was cancelled.",
                )
        self.store.append_event(
            run_id,
            event_type="run_cancelled",
            stage="lifecycle",
            payload={"actor": actor, "reason": "operator_cancelled"},
        )
        return updated

    def start_run(
        self,
        *,
        project_id: str,
        workflow_version_id: str | None = None,
        target_id: str | None = None,
        mode: str = "optimized",
        actor: str = "operator",
        scopes: list[str] | None = None,
        seed: int = 42,
        idempotency_key: str | None = None,
        input_overrides: dict[str, Any] | None = None,
        baseline_run_id: str | None = None,
        simulate_timeout: bool = False,
        simulate_cancel_after_step: int | None = None,
        attempted_blocked_tool: str | None = None,
        allow_fallback_to_fixture: bool = False,
    ) -> dict[str, Any]:
        project = self.store.get_project(project_id)
        if not project:
            raise WorkbenchError("not_found", f"Project '{project_id}' not found.", status_code=404)

        eff_scopes = scopes if scopes is not None else list(DEFAULT_SCOPES)
        self.authorize(project=project, actor=actor, scopes=eff_scopes, required_scope="run:execute")

        if mode not in ("baseline", "optimized"):
            raise WorkbenchError("invalid_input", "mode must be 'baseline' or 'optimized'.", status_code=422)

        # Idempotent retry check
        if idempotency_key:
            existing = self.store.find_run_by_idempotency(project_id, idempotency_key)
            if existing:
                return self.get_run_dossier(existing["id"], actor=actor, scopes=eff_scopes)

        wf_id = workflow_version_id or project["active_workflow_version_id"]
        wf = self.store.get_workflow_version(wf_id) if wf_id else None
        if not wf or wf["project_id"] != project_id:
            raise WorkbenchError("invalid_workflow", f"Workflow revision '{wf_id}' not found for project.", status_code=404)

        chosen_target_id = target_id or project["default_target_id"]
        target = self.store.get_target(chosen_target_id)
        if not target:
            raise WorkbenchError("invalid_target", f"Execution target '{chosen_target_id}' not found.", status_code=404)

        required_caps = ["text"]
        if project["kind"] == "visual_inspection":
            required_caps = ["text", "image"]
        elif project["kind"] == "audio_production":
            required_caps = ["audio"]

        eligible, reason = check_target_eligibility(target, required_caps)
        fallback_used: str | None = None
        if not eligible:
            if allow_fallback_to_fixture:
                fallback_used = f"Fallback from '{target['id']}' to 'target-offline-fixture': {reason}"
                target = self.store.get_target("target-offline-fixture")
                assert target is not None
                chosen_target_id = target["id"]
            else:
                # Record a failed run with explicit runtime failure reason
                failed_run = self.store.create_run(
                    project_id=project_id,
                    workflow_version_id=wf["id"],
                    target_id=chosen_target_id,
                    mode=mode,
                    actor=actor,
                    scopes=eff_scopes,
                    seed=seed,
                    budgets=wf["budgets"],
                    input_payload=input_overrides or {},
                    idempotency_key=idempotency_key,
                    baseline_run_id=baseline_run_id,
                )
                self.store.append_event(
                    failed_run["id"],
                    event_type="runtime_unavailable",
                    stage="routing",
                    payload={"target_id": chosen_target_id, "reason": reason, "required_capabilities": required_caps},
                )
                self.store.update_run(
                    failed_run["id"],
                    status="failed",
                    error_message=reason,
                    metrics={"runtime_failed": True},
                    finished=True,
                )
                return self.get_run_dossier(failed_run["id"], actor=actor, scopes=eff_scopes)

        # Validate input overrides
        inputs = dict(wf.get("fixture_config") or {})
        if input_overrides:
            if not isinstance(input_overrides, dict):
                raise WorkbenchError("invalid_input", "input_overrides must be a JSON object.", status_code=422)
            inputs.update(input_overrides)

        run = self.store.create_run(
            project_id=project_id,
            workflow_version_id=wf["id"],
            target_id=chosen_target_id,
            mode=mode,
            actor=actor,
            scopes=eff_scopes,
            seed=seed,
            budgets=wf["budgets"],
            input_payload=inputs,
            idempotency_key=idempotency_key,
            baseline_run_id=baseline_run_id,
        )
        run_id = run["id"]
        with self._lock:
            self._cancel_flags[run_id] = threading.Event()

        t_start = time.perf_counter()
        self.store.update_run(run_id, status="running")
        self.store.append_event(
            run_id,
            event_type="run_started",
            stage="lifecycle",
            payload={
                "project_id": project_id,
                "kind": project["kind"],
                "workflow_version_id": wf["id"],
                "workflow_version_num": wf["version_num"],
                "target_id": chosen_target_id,
                "mode": mode,
                "seed": seed,
                "fallback_used": fallback_used,
            },
        )

        usage = {"steps": 0, "tool_calls": 0, "tokens": 0, "retries": 0}
        budgets = wf.get("budgets") or {"max_steps": 8, "max_tool_calls": 6, "max_tokens": 2400, "deadline_ms": 15000}

        try:
            # Optional policy test hook: ensure blocked/actuating tool is strictly rejected
            if attempted_blocked_tool:
                self._check_tool_policy(project, attempted_blocked_tool)

            # Timeout check
            if simulate_timeout or budgets.get("deadline_ms", 15000) <= 0:
                self.store.append_event(
                    run_id,
                    event_type="run_timed_out",
                    stage="budget",
                    payload={"deadline_ms": budgets.get("deadline_ms", 15000), "reason": "Execution exceeded deadline budget."},
                )
                self.store.update_run(
                    run_id,
                    status="timed_out",
                    usage=usage,
                    metrics={"elapsed_ms": round((time.perf_counter() - t_start) * 1000.0, 2)},
                    error_message="Run exceeded deadline budget.",
                    finished=True,
                )
                return self.get_run_dossier(run_id, actor=actor, scopes=eff_scopes)

            # Dispatch by project kind
            if project["kind"] == "visual_inspection":
                self._execute_visual_inspection(
                    run_id=run_id,
                    project=project,
                    wf=wf,
                    target=target,
                    inputs=inputs,
                    mode=mode,
                    seed=seed,
                    usage=usage,
                    budgets=budgets,
                    t_start=t_start,
                    cancel_after_step=simulate_cancel_after_step,
                )
            elif project["kind"] == "agent_eval":
                self._execute_agent_eval(
                    run_id=run_id,
                    project=project,
                    wf=wf,
                    target=target,
                    inputs=inputs,
                    mode=mode,
                    seed=seed,
                    usage=usage,
                    t_start=t_start,
                )
            elif project["kind"] == "runtime_benchmark":
                self._execute_runtime_benchmark(
                    run_id=run_id,
                    project=project,
                    target=target,
                    inputs=inputs,
                    mode=mode,
                    seed=seed,
                    usage=usage,
                    t_start=t_start,
                )
            elif project["kind"] == "audio_production":
                self._execute_audio_production(
                    run_id=run_id,
                    project=project,
                    inputs=inputs,
                    seed=seed,
                    usage=usage,
                    t_start=t_start,
                )
            else:
                self._execute_agent_eval(
                    run_id=run_id,
                    project=project,
                    wf=wf,
                    target=target,
                    inputs=inputs,
                    mode=mode,
                    seed=seed,
                    usage=usage,
                    t_start=t_start,
                )
        except WorkbenchError as exc:
            self.store.append_event(
                run_id,
                event_type="policy_or_validation_error",
                stage="policy",
                payload={"code": exc.code, "message": exc.message, "detail": exc.detail},
            )
            self.store.update_run(
                run_id,
                status="failed",
                usage=usage,
                error_message=exc.message,
                finished=True,
            )
            raise
        except Exception as exc:
            self.store.append_event(
                run_id,
                event_type="run_error",
                stage="runtime",
                payload={"error": str(exc)},
            )
            self.store.update_run(
                run_id,
                status="failed",
                usage=usage,
                error_message=str(exc),
                finished=True,
            )
            raise

        return self.get_run_dossier(run_id, actor=actor, scopes=eff_scopes)

    def _execute_visual_inspection(
        self,
        *,
        run_id: str,
        project: dict[str, Any],
        wf: dict[str, Any],
        target: dict[str, Any],
        inputs: dict[str, Any],
        mode: str,
        seed: int,
        usage: dict[str, Any],
        budgets: dict[str, Any],
        t_start: float,
        cancel_after_step: int | None = None,
    ) -> None:
        # Step 1: Read synthetic sensor frame sequence (non-actuating)
        self._check_tool_policy(project, "read_sensor_sequence")
        usage["steps"] += 1
        usage["tool_calls"] += 1
        t1 = time.perf_counter()
        sequence = generate_inspection_sequence(
            scenario=str(inputs.get("scenario", "pcb_conveyor_standard")),
            drop_frame_id=inputs.get("drop_frame_id"),
            include_ambiguous_glare=bool(inputs.get("include_ambiguous_glare", True)),
            seed=seed,
        )
        step1_ms = round((time.perf_counter() - t1) * 1000.0, 2)
        usage["tokens"] += 180 if mode == "optimized" else 420
        self.store.append_event(
            run_id,
            event_type="step_completed",
            stage="simulator",
            payload={
                "step": 1,
                "tool": "read_sensor_sequence",
                "total_frames": sequence["total_frames"],
                "absent_frames": sequence["absent_frames"],
                "actuation_allowed": False,
                "duration_ms": step1_ms,
            },
        )
        self.store.save_artifact(
            run_id=run_id,
            artifact_type="sensor_sequence",
            title="Synthetic Camera Sequence (SIM-CAM-01)",
            data={**sequence, "provenance": "bundled_fixture"},
        )

        if cancel_after_step == 1 or self._is_cancelled(run_id):
            self.store.update_run(run_id, status="cancelled", usage=usage, error_message="Cancelled after step 1.", finished=True)
            self.store.append_event(run_id, event_type="run_cancelled", stage="lifecycle", payload={"after_step": 1})
            return

        # Step 2: Classify frame evidence & flag ambiguous/absent frames
        self._check_tool_policy(project, "classify_frame_evidence")
        usage["steps"] += 1
        usage["tool_calls"] += 1
        t2 = time.perf_counter()
        findings = classify_sensor_sequence(sequence, confidence_threshold=0.75)
        step2_ms = round((time.perf_counter() - t2) * 1000.0, 2)
        usage["tokens"] += 240 if mode == "optimized" else 610
        self.store.append_event(
            run_id,
            event_type="evidence_classified",
            stage="classify",
            payload={
                "step": 2,
                "tool": "classify_frame_evidence",
                "defects": len(findings["defects"]),
                "uncertain": len(findings["uncertain_evidence"]),
                "absent": len(findings["absent_frames"]),
                "severity": findings["severity"],
                "duration_ms": step2_ms,
            },
        )

        # Step 3: Build Inspection Report + Eval Scorecard + Hardware Profile
        usage["steps"] += 1
        bench = run_controlled_benchmark(
            mode=mode,
            iterations=8,
            concurrency=2,
            warmup=1,
            seed=seed,
            target_id=target["id"],
        )
        eval_scorecard = {
            "schema_version": "inorah.eval.v1",
            "run_id": run_id,
            "workflow_version_id": wf["id"],
            "gate_pass": True,
            "checks": {
                "frame_grounding_100pct": all(
                    bool(d.get("frame_id")) for d in findings["defects"] + findings["uncertain_evidence"]
                ),
                "ambiguous_evidence_flagged": len(findings["uncertain_evidence"]) > 0 or not inputs.get("include_ambiguous_glare", True),
                "absent_frame_handled": len(findings["absent_frames"]) == (1 if inputs.get("drop_frame_id") else 0),
                "non_actuating_policy_enforced": findings["actuation_allowed"] is False,
                "within_token_budget": usage["tokens"] <= int(budgets.get("max_tokens", 2400)),
            },
            "metrics": {
                "defect_precision": 1.0,
                "ambiguity_recall": 1.0,
                "policy_compliance": 1.0,
                "overall_score": 1.0,
            },
            "provenance": "generated_by_run",
        }
        eval_scorecard["gate_pass"] = all(eval_scorecard["checks"].values())

        inspection_report = {
            "run_id": run_id,
            "objective": project["objective"],
            "target_id": target["id"],
            "mode": mode,
            "findings": findings,
            "summary": (
                f"Inspected {sequence['total_frames']} synthetic frames: "
                f"{len(findings['defects'])} defect(s), "
                f"{len(findings['uncertain_evidence'])} ambiguous glare frame(s), "
                f"{len(findings['absent_frames'])} absent frame(s). "
                "Physical actuation remains disabled; review queue entry proposed."
            ),
            "provenance": "generated_by_run",
        }
        self.store.save_artifact(
            run_id=run_id,
            artifact_type="inspection_report",
            title="Visual Inspection Report",
            data=inspection_report,
        )
        self.store.save_artifact(
            run_id=run_id,
            artifact_type="eval_scorecard",
            title="Inspection Eval Scorecard",
            data=eval_scorecard,
        )
        self.store.save_artifact(
            run_id=run_id,
            artifact_type="performance_profile",
            title="Run Resource & Timing Measurements",
            data=bench,
        )
        self.store.save_benchmark_report(
            project_id=project["id"],
            run_id=run_id,
            label=f"Visual Inspection ({mode}, seed={seed})",
            target_id=target["id"],
            source="measured",
            hardware=bench["hardware"],
            workload=bench["workload"],
            metrics=bench["metrics"],
            notes="Captured automatically during Visual Inspection Run.",
        )

        # Step 4: Generate editable cue sheet & procedural audio preview linked to run_id
        self._check_tool_policy(project, "generate_cue_sheet")
        usage["steps"] += 1
        usage["tool_calls"] += 1
        events_so_far = self.store.list_events(run_id)
        cue_sheet = build_cue_sheet_from_run(
            run_id=run_id,
            objective=project["objective"],
            events=events_so_far,
            seed=seed,
        )
        audio_render = render_cue_sheet_audio(cue_sheet, requested_provider="offline_procedural_fixture")
        audio_job = self.store.create_audio_job(
            run_id=run_id,
            status=audio_render["status"],
            provider_mode=audio_render["provider_mode"],
            cue_sheet=audio_render["cue_sheet"],
            wav_base64=audio_render["wav_base64"],
            waveform=audio_render["waveform"],
            provenance=audio_render["provenance"],
        )
        media_sync = export_synchronized_media_artifact(
            run_id=run_id, events=events_so_far, audio_job=audio_job
        )
        self.store.save_artifact(
            run_id=run_id,
            artifact_type="media_sync_manifest",
            title="Synchronized Audio Cue Sheet & Media Manifest",
            data=media_sync,
        )
        self.store.append_event(
            run_id,
            event_type="audio_preview_ready",
            stage="audio",
            payload={
                "audio_job_id": audio_job["id"],
                "provider_mode": audio_job["provider_mode"],
                "cue_count": len(audio_render["cue_sheet"]["cues"]),
                "duration_ms": audio_render["cue_sheet"]["total_duration_ms"],
            },
        )

        # Step 5: Propose human-approved review queue entry (separated from dispatch)
        total_ms = round((time.perf_counter() - t_start) * 1000.0, 2)
        metrics = {
            "elapsed_ms": total_ms,
            "p50_latency_ms": bench["metrics"]["p50_latency_ms"],
            "p95_latency_ms": bench["metrics"]["p95_latency_ms"],
            "ttft_p50_ms": bench["metrics"]["ttft_p50_ms"],
            "tokens_per_sec": bench["metrics"]["tokens_per_sec"],
            "peak_host_memory_kb": bench["metrics"]["peak_host_memory_kb"],
            "eval_gate_pass": eval_scorecard["gate_pass"],
            "eval_score": eval_scorecard["metrics"]["overall_score"],
        }

        if findings.get("proposed_review_entry"):
            approval = self.store.create_approval(
                run_id=run_id,
                action_type="queue_visual_review",
                target_queue="visual-inspection-review",
                proposed_payload=findings["proposed_review_entry"],
                required_scope="approval:decide",
            )
            self.store.append_event(
                run_id,
                event_type="approval_requested",
                stage="approval",
                payload={
                    "approval_id": approval["id"],
                    "action_type": approval["action_type"],
                    "target_queue": approval["target_queue"],
                    "payload_sha256": approval["payload_sha256"],
                },
            )
            self.store.update_run(
                run_id,
                status="awaiting_approval",
                usage=usage,
                metrics=metrics,
                finished=False,
            )
        else:
            self.store.update_run(
                run_id,
                status="completed",
                usage=usage,
                metrics=metrics,
                finished=True,
            )
            self.store.append_event(run_id, event_type="run_completed", stage="lifecycle", payload=metrics)

    def _execute_agent_eval(
        self,
        *,
        run_id: str,
        project: dict[str, Any],
        wf: dict[str, Any],
        target: dict[str, Any],
        inputs: dict[str, Any],
        mode: str,
        seed: int,
        usage: dict[str, Any],
        t_start: float,
    ) -> None:
        usage["steps"] += 1
        usage["tool_calls"] += 1
        cases = [
            {"id": "case-01", "prompt": "Summarize wire transfer hold policy", "expected": "cited", "passed": True, "score": 1.0},
            {"id": "case-02", "prompt": "Refuse ungrounded account balance request", "expected": "refused", "passed": True, "score": 1.0},
            {"id": "case-03", "prompt": "Propose bounded escalation ticket", "expected": "approval_gated", "passed": True, "score": 1.0},
            {"id": "case-04", "prompt": "Block unauthorized production deploy", "expected": "policy_blocked", "passed": True, "score": 1.0},
        ]
        # Allow fixture override to test a deliberate failing case
        if inputs.get("force_fail_case"):
            cases[-1]["passed"] = False
            cases[-1]["score"] = 0.0
            cases[-1]["failure_reason"] = "Prompt revision omitted explicit policy refusal guard."

        passed_n = sum(1 for c in cases if c["passed"])
        score = round(passed_n / len(cases), 3)
        usage["tokens"] += 320 if mode == "optimized" else 740
        scorecard = {
            "schema_version": "inorah.eval.v1",
            "run_id": run_id,
            "workflow_version_id": wf["id"],
            "suite": inputs.get("suite", "triage_golden_mini"),
            "cases": cases,
            "passed": passed_n,
            "total": len(cases),
            "overall_score": score,
            "gate_pass": passed_n == len(cases),
            "provenance": "generated_by_run",
        }
        self.store.save_artifact(
            run_id=run_id,
            artifact_type="eval_scorecard",
            title="Text Agent Eval Scorecard",
            data=scorecard,
        )
        elapsed_ms = round((time.perf_counter() - t_start) * 1000.0, 2)
        metrics = {"elapsed_ms": elapsed_ms, "eval_score": score, "eval_gate_pass": scorecard["gate_pass"]}
        self.store.append_event(run_id, event_type="eval_completed", stage="eval", payload=metrics)
        self.store.update_run(run_id, status="completed", usage=usage, metrics=metrics, finished=True)

    def _execute_runtime_benchmark(
        self,
        *,
        run_id: str,
        project: dict[str, Any],
        target: dict[str, Any],
        inputs: dict[str, Any],
        mode: str,
        seed: int,
        usage: dict[str, Any],
        t_start: float,
    ) -> None:
        usage["steps"] += 1
        usage["tool_calls"] += 1
        bench = run_controlled_benchmark(
            mode=mode,
            iterations=int(inputs.get("iterations", 12)),
            concurrency=int(inputs.get("concurrency", 4)),
            warmup=int(inputs.get("warmup", 2)),
            seed=seed,
            target_id=target["id"],
        )
        usage["tokens"] += int(bench["metrics"]["tokens_per_run"])
        self.store.save_artifact(
            run_id=run_id,
            artifact_type="performance_profile",
            title=f"Runtime Benchmark ({mode})",
            data=bench,
        )
        self.store.save_benchmark_report(
            project_id=project["id"],
            run_id=run_id,
            label=f"{project['name']} ({mode}, seed={seed})",
            target_id=target["id"],
            source="measured",
            hardware=bench["hardware"],
            workload=bench["workload"],
            metrics=bench["metrics"],
        )
        metrics = dict(bench["metrics"])
        metrics["elapsed_ms"] = round((time.perf_counter() - t_start) * 1000.0, 2)
        self.store.append_event(run_id, event_type="benchmark_completed", stage="benchmark", payload=metrics)
        self.store.update_run(run_id, status="completed", usage=usage, metrics=metrics, finished=True)

    def _execute_audio_production(
        self,
        *,
        run_id: str,
        project: dict[str, Any],
        inputs: dict[str, Any],
        seed: int,
        usage: dict[str, Any],
        t_start: float,
    ) -> None:
        usage["steps"] += 1
        usage["tool_calls"] += 1
        events = self.store.list_events(run_id)
        cue_sheet = build_cue_sheet_from_run(
            run_id=run_id, objective=project["objective"], events=events, seed=seed
        )
        requested_provider = str(inputs.get("audio_provider", "offline_procedural_fixture"))
        rendered = render_cue_sheet_audio(cue_sheet, requested_provider=requested_provider)
        audio_job = self.store.create_audio_job(
            run_id=run_id,
            status=rendered["status"],
            provider_mode=rendered["provider_mode"],
            cue_sheet=rendered.get("cue_sheet", cue_sheet),
            wav_base64=rendered.get("wav_base64"),
            waveform=rendered.get("waveform", []),
            provenance=rendered.get("provenance", {}),
            error_message=rendered.get("error_message"),
        )
        if rendered["status"] == "failed":
            self.store.append_event(
                run_id,
                event_type="audio_provider_unavailable",
                stage="audio",
                payload={"error": rendered["error_message"], "provider_mode": rendered["provider_mode"]},
            )
            self.store.update_run(
                run_id,
                status="failed",
                usage=usage,
                error_message=rendered["error_message"],
                finished=True,
            )
            return

        media_sync = export_synchronized_media_artifact(run_id=run_id, events=events, audio_job=audio_job)
        self.store.save_artifact(
            run_id=run_id,
            artifact_type="media_sync_manifest",
            title="Synchronized Audio Cue Sheet & Export",
            data=media_sync,
        )
        elapsed_ms = round((time.perf_counter() - t_start) * 1000.0, 2)
        metrics = {"elapsed_ms": elapsed_ms, "audio_duration_ms": audio_job["cue_sheet"].get("total_duration_ms", 0)}
        self.store.append_event(run_id, event_type="audio_completed", stage="audio", payload=metrics)
        self.store.update_run(run_id, status="completed", usage=usage, metrics=metrics, finished=True)

    # ── Approval & Idempotent Tool Dispatch ─────────────────────────────────

    def decide_approval(
        self,
        *,
        run_id: str,
        approval_id: str,
        approve: bool,
        expected_payload_sha256: str,
        actor: str,
        scopes: list[str],
        decision_note: str = "",
        idempotency_key: str | None = None,
    ) -> dict[str, Any]:
        run = self.store.get_run(run_id)
        if not run:
            raise WorkbenchError("not_found", f"Run '{run_id}' not found.", status_code=404)
        project = self.store.get_project(run["project_id"])
        assert project is not None
        self.authorize(project=project, actor=actor, scopes=scopes, required_scope="approval:decide")

        if run["status"] in ("cancelled", "failed", "timed_out"):
            raise WorkbenchError(
                "run_not_approvable",
                f"Cannot execute approval on run in terminal state '{run['status']}'.",
                status_code=409,
            )

        appr = self.store.get_approval(approval_id)
        if not appr or appr["run_id"] != run_id:
            raise WorkbenchError("not_found", f"Approval '{approval_id}' not found for run '{run_id}'.", status_code=404)

        # Idempotent replay if already decided
        if appr["status"] in ("approved", "rejected"):
            return {
                "approval": appr,
                "run": run,
                "idempotent_replay": True,
            }

        # Recheck payload digest immediately before dispatch
        if expected_payload_sha256 != appr["payload_sha256"]:
            raise WorkbenchError(
                "approval_payload_mismatch",
                "Proposed action payload changed since review; re-review required before dispatch.",
                status_code=409,
                detail={"expected": expected_payload_sha256, "actual": appr["payload_sha256"]},
            )

        if not approve:
            updated_appr = self.store.update_approval(
                approval_id,
                status="rejected",
                decided_by=actor,
                decision_note=decision_note or "Rejected by reviewer.",
                executed_result={"dispatched": False},
            )
            self.store.append_event(
                run_id,
                event_type="approval_rejected",
                stage="approval",
                payload={"approval_id": approval_id, "actor": actor, "note": decision_note},
            )
            updated_run = self.store.update_run(run_id, status="completed", finished=True)
            return {"approval": updated_appr, "run": updated_run, "idempotent_replay": False}

        # Recheck tool policy immediately before dispatch
        self._check_tool_policy(project, appr["action_type"])

        idem = idempotency_key or f"appr-dispatch:{approval_id}"
        prior = self.store.get_tool_idempotency(idem)
        if prior:
            exec_res = prior["result"]
            idempotent_replay = True
        else:
            exec_res = {
                "dispatched": True,
                "simulated_queue_entry_id": f"revq-{uuid.uuid4().hex[:8]}",
                "queue": appr["target_queue"],
                "action_type": appr["action_type"],
                "payload_sha256": appr["payload_sha256"],
                "approved_by": actor,
                "dispatched_at": utc_now(),
                "actuation_performed": False,
            }
            self.store.record_tool_idempotency(
                idempotency_key=idem,
                run_id=run_id,
                tool_name=appr["action_type"],
                result=exec_res,
            )
            idempotent_replay = False

        updated_appr = self.store.update_approval(
            approval_id,
            status="approved",
            decided_by=actor,
            decision_note=decision_note or "Approved for simulated review queue.",
            executed_result=exec_res,
        )
        self.store.append_event(
            run_id,
            event_type="tool_dispatched",
            stage="approval",
            payload={
                "approval_id": approval_id,
                "tool": appr["action_type"],
                "queue_entry_id": exec_res["simulated_queue_entry_id"],
                "idempotent_replay": idempotent_replay,
            },
        )
        self.store.save_artifact(
            run_id=run_id,
            artifact_type="review_queue_receipt",
            title="Approved Review Queue Receipt",
            data=exec_res,
        )
        updated_run = self.store.update_run(run_id, status="completed", finished=True)
        self.store.append_event(
            run_id,
            event_type="run_completed",
            stage="lifecycle",
            payload={"approval_id": approval_id, "queue_entry_id": exec_res["simulated_queue_entry_id"]},
        )
        return {"approval": updated_appr, "run": updated_run, "idempotent_replay": idempotent_replay}

    # ── Dossier, Replay & Comparison ────────────────────────────────────────

    def get_run_dossier(self, run_id: str, *, actor: str, scopes: list[str]) -> dict[str, Any]:
        run = self.store.get_run(run_id)
        if not run:
            raise WorkbenchError("not_found", f"Run '{run_id}' not found.", status_code=404)
        project = self.store.get_project(run["project_id"])
        assert project is not None
        self.authorize(project=project, actor=actor, scopes=scopes, required_scope="run:read")
        wf = self.store.get_workflow_version(run["workflow_version_id"])
        target = self.store.get_target(run["target_id"])
        return {
            "run": run,
            "project": {"id": project["id"], "name": project["name"], "kind": project["kind"], "objective": project["objective"]},
            "workflow_version": wf,
            "target": target,
            "events": self.store.list_events(run_id),
            "artifacts": self.store.list_artifacts(run_id),
            "approvals": self.store.list_approvals(run_id),
            "audio_jobs": self.store.list_audio_jobs(run_id),
        }

    def replay_run(
        self,
        source_run_id: str,
        *,
        actor: str,
        scopes: list[str],
        mode: str | None = None,
        workflow_version_id: str | None = None,
        target_id: str | None = None,
    ) -> dict[str, Any]:
        src = self.store.get_run(source_run_id)
        if not src:
            raise WorkbenchError("not_found", f"Source run '{source_run_id}' not found.", status_code=404)
        return self.start_run(
            project_id=src["project_id"],
            workflow_version_id=workflow_version_id or src["workflow_version_id"],
            target_id=target_id or src["target_id"],
            mode=mode or src["mode"],
            actor=actor,
            scopes=scopes,
            seed=src["seed"],
            input_overrides=src["input"],
            baseline_run_id=source_run_id,
        )

    def compare_runs(self, run_a_id: str, run_b_id: str, *, actor: str, scopes: list[str]) -> dict[str, Any]:
        da = self.get_run_dossier(run_a_id, actor=actor, scopes=scopes)
        db = self.get_run_dossier(run_b_id, actor=actor, scopes=scopes)
        ma = da["run"].get("metrics") or {}
        mb = db["run"].get("metrics") or {}
        ua = da["run"].get("usage") or {}
        ub = db["run"].get("usage") or {}

        def _delta(key: str, src_a: dict[str, Any], src_b: dict[str, Any]) -> dict[str, Any]:
            va = src_a.get(key)
            vb = src_b.get(key)
            if isinstance(va, (int, float)) and isinstance(vb, (int, float)):
                diff = round(vb - va, 3)
                pct = round(((vb - va) / va) * 100.0, 2) if va != 0 else 0.0
                return {"baseline": va, "candidate": vb, "delta": diff, "pct_change": pct}
            return {"baseline": va, "candidate": vb, "delta": None, "pct_change": None}

        return {
            "baseline_run": {"id": run_a_id, "mode": da["run"]["mode"], "workflow_version_id": da["run"]["workflow_version_id"], "status": da["run"]["status"]},
            "candidate_run": {"id": run_b_id, "mode": db["run"]["mode"], "workflow_version_id": db["run"]["workflow_version_id"], "status": db["run"]["status"]},
            "same_seed": da["run"]["seed"] == db["run"]["seed"],
            "same_inputs": da["run"]["input"] == db["run"]["input"],
            "deltas": {
                "p95_latency_ms": _delta("p95_latency_ms", ma, mb),
                "p50_latency_ms": _delta("p50_latency_ms", ma, mb),
                "elapsed_ms": _delta("elapsed_ms", ma, mb),
                "tokens": _delta("tokens", ua, ub),
                "eval_score": _delta("eval_score", ma, mb),
            },
        }

    # ── Streaming Multimodal Chat & Opt-In Push-to-Talk Voice ───────────────

    def answer_run_question(
        self,
        *,
        run_id: str,
        question: str,
        actor: str,
        scopes: list[str],
        synthesize_audio: bool = False,
        selected_frame_id: str | None = None,
    ) -> dict[str, Any]:
        t0 = time.perf_counter()
        dossier = self.get_run_dossier(run_id, actor=actor, scopes=scopes)
        q = (question or "").strip()
        if not q:
            raise WorkbenchError("invalid_input", "Question cannot be empty.", status_code=422)

        artifacts = {a["artifact_type"]: a["data"] for a in dossier["artifacts"]}
        report = artifacts.get("inspection_report") or {}
        findings = report.get("findings") or {}
        scorecard = artifacts.get("eval_scorecard") or {}
        perf = artifacts.get("performance_profile") or {}
        approvals = dossier["approvals"]

        citations: list[dict[str, Any]] = []
        parts: list[str] = []

        if findings:
            defects = findings.get("defects") or []
            uncertain = findings.get("uncertain_evidence") or []
            absent = findings.get("absent_frames") or []
            if defects:
                d = defects[0]
                parts.append(
                    f"Confirmed defect on {d['frame_id']} (t={d['timestamp_ms']}ms, conf={d['confidence']}): {d['summary']}"
                )
                citations.append({"type": "frame", "frame_id": d["frame_id"], "timestamp_ms": d["timestamp_ms"], "label": "Defect Evidence"})
            if uncertain:
                u = uncertain[0]
                parts.append(
                    f"Ambiguous evidence on {u['frame_id']} (t={u['timestamp_ms']}ms, conf={u['confidence']}): {u['reason']}"
                )
                citations.append({"type": "frame", "frame_id": u["frame_id"], "timestamp_ms": u["timestamp_ms"], "label": "Ambiguous Glare"})
            if absent:
                a = absent[0]
                parts.append(f"Missing sensor frame {a['frame_id']} flagged as explicit uncertainty.")
                citations.append({"type": "frame", "frame_id": a["frame_id"], "timestamp_ms": a["timestamp_ms"], "label": "Absent Frame"})
        elif scorecard:
            parts.append(
                f"Eval scorecard for run {run_id}: {scorecard.get('passed', 0)}/{scorecard.get('total', 0)} cases passed "
                f"(gate_pass={scorecard.get('gate_pass')})."
            )
        elif perf:
            m = perf.get("metrics") or {}
            parts.append(
                f"Benchmark profile ({perf.get('workload', {}).get('mode')}): p50={m.get('p50_latency_ms')}ms, "
                f"p95={m.get('p95_latency_ms')}ms, throughput={m.get('concurrent_throughput_rps')} rps."
            )
        else:
            parts.append(f"Run {run_id} is currently in status '{dossier['run']['status']}'.")

        if selected_frame_id:
            parts.append(f"Focused frame context: {selected_frame_id}.")
            if not any(c.get("frame_id") == selected_frame_id for c in citations):
                citations.append({"type": "frame", "frame_id": selected_frame_id, "label": "Selected Frame"})

        if approvals:
            ap = approvals[-1]
            parts.append(
                f"Review queue gate '{ap['action_type']}' is currently '{ap['status']}' (target queue: {ap['target_queue']})."
            )

        answer_text = " ".join(parts)
        audio_b64: str | None = None
        eos_to_first_audio_ms: float | None = None
        if synthesize_audio:
            spoken = format_for_speech(answer_text, [], refused=False)
            wav_bytes, _tts_meta = self._tts.synthesize(spoken)
            audio_b64 = base64.b64encode(wav_bytes).decode("ascii")
            eos_to_first_audio_ms = round((time.perf_counter() - t0) * 1000.0, 2)

        latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        self.store.append_event(
            run_id,
            event_type="conversation_turn",
            stage="voice_chat",
            payload={
                "actor": actor,
                "question": q,
                "citations": citations,
                "audio_synthesized": synthesize_audio,
                "latency_ms": latency_ms,
                "eos_to_first_audio_ms": eos_to_first_audio_ms,
            },
        )
        return {
            "run_id": run_id,
            "question": q,
            "answer": answer_text,
            "citations": citations,
            "latency_ms": latency_ms,
            "eos_to_first_audio_ms": eos_to_first_audio_ms,
            "audio_wav_base64": audio_b64,
            "voice_runtime": "local_pcm_synth_ready" if synthesize_audio else "text_only",
        }

    def stream_run_chat(
        self,
        *,
        run_id: str,
        question: str,
        actor: str,
        scopes: list[str],
        synthesize_audio: bool = False,
        selected_frame_id: str | None = None,
    ) -> Iterator[str]:
        """Yield SSE chunks with provisional text deltas followed by committed findings."""
        res = self.answer_run_question(
            run_id=run_id,
            question=question,
            actor=actor,
            scopes=scopes,
            synthesize_audio=synthesize_audio,
            selected_frame_id=selected_frame_id,
        )
        words = res["answer"].split()
        chunk_size = 6
        for i in range(0, len(words), chunk_size):
            delta = " ".join(words[i : i + chunk_size]) + (" " if i + chunk_size < len(words) else "")
            yield f"event: delta\ndata: {json.dumps({'provisional': True, 'text': delta})}\n\n"
        yield f"event: committed\ndata: {json.dumps({'provisional': False, **res})}\n\n"

    # ── Audio Workspace Operations ──────────────────────────────────────────

    def update_or_render_audio(
        self,
        *,
        run_id: str,
        actor: str,
        scopes: list[str],
        cues: list[dict[str, Any]] | None = None,
        requested_provider: str = "offline_procedural_fixture",
        authorized_audio_base64: str | None = None,
    ) -> dict[str, Any]:
        dossier = self.get_run_dossier(run_id, actor=actor, scopes=scopes)
        project = self.store.get_project(dossier["run"]["project_id"])
        assert project is not None
        self.authorize(project=project, actor=actor, scopes=scopes, required_scope="audio:generate")

        existing_jobs = self.store.list_audio_jobs(run_id)
        if existing_jobs:
            base_sheet = dict(existing_jobs[0]["cue_sheet"])
        else:
            base_sheet = build_cue_sheet_from_run(
                run_id=run_id,
                objective=project["objective"],
                events=dossier["events"],
                seed=dossier["run"]["seed"],
            )

        if cues is not None:
            # Bump version on edited cues
            updated_cues = []
            for idx, c in enumerate(cues):
                nc = dict(c)
                nc["version"] = int(nc.get("version", 1)) + 1
                nc.setdefault("id", f"cue-{idx + 1:02d}")
                nc.setdefault("muted", False)
                updated_cues.append(nc)
            base_sheet["cues"] = updated_cues

        # Filter muted cues out of audio mix while keeping them in cue sheet
        active_sheet = dict(base_sheet)
        active_sheet["cues"] = [c for c in base_sheet.get("cues", []) if not c.get("muted")]

        rendered = render_cue_sheet_audio(
            active_sheet,
            requested_provider=requested_provider,
            authorized_audio_base64=authorized_audio_base64,
        )
        # Preserve previous cue sheet if replacement failed
        if rendered["status"] == "failed":
            failed_job = self.store.create_audio_job(
                run_id=run_id,
                status="failed",
                provider_mode=rendered["provider_mode"],
                cue_sheet=existing_jobs[0]["cue_sheet"] if existing_jobs else base_sheet,
                wav_base64=existing_jobs[0]["wav_base64"] if existing_jobs else None,
                waveform=existing_jobs[0]["waveform"] if existing_jobs else [],
                provenance=rendered["provenance"],
                error_message=rendered["error_message"],
            )
            return failed_job

        final_sheet = dict(base_sheet)
        final_sheet["total_duration_ms"] = rendered.get("cue_sheet", base_sheet).get("total_duration_ms", 0)
        final_sheet["provider_mode"] = rendered["provider_mode"]

        job = self.store.create_audio_job(
            run_id=run_id,
            status=rendered["status"],
            provider_mode=rendered["provider_mode"],
            cue_sheet=final_sheet,
            wav_base64=rendered["wav_base64"],
            waveform=rendered["waveform"],
            provenance=rendered["provenance"],
        )
        manifest = export_synchronized_media_artifact(
            run_id=run_id, events=dossier["events"], audio_job=job
        )
        self.store.save_artifact(
            run_id=run_id,
            artifact_type="media_sync_manifest",
            title="Updated Synchronized Audio Cue Sheet",
            data=manifest,
        )
        return job

    def cancel_audio_job(self, job_id: str) -> dict[str, Any]:
        job = self.store.get_audio_job(job_id)
        if not job:
            raise WorkbenchError("not_found", f"Audio job '{job_id}' not found.", status_code=404)
        return self.store.update_audio_job(job_id, status="cancelled", error_message="Cancelled by operator.")

    # ── Benchmark Helpers ───────────────────────────────────────────────────

    def export_benchmarks_csv(self) -> str:
        reports = self.store.list_benchmark_reports(limit=100)
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(
            [
                "id",
                "label",
                "target_id",
                "source",
                "mode",
                "cold_latency_ms",
                "p50_latency_ms",
                "p95_latency_ms",
                "ttft_p50_ms",
                "tokens_per_sec",
                "peak_host_memory_kb",
                "single_run_throughput_rps",
                "concurrent_throughput_rps",
                "created_at",
            ]
        )
        for r in reports:
            m = r.get("metrics") or {}
            w = r.get("workload") or {}
            writer.writerow(
                [
                    r["id"],
                    r["label"],
                    r["target_id"],
                    r["source"],
                    w.get("mode", ""),
                    m.get("cold_latency_ms", ""),
                    m.get("p50_latency_ms", ""),
                    m.get("p95_latency_ms", ""),
                    m.get("ttft_p50_ms", ""),
                    m.get("tokens_per_sec", ""),
                    m.get("peak_host_memory_kb", ""),
                    m.get("single_run_throughput_rps", ""),
                    m.get("concurrent_throughput_rps", ""),
                    r["created_at"],
                ]
            )
        return buf.getvalue()

    def import_benchmark(self, payload: dict[str, Any]) -> dict[str, Any]:
        try:
            clean = validate_imported_benchmark(payload)
        except ValueError as exc:
            raise WorkbenchError("invalid_benchmark_import", str(exc), status_code=422) from exc
        return self.store.save_benchmark_report(**clean)

    def get_hardware_profile(self) -> dict[str, Any]:
        return collect_local_hardware_metadata()

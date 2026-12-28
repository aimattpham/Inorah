"""FastAPI router for the Inorah AI Engineering Workbench (/api/workbench/*)."""

from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import PlainTextResponse, StreamingResponse
from pydantic import BaseModel, Field

from app.workbench.engine import DEFAULT_SCOPES, WorkbenchEngine, WorkbenchError
from app.workbench.profiler import run_controlled_benchmark


class CreateProjectRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    kind: str = Field(default="visual_inspection")
    objective: str = Field(..., min_length=1, max_length=1000)
    description: str = ""
    default_target_id: str = "target-offline-fixture"
    prompt_template: str | None = None
    system_instructions: str = ""
    fixture_config: dict[str, Any] | None = None
    created_by: str = "operator"


class CreateWorkflowVersionRequest(BaseModel):
    label: str = Field(..., min_length=1, max_length=120)
    prompt_template: str = Field(..., min_length=1)
    system_instructions: str = ""
    fixture_config: dict[str, Any] | None = None
    tool_policy: dict[str, Any] | None = None
    budgets: dict[str, Any] | None = None
    created_by: str = "operator"
    activate: bool = True


class StartRunRequest(BaseModel):
    project_id: str
    workflow_version_id: str | None = None
    target_id: str | None = None
    mode: str = "optimized"
    actor: str = "operator"
    scopes: list[str] | None = None
    seed: int = 42
    idempotency_key: str | None = None
    input_overrides: dict[str, Any] | None = None
    baseline_run_id: str | None = None
    simulate_timeout: bool = False
    simulate_cancel_after_step: int | None = None
    attempted_blocked_tool: str | None = None
    allow_fallback_to_fixture: bool = False


class CancelRunRequest(BaseModel):
    actor: str = "operator"
    scopes: list[str] | None = None


class ApprovalDecisionRequest(BaseModel):
    approve: bool
    expected_payload_sha256: str
    actor: str = "reviewer"
    scopes: list[str] | None = None
    decision_note: str = ""
    idempotency_key: str | None = None


class ReplayRunRequest(BaseModel):
    actor: str = "operator"
    scopes: list[str] | None = None
    mode: str | None = None
    workflow_version_id: str | None = None
    target_id: str | None = None


class RunChatRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=2000)
    actor: str = "operator"
    scopes: list[str] | None = None
    synthesize_audio: bool = False
    selected_frame_id: str | None = None


class AudioUpdateRequest(BaseModel):
    actor: str = "operator"
    scopes: list[str] | None = None
    cues: list[dict[str, Any]] | None = None
    requested_provider: str = "offline_procedural_fixture"
    authorized_audio_base64: str | None = None


class BenchmarkRunRequest(BaseModel):
    label: str = "Controlled Local Benchmark"
    target_id: str = "target-offline-fixture"
    mode: str = "optimized"
    iterations: int = 16
    concurrency: int = 4
    warmup: int = 2
    seed: int = 42
    project_id: str | None = None


class TargetUpsertRequest(BaseModel):
    id: str | None = None
    name: str
    kind: str
    endpoint: str = ""
    model_id: str = ""
    capabilities: dict[str, bool] = Field(default_factory=dict)
    status: str = "configured"
    metadata: dict[str, Any] = Field(default_factory=dict)


def _handle_err(exc: WorkbenchError) -> HTTPException:
    return HTTPException(
        status_code=exc.status_code,
        detail={"code": exc.code, "message": exc.message, **exc.detail},
    )


def create_workbench_router(engine: WorkbenchEngine) -> APIRouter:
    router = APIRouter(prefix="/api/workbench", tags=["workbench"])

    # ── Projects & Workflows ────────────────────────────────────────────────

    @router.get("/projects")
    def list_projects() -> dict[str, Any]:
        return {
            "projects": engine.store.list_projects(),
            "targets": engine.store.list_targets(),
            "hardware": engine.get_hardware_profile(),
            "schema_version": engine.store.schema_version(),
        }

    @router.post("/projects")
    def create_project(req: CreateProjectRequest) -> dict[str, Any]:
        proj = engine.store.create_project(
            name=req.name,
            kind=req.kind,
            objective=req.objective,
            description=req.description,
            default_target_id=req.default_target_id,
            prompt_template=req.prompt_template,
            system_instructions=req.system_instructions,
            fixture_config=req.fixture_config,
            created_by=req.created_by,
        )
        return {"project": proj}

    @router.get("/projects/{project_id}")
    def get_project(project_id: str) -> dict[str, Any]:
        proj = engine.store.get_project(project_id)
        if not proj:
            raise HTTPException(status_code=404, detail={"code": "not_found", "message": "Project not found."})
        return {
            "project": proj,
            "runs": engine.store.list_runs(project_id=project_id, limit=30),
        }

    @router.post("/projects/{project_id}/workflows")
    def create_workflow_version(project_id: str, req: CreateWorkflowVersionRequest) -> dict[str, Any]:
        if not engine.store.get_project(project_id):
            raise HTTPException(status_code=404, detail={"code": "not_found", "message": "Project not found."})
        wf = engine.store.create_workflow_version(
            project_id=project_id,
            label=req.label,
            prompt_template=req.prompt_template,
            system_instructions=req.system_instructions,
            fixture_config=req.fixture_config,
            tool_policy=req.tool_policy,
            budgets=req.budgets,
            created_by=req.created_by,
            activate=req.activate,
        )
        return {"workflow_version": wf}

    @router.get("/workflows/diff")
    def diff_workflows(from_id: str = Query(...), to_id: str = Query(...)) -> dict[str, Any]:
        try:
            return engine.diff_workflow_versions(from_id, to_id)
        except WorkbenchError as exc:
            raise _handle_err(exc) from exc

    # ── Execution Targets & Hardware ────────────────────────────────────────

    @router.get("/targets")
    def list_targets() -> dict[str, Any]:
        return {
            "targets": engine.store.list_targets(),
            "hardware": engine.get_hardware_profile(),
        }

    @router.post("/targets")
    def upsert_target(req: TargetUpsertRequest) -> dict[str, Any]:
        target = engine.store.upsert_target(req.model_dump())
        return {"target": target}

    # ── Runs, Events, Approvals, Replay & Comparison ────────────────────────

    @router.get("/runs")
    def list_runs(project_id: str | None = None, limit: int = 40) -> dict[str, Any]:
        return {"runs": engine.store.list_runs(project_id=project_id, limit=limit)}

    @router.post("/runs")
    def start_run(req: StartRunRequest) -> dict[str, Any]:
        try:
            return engine.start_run(
                project_id=req.project_id,
                workflow_version_id=req.workflow_version_id,
                target_id=req.target_id,
                mode=req.mode,
                actor=req.actor,
                scopes=req.scopes,
                seed=req.seed,
                idempotency_key=req.idempotency_key,
                input_overrides=req.input_overrides,
                baseline_run_id=req.baseline_run_id,
                simulate_timeout=req.simulate_timeout,
                simulate_cancel_after_step=req.simulate_cancel_after_step,
                attempted_blocked_tool=req.attempted_blocked_tool,
                allow_fallback_to_fixture=req.allow_fallback_to_fixture,
            )
        except WorkbenchError as exc:
            raise _handle_err(exc) from exc

    @router.get("/runs/{run_id}")
    def get_run(
        run_id: str,
        actor: str = Query(default="operator"),
        scopes: str | None = Query(default=None),
    ) -> dict[str, Any]:
        eff_scopes = scopes.split(",") if scopes else list(DEFAULT_SCOPES)
        try:
            return engine.get_run_dossier(run_id, actor=actor, scopes=eff_scopes)
        except WorkbenchError as exc:
            raise _handle_err(exc) from exc

    @router.get("/runs/{run_id}/events")
    def list_run_events(run_id: str, after_seq: int = Query(default=0, ge=0)) -> dict[str, Any]:
        if not engine.store.get_run(run_id):
            raise HTTPException(status_code=404, detail={"code": "not_found", "message": "Run not found."})
        return {"run_id": run_id, "events": engine.store.list_events(run_id, after_seq=after_seq)}

    @router.get("/runs/{run_id}/events/stream")
    def stream_run_events(run_id: str, after_seq: int = Query(default=0, ge=0)) -> StreamingResponse:
        if not engine.store.get_run(run_id):
            raise HTTPException(status_code=404, detail={"code": "not_found", "message": "Run not found."})

        def _gen():
            for ev in engine.store.list_events(run_id, after_seq=after_seq):
                yield f"id: {ev['seq']}\nevent: {ev['event_type']}\ndata: {json.dumps(ev)}\n\n"

        return StreamingResponse(_gen(), media_type="text/event-stream")

    @router.post("/runs/{run_id}/cancel")
    def cancel_run(run_id: str, req: CancelRunRequest) -> dict[str, Any]:
        try:
            run = engine.cancel_run(
                run_id,
                actor=req.actor,
                scopes=req.scopes if req.scopes is not None else list(DEFAULT_SCOPES),
            )
            return {"run": run}
        except WorkbenchError as exc:
            raise _handle_err(exc) from exc

    @router.post("/runs/{run_id}/approvals/{approval_id}")
    def decide_approval(run_id: str, approval_id: str, req: ApprovalDecisionRequest) -> dict[str, Any]:
        try:
            return engine.decide_approval(
                run_id=run_id,
                approval_id=approval_id,
                approve=req.approve,
                expected_payload_sha256=req.expected_payload_sha256,
                actor=req.actor,
                scopes=req.scopes if req.scopes is not None else list(DEFAULT_SCOPES),
                decision_note=req.decision_note,
                idempotency_key=req.idempotency_key,
            )
        except WorkbenchError as exc:
            raise _handle_err(exc) from exc

    @router.post("/runs/{run_id}/replay")
    def replay_run(run_id: str, req: ReplayRunRequest) -> dict[str, Any]:
        try:
            return engine.replay_run(
                run_id,
                actor=req.actor,
                scopes=req.scopes if req.scopes is not None else list(DEFAULT_SCOPES),
                mode=req.mode,
                workflow_version_id=req.workflow_version_id,
                target_id=req.target_id,
            )
        except WorkbenchError as exc:
            raise _handle_err(exc) from exc

    @router.get("/runs/compare/{baseline_run_id}/{candidate_run_id}")
    def compare_runs(
        baseline_run_id: str,
        candidate_run_id: str,
        actor: str = Query(default="operator"),
    ) -> dict[str, Any]:
        try:
            return engine.compare_runs(baseline_run_id, candidate_run_id, actor=actor, scopes=list(DEFAULT_SCOPES))
        except WorkbenchError as exc:
            raise _handle_err(exc) from exc

    # ── Streaming Chat & Voice ──────────────────────────────────────────────

    @router.post("/runs/{run_id}/chat")
    def run_chat(run_id: str, req: RunChatRequest) -> dict[str, Any]:
        try:
            return engine.answer_run_question(
                run_id=run_id,
                question=req.question,
                actor=req.actor,
                scopes=req.scopes if req.scopes is not None else list(DEFAULT_SCOPES),
                synthesize_audio=req.synthesize_audio,
                selected_frame_id=req.selected_frame_id,
            )
        except WorkbenchError as exc:
            raise _handle_err(exc) from exc

    @router.post("/runs/{run_id}/chat/stream")
    def run_chat_stream(run_id: str, req: RunChatRequest) -> StreamingResponse:
        try:
            gen = engine.stream_run_chat(
                run_id=run_id,
                question=req.question,
                actor=req.actor,
                scopes=req.scopes if req.scopes is not None else list(DEFAULT_SCOPES),
                synthesize_audio=req.synthesize_audio,
                selected_frame_id=req.selected_frame_id,
            )
            return StreamingResponse(gen, media_type="text/event-stream")
        except WorkbenchError as exc:
            raise _handle_err(exc) from exc

    # ── Audio Workspace ─────────────────────────────────────────────────────

    @router.post("/runs/{run_id}/audio")
    def update_or_render_audio(run_id: str, req: AudioUpdateRequest) -> dict[str, Any]:
        try:
            job = engine.update_or_render_audio(
                run_id=run_id,
                actor=req.actor,
                scopes=req.scopes if req.scopes is not None else list(DEFAULT_SCOPES),
                cues=req.cues,
                requested_provider=req.requested_provider,
                authorized_audio_base64=req.authorized_audio_base64,
            )
            return {"audio_job": job}
        except WorkbenchError as exc:
            raise _handle_err(exc) from exc
        except ValueError as exc:
            raise HTTPException(status_code=422, detail={"code": "invalid_audio", "message": str(exc)}) from exc

    @router.post("/audio/{job_id}/cancel")
    def cancel_audio_job(job_id: str) -> dict[str, Any]:
        try:
            return {"audio_job": engine.cancel_audio_job(job_id)}
        except WorkbenchError as exc:
            raise _handle_err(exc) from exc

    # ── Benchmarks & Portable Import/Export ─────────────────────────────────

    @router.get("/benchmarks")
    def list_benchmarks() -> dict[str, Any]:
        return {
            "hardware": engine.get_hardware_profile(),
            "targets": engine.store.list_targets(),
            "reports": engine.store.list_benchmark_reports(limit=50),
        }

    @router.post("/benchmarks/run")
    def execute_benchmark(req: BenchmarkRunRequest) -> dict[str, Any]:
        try:
            res = run_controlled_benchmark(
                mode=req.mode,
                iterations=req.iterations,
                concurrency=req.concurrency,
                warmup=req.warmup,
                seed=req.seed,
                target_id=req.target_id,
            )
        except ValueError as exc:
            raise HTTPException(status_code=422, detail={"code": "invalid_input", "message": str(exc)}) from exc
        saved = engine.store.save_benchmark_report(
            project_id=req.project_id,
            label=req.label,
            target_id=req.target_id,
            source="measured",
            hardware=res["hardware"],
            workload=res["workload"],
            metrics=res["metrics"],
            notes=f"Controlled local measurement ({req.mode}, seed={req.seed}).",
        )
        return {"report": saved}

    @router.post("/benchmarks/import")
    async def import_benchmark(request: Request) -> dict[str, Any]:
        try:
            payload = await request.json()
            saved = engine.import_benchmark(payload)
            return {"report": saved}
        except WorkbenchError as exc:
            raise _handle_err(exc) from exc
        except Exception as exc:
            raise HTTPException(status_code=422, detail={"code": "invalid_json", "message": str(exc)}) from exc

    @router.get("/benchmarks/export.csv")
    def export_benchmarks_csv() -> PlainTextResponse:
        return PlainTextResponse(
            content=engine.export_benchmarks_csv(),
            media_type="text/csv",
            headers={"Content-Disposition": 'attachment; filename="inorah_benchmarks.csv"'},
        )

    @router.get("/benchmarks/export.json")
    def export_benchmarks_json() -> dict[str, Any]:
        return {
            "schema_version": "inorah.benchmark.export.v1",
            "hardware": engine.get_hardware_profile(),
            "reports": engine.store.list_benchmark_reports(limit=100),
        }

    return router

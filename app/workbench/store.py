"""Durable SQLite/Postgres-compatible persistence for the Inorah Workbench.

Uses SQLite by default (local-first, zero external daemon required for
Inorah.app) with additive schema versioning and WAL mode. All tables are
independent of legacy RAG chunk tables so existing user data is preserved.
"""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import threading
import time
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

SCHEMA_VERSION = 2

WORKBENCH_DDL = """
CREATE TABLE IF NOT EXISTS workbench_schema_meta (
    version INTEGER PRIMARY KEY,
    applied_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS wb_projects (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    kind TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    objective TEXT NOT NULL DEFAULT '',
    active_workflow_version_id TEXT,
    default_target_id TEXT NOT NULL DEFAULT 'target-offline-fixture',
    permissions_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS wb_workflow_versions (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    version_num INTEGER NOT NULL,
    label TEXT NOT NULL DEFAULT '',
    prompt_template TEXT NOT NULL,
    system_instructions TEXT NOT NULL DEFAULT '',
    fixture_config_json TEXT NOT NULL DEFAULT '{}',
    tool_policy_json TEXT NOT NULL DEFAULT '{}',
    budgets_json TEXT NOT NULL DEFAULT '{}',
    created_by TEXT NOT NULL DEFAULT 'system',
    created_at TEXT NOT NULL,
    FOREIGN KEY (project_id) REFERENCES wb_projects(id)
);

CREATE TABLE IF NOT EXISTS wb_execution_targets (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    kind TEXT NOT NULL,
    endpoint TEXT NOT NULL DEFAULT '',
    model_id TEXT NOT NULL DEFAULT '',
    capabilities_json TEXT NOT NULL DEFAULT '{}',
    status TEXT NOT NULL DEFAULT 'ready',
    metadata_json TEXT NOT NULL DEFAULT '{}',
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS wb_runs (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    workflow_version_id TEXT NOT NULL,
    target_id TEXT NOT NULL,
    mode TEXT NOT NULL DEFAULT 'optimized',
    status TEXT NOT NULL,
    actor TEXT NOT NULL,
    scopes_json TEXT NOT NULL DEFAULT '[]',
    seed INTEGER NOT NULL DEFAULT 42,
    idempotency_key TEXT,
    budgets_json TEXT NOT NULL DEFAULT '{}',
    usage_json TEXT NOT NULL DEFAULT '{}',
    metrics_json TEXT NOT NULL DEFAULT '{}',
    input_json TEXT NOT NULL DEFAULT '{}',
    baseline_run_id TEXT,
    error_message TEXT,
    started_at TEXT,
    finished_at TEXT,
    created_at TEXT NOT NULL,
    FOREIGN KEY (project_id) REFERENCES wb_projects(id),
    FOREIGN KEY (workflow_version_id) REFERENCES wb_workflow_versions(id)
);

CREATE INDEX IF NOT EXISTS idx_wb_runs_project ON wb_runs(project_id, created_at DESC);
CREATE UNIQUE INDEX IF NOT EXISTS idx_wb_runs_idem ON wb_runs(project_id, idempotency_key)
    WHERE idempotency_key IS NOT NULL;

CREATE TABLE IF NOT EXISTS wb_run_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT NOT NULL,
    seq INTEGER NOT NULL,
    event_type TEXT NOT NULL,
    stage TEXT NOT NULL DEFAULT 'core',
    payload_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    FOREIGN KEY (run_id) REFERENCES wb_runs(id)
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_wb_run_events_seq ON wb_run_events(run_id, seq);

CREATE TABLE IF NOT EXISTS wb_run_artifacts (
    id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL,
    artifact_type TEXT NOT NULL,
    title TEXT NOT NULL,
    content_type TEXT NOT NULL DEFAULT 'application/json',
    data_json TEXT NOT NULL DEFAULT '{}',
    sha256 TEXT NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY (run_id) REFERENCES wb_runs(id)
);

CREATE INDEX IF NOT EXISTS idx_wb_artifacts_run ON wb_run_artifacts(run_id, artifact_type);

CREATE TABLE IF NOT EXISTS wb_approvals (
    id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL,
    action_type TEXT NOT NULL,
    target_queue TEXT NOT NULL DEFAULT 'visual-inspection-review',
    proposed_payload_json TEXT NOT NULL DEFAULT '{}',
    payload_sha256 TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending',
    required_scope TEXT NOT NULL DEFAULT 'approval:decide',
    decided_by TEXT,
    decision_note TEXT,
    executed_result_json TEXT,
    created_at TEXT NOT NULL,
    decided_at TEXT,
    FOREIGN KEY (run_id) REFERENCES wb_runs(id)
);

CREATE INDEX IF NOT EXISTS idx_wb_approvals_run ON wb_approvals(run_id, created_at DESC);

CREATE TABLE IF NOT EXISTS wb_tool_idempotency (
    idempotency_key TEXT PRIMARY KEY,
    run_id TEXT NOT NULL,
    tool_name TEXT NOT NULL,
    result_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS wb_audio_jobs (
    id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL,
    status TEXT NOT NULL,
    provider_mode TEXT NOT NULL,
    cue_sheet_json TEXT NOT NULL DEFAULT '{}',
    wav_base64 TEXT,
    waveform_json TEXT NOT NULL DEFAULT '[]',
    provenance_json TEXT NOT NULL DEFAULT '{}',
    error_message TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (run_id) REFERENCES wb_runs(id)
);

CREATE INDEX IF NOT EXISTS idx_wb_audio_run ON wb_audio_jobs(run_id, created_at DESC);

CREATE TABLE IF NOT EXISTS wb_benchmark_reports (
    id TEXT PRIMARY KEY,
    project_id TEXT,
    run_id TEXT,
    label TEXT NOT NULL,
    target_id TEXT NOT NULL,
    source TEXT NOT NULL DEFAULT 'measured',
    hardware_json TEXT NOT NULL DEFAULT '{}',
    workload_json TEXT NOT NULL DEFAULT '{}',
    metrics_json TEXT NOT NULL DEFAULT '{}',
    notes TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_wb_bench_created ON wb_benchmark_reports(created_at DESC);
"""


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def stable_sha256(payload: Any) -> str:
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _loads(raw: str | None, default: Any) -> Any:
    if not raw:
        return default
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return default


class WorkbenchStore:
    """Thread-safe SQLite store for all workbench entities."""

    def __init__(self, db_path: str | Path | None = None) -> None:
        if db_path is None:
            env_path = os.environ.get("INORAH_WORKBENCH_DB")
            if env_path:
                db_path = Path(env_path)
            else:
                db_path = Path("data/inorah_workbench.db")
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._init_schema()
        self._seed_defaults()

    @contextmanager
    def _conn(self) -> Iterator[sqlite3.Connection]:
        with self._lock:
            conn = sqlite3.connect(str(self.db_path), timeout=30.0, check_same_thread=False)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA journal_mode=WAL;")
            conn.execute("PRAGMA foreign_keys=ON;")
            try:
                yield conn
                conn.commit()
            except Exception:
                conn.rollback()
                raise
            finally:
                conn.close()

    def _init_schema(self) -> None:
        with self._conn() as conn:
            conn.executescript(WORKBENCH_DDL)
            row = conn.execute(
                "SELECT MAX(version) AS v FROM workbench_schema_meta"
            ).fetchone()
            current = int(row["v"]) if row and row["v"] is not None else 0
            if current < SCHEMA_VERSION:
                conn.execute(
                    "INSERT OR REPLACE INTO workbench_schema_meta(version, applied_at) VALUES (?, ?)",
                    (SCHEMA_VERSION, utc_now()),
                )

    def schema_version(self) -> int:
        with self._conn() as conn:
            row = conn.execute("SELECT MAX(version) AS v FROM workbench_schema_meta").fetchone()
            return int(row["v"]) if row and row["v"] is not None else 0

    def _seed_defaults(self) -> None:
        now = utc_now()
        default_targets = [
            {
                "id": "target-offline-fixture",
                "name": "Deterministic Offline Fixture",
                "kind": "offline_fixture",
                "endpoint": "local://fixture",
                "model_id": "inorah-deterministic-v1",
                "capabilities": {
                    "text": True,
                    "image": True,
                    "speech": True,
                    "audio": True,
                    "live_sound_gen": False,
                },
                "status": "ready",
                "metadata": {
                    "provider": "fake",
                    "deterministic": True,
                    "notes": "Zero-network reproducible fixture for CI, evals, and offline demos.",
                },
            },
            {
                "id": "target-local-ollama",
                "name": "Local Ollama Runtime (Apple Silicon)",
                "kind": "ollama",
                "endpoint": os.environ.get("OLLAMA_HOST", "http://127.0.0.1:11434"),
                "model_id": os.environ.get("OLLAMA_MODEL", "llama3.2:latest"),
                "capabilities": {
                    "text": True,
                    "image": False,
                    "speech": False,
                    "audio": False,
                    "live_sound_gen": False,
                },
                "status": "configured",
                "metadata": {
                    "provider": "ollama",
                    "deterministic": False,
                    "notes": "Local Metal-accelerated Ollama endpoint when daemon is running.",
                },
            },
            {
                "id": "target-vllm-remote",
                "name": "vLLM Serving Target (CUDA / Remote)",
                "kind": "vllm_remote",
                "endpoint": os.environ.get("VLLM_BASE_URL", ""),
                "model_id": os.environ.get("VLLM_MODEL", "meta-llama/Llama-3.1-8B-Instruct"),
                "capabilities": {
                    "text": True,
                    "image": False,
                    "speech": False,
                    "audio": False,
                    "live_sound_gen": False,
                },
                "status": "unconfigured" if not os.environ.get("VLLM_BASE_URL") else "configured",
                "metadata": {
                    "provider": "vllm",
                    "notes": "Requires remote NVIDIA CUDA vLLM server (infra/vllm); Apple Silicon lacks CUDA.",
                },
            },
            {
                "id": "target-live-sound",
                "name": "Live Generative Audio Provider",
                "kind": "live_audio",
                "endpoint": os.environ.get("INORAH_AUDIO_API_URL", ""),
                "model_id": os.environ.get("INORAH_AUDIO_MODEL", "unconfigured"),
                "capabilities": {
                    "text": False,
                    "image": False,
                    "speech": False,
                    "audio": bool(os.environ.get("INORAH_AUDIO_API_URL")),
                    "live_sound_gen": bool(os.environ.get("INORAH_AUDIO_API_URL")),
                },
                "status": "configured" if os.environ.get("INORAH_AUDIO_API_URL") else "unconfigured",
                "metadata": {
                    "provider": "external_audio",
                    "notes": "Explicitly reports unavailable when no authorized live audio endpoint is configured.",
                },
            },
        ]

        with self._conn() as conn:
            for t in default_targets:
                conn.execute(
                    """
                    INSERT OR IGNORE INTO wb_execution_targets
                    (id, name, kind, endpoint, model_id, capabilities_json, status, metadata_json, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        t["id"],
                        t["name"],
                        t["kind"],
                        t["endpoint"],
                        t["model_id"],
                        json.dumps(t["capabilities"]),
                        t["status"],
                        json.dumps(t["metadata"]),
                        now,
                    ),
                )

            existing = conn.execute("SELECT COUNT(*) AS c FROM wb_projects").fetchone()["c"]
            if existing > 0:
                return

            starter_projects = [
                {
                    "id": "proj-visual-inspection",
                    "name": "Visual Inspection Run",
                    "kind": "visual_inspection",
                    "description": (
                        "Flagship physical-AI inspection workbench: synthetic camera frames, "
                        "defect & ambiguity detection, human-approved review queue, streaming "
                        "voice/chat Q&A, eval scorecard, hardware profile, and synchronized audio cue sheet."
                    ),
                    "objective": (
                        "Inspect PCB conveyor camera sequence for solder defects, flag ambiguous "
                        "glare frames with exact frame_id references, and propose a bounded review queue entry."
                    ),
                    "default_target_id": "target-offline-fixture",
                    "permissions": {
                        "allowed_actors": ["operator", "reviewer", "ci-runner", "command-center"],
                        "allowed_tools": [
                            "read_sensor_sequence",
                            "classify_frame_evidence",
                            "queue_visual_review",
                            "generate_cue_sheet",
                        ],
                        "blocked_tools": ["actuate_conveyor_stop", "move_robot_arm"],
                        "actuation_allowed": False,
                        "require_approval_for": ["queue_visual_review"],
                    },
                    "workflow": {
                        "id": "wf-visual-inspection-v1",
                        "label": "v1 — PCB Conveyor Inspection + Review Gate",
                        "prompt_template": (
                            "Inspect synthetic camera sequence for objective: {objective}. "
                            "Cite exact frame_id for every defect or ambiguity. Never actuate physical hardware."
                        ),
                        "system_instructions": (
                            "You are a non-actuating visual inspection agent. Record explicit frame_id "
                            "references, mark low-confidence glare frames as uncertain, and propose a "
                            "human-approved review queue entry before any queue write."
                        ),
                        "fixture_config": {
                            "scenario": "pcb_conveyor_standard",
                            "include_ambiguous_glare": True,
                            "drop_frame_id": None,
                        },
                        "tool_policy": {
                            "actuation_allowed": False,
                            "approval_required": ["queue_visual_review"],
                        },
                        "budgets": {
                            "max_steps": 8,
                            "max_tool_calls": 6,
                            "max_tokens": 2400,
                            "deadline_ms": 15000,
                            "max_retries": 2,
                        },
                    },
                },
                {
                    "id": "proj-agent-eval",
                    "name": "Text Agent Evaluation Suite",
                    "kind": "agent_eval",
                    "description": (
                        "Reusable text-only autonomous agent workflow with versioned prompt, "
                        "structured eval scorecard, trace inspection, and baseline replay comparison."
                    ),
                    "objective": (
                        "Evaluate policy-grounded incident triage responses for citation faithfulness, "
                        "refusal accuracy, and bounded tool-call budgets."
                    ),
                    "default_target_id": "target-offline-fixture",
                    "permissions": {
                        "allowed_actors": ["operator", "reviewer", "ci-runner", "command-center"],
                        "allowed_tools": ["evaluate_fixture_cases", "queue_eval_regression"],
                        "blocked_tools": ["deploy_production_model"],
                        "actuation_allowed": False,
                        "require_approval_for": ["queue_eval_regression"],
                    },
                    "workflow": {
                        "id": "wf-agent-eval-v1",
                        "label": "v1 — Grounded Triage Eval Gate",
                        "prompt_template": (
                            "Evaluate text agent prompt against fixture cases for: {objective}. "
                            "Report faithfulness, refusal precision, and latency."
                        ),
                        "system_instructions": "Run deterministic evaluation cases and score against gate thresholds.",
                        "fixture_config": {"suite": "triage_golden_mini", "case_count": 4},
                        "tool_policy": {"approval_required": ["queue_eval_regression"]},
                        "budgets": {
                            "max_steps": 6,
                            "max_tool_calls": 4,
                            "max_tokens": 1800,
                            "deadline_ms": 10000,
                            "max_retries": 1,
                        },
                    },
                },
                {
                    "id": "proj-runtime-bench",
                    "name": "Model & Runtime Comparison",
                    "kind": "runtime_benchmark",
                    "description": (
                        "Profile baseline vs. optimized inference workloads on local Apple Silicon "
                        "and compare against imported external accelerator reports."
                    ),
                    "objective": (
                        "Measure p50/p95 latency, TTFT, tokens/sec, memory, and 1-vs-concurrent "
                        "throughput across runtime configurations."
                    ),
                    "default_target_id": "target-offline-fixture",
                    "permissions": {
                        "allowed_actors": ["operator", "reviewer", "ci-runner", "command-center"],
                        "allowed_tools": ["profile_runtime_workload"],
                        "blocked_tools": [],
                        "actuation_allowed": False,
                        "require_approval_for": [],
                    },
                    "workflow": {
                        "id": "wf-runtime-bench-v1",
                        "label": "v1 — Local M-Series vs Imported Accelerator Matrix",
                        "prompt_template": "Profile workload for {objective} under controlled seed and concurrency.",
                        "system_instructions": "Capture measured host telemetry and label missing hardware counters.",
                        "fixture_config": {"iterations": 12, "concurrency": 4, "warmup": 2},
                        "tool_policy": {"approval_required": []},
                        "budgets": {
                            "max_steps": 6,
                            "max_tool_calls": 4,
                            "max_tokens": 2000,
                            "deadline_ms": 20000,
                            "max_retries": 1,
                        },
                    },
                },
                {
                    "id": "proj-audio-brief",
                    "name": "Audio Cue Sheet Production",
                    "kind": "audio_production",
                    "description": (
                        "Audio-only creative workspace turning a structured brief into an editable "
                        "cue sheet, playable WAV preview, and synchronized media export."
                    ),
                    "objective": (
                        "Compose a 3-cue original soundbed for a 9-second product telemetry showcase "
                        "with synchronized event markers and provenance."
                    ),
                    "default_target_id": "target-offline-fixture",
                    "permissions": {
                        "allowed_actors": ["operator", "reviewer", "ci-runner", "command-center"],
                        "allowed_tools": ["generate_cue_sheet", "render_audio_preview"],
                        "blocked_tools": [],
                        "actuation_allowed": False,
                        "require_approval_for": [],
                    },
                    "workflow": {
                        "id": "wf-audio-brief-v1",
                        "label": "v1 — Synchronized 3-Cue Soundbed",
                        "prompt_template": "Convert brief into timed cues for: {objective}",
                        "system_instructions": "Produce original procedural fixture cues with clear provenance.",
                        "fixture_config": {"duration_ms": 9000, "tempo_bpm": 108},
                        "tool_policy": {"approval_required": []},
                        "budgets": {
                            "max_steps": 6,
                            "max_tool_calls": 4,
                            "max_tokens": 1600,
                            "deadline_ms": 15000,
                            "max_retries": 1,
                        },
                    },
                },
            ]

            for proj in starter_projects:
                wf = proj["workflow"]
                conn.execute(
                    """
                    INSERT INTO wb_projects
                    (id, name, kind, description, objective, active_workflow_version_id,
                     default_target_id, permissions_json, created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        proj["id"],
                        proj["name"],
                        proj["kind"],
                        proj["description"],
                        proj["objective"],
                        wf["id"],
                        proj["default_target_id"],
                        json.dumps(proj["permissions"]),
                        now,
                        now,
                    ),
                )
                conn.execute(
                    """
                    INSERT INTO wb_workflow_versions
                    (id, project_id, version_num, label, prompt_template, system_instructions,
                     fixture_config_json, tool_policy_json, budgets_json, created_by, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        wf["id"],
                        proj["id"],
                        1,
                        wf["label"],
                        wf["prompt_template"],
                        wf["system_instructions"],
                        json.dumps(wf["fixture_config"]),
                        json.dumps(wf["tool_policy"]),
                        json.dumps(wf["budgets"]),
                        "system",
                        now,
                    ),
                )

    # ── Projects & Workflow Versions ────────────────────────────────────────

    def list_projects(self) -> list[dict[str, Any]]:
        with self._conn() as conn:
            rows = conn.execute(
                "SELECT * FROM wb_projects ORDER BY created_at ASC"
            ).fetchall()
            out: list[dict[str, Any]] = []
            for r in rows:
                p = self._row_to_project(r)
                run_count = conn.execute(
                    "SELECT COUNT(*) AS c FROM wb_runs WHERE project_id = ?", (p["id"],)
                ).fetchone()["c"]
                last_run = conn.execute(
                    "SELECT id, status, created_at FROM wb_runs WHERE project_id = ? ORDER BY created_at DESC LIMIT 1",
                    (p["id"],),
                ).fetchone()
                p["run_count"] = int(run_count)
                p["last_run"] = dict(last_run) if last_run else None
                out.append(p)
            return out

    def get_project(self, project_id: str) -> dict[str, Any] | None:
        with self._conn() as conn:
            row = conn.execute(
                "SELECT * FROM wb_projects WHERE id = ?", (project_id,)
            ).fetchone()
            if not row:
                return None
            p = self._row_to_project(row)
            versions = conn.execute(
                "SELECT * FROM wb_workflow_versions WHERE project_id = ? ORDER BY version_num DESC",
                (project_id,),
            ).fetchall()
            p["workflow_versions"] = [self._row_to_wf(v) for v in versions]
            return p

    def create_project(
        self,
        *,
        name: str,
        kind: str,
        objective: str,
        description: str = "",
        default_target_id: str = "target-offline-fixture",
        prompt_template: str | None = None,
        system_instructions: str = "",
        fixture_config: dict[str, Any] | None = None,
        permissions: dict[str, Any] | None = None,
        budgets: dict[str, Any] | None = None,
        created_by: str = "operator",
    ) -> dict[str, Any]:
        now = utc_now()
        project_id = f"proj-{uuid.uuid4().hex[:10]}"
        wf_id = f"wf-{uuid.uuid4().hex[:10]}"
        perms = permissions or {
            "allowed_actors": ["operator", "reviewer", "ci-runner", "command-center"],
            "allowed_tools": [
                "read_sensor_sequence",
                "classify_frame_evidence",
                "queue_visual_review",
                "generate_cue_sheet",
                "evaluate_fixture_cases",
                "profile_runtime_workload",
            ],
            "blocked_tools": ["actuate_conveyor_stop", "move_robot_arm"],
            "actuation_allowed": False,
            "require_approval_for": ["queue_visual_review"],
        }
        wf_budgets = budgets or {
            "max_steps": 8,
            "max_tool_calls": 6,
            "max_tokens": 2400,
            "deadline_ms": 15000,
            "max_retries": 2,
        }
        tmpl = prompt_template or f"Execute {kind} workflow for objective: {{objective}}"
        with self._conn() as conn:
            conn.execute(
                """
                INSERT INTO wb_projects
                (id, name, kind, description, objective, active_workflow_version_id,
                 default_target_id, permissions_json, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    project_id,
                    name,
                    kind,
                    description,
                    objective,
                    wf_id,
                    default_target_id,
                    json.dumps(perms),
                    now,
                    now,
                ),
            )
            conn.execute(
                """
                INSERT INTO wb_workflow_versions
                (id, project_id, version_num, label, prompt_template, system_instructions,
                 fixture_config_json, tool_policy_json, budgets_json, created_by, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    wf_id,
                    project_id,
                    1,
                    "v1 — Initial Workflow",
                    tmpl,
                    system_instructions,
                    json.dumps(fixture_config or {}),
                    json.dumps({"actuation_allowed": False}),
                    json.dumps(wf_budgets),
                    created_by,
                    now,
                ),
            )
        return self.get_project(project_id)  # type: ignore[return-value]

    def create_workflow_version(
        self,
        *,
        project_id: str,
        label: str,
        prompt_template: str,
        system_instructions: str = "",
        fixture_config: dict[str, Any] | None = None,
        tool_policy: dict[str, Any] | None = None,
        budgets: dict[str, Any] | None = None,
        created_by: str = "operator",
        activate: bool = True,
    ) -> dict[str, Any]:
        now = utc_now()
        with self._conn() as conn:
            row = conn.execute(
                "SELECT COALESCE(MAX(version_num), 0) AS m FROM wb_workflow_versions WHERE project_id = ?",
                (project_id,),
            ).fetchone()
            next_ver = int(row["m"]) + 1
            wf_id = f"wf-{project_id[-8:]}-v{next_ver}-{uuid.uuid4().hex[:4]}"
            conn.execute(
                """
                INSERT INTO wb_workflow_versions
                (id, project_id, version_num, label, prompt_template, system_instructions,
                 fixture_config_json, tool_policy_json, budgets_json, created_by, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    wf_id,
                    project_id,
                    next_ver,
                    label or f"v{next_ver}",
                    prompt_template,
                    system_instructions,
                    json.dumps(fixture_config or {}),
                    json.dumps(tool_policy or {"actuation_allowed": False}),
                    json.dumps(
                        budgets
                        or {
                            "max_steps": 8,
                            "max_tool_calls": 6,
                            "max_tokens": 2400,
                            "deadline_ms": 15000,
                            "max_retries": 2,
                        }
                    ),
                    created_by,
                    now,
                ),
            )
            if activate:
                conn.execute(
                    "UPDATE wb_projects SET active_workflow_version_id = ?, updated_at = ? WHERE id = ?",
                    (wf_id, now, project_id),
                )
            wf_row = conn.execute(
                "SELECT * FROM wb_workflow_versions WHERE id = ?", (wf_id,)
            ).fetchone()
            return self._row_to_wf(wf_row)

    def get_workflow_version(self, workflow_version_id: str) -> dict[str, Any] | None:
        with self._conn() as conn:
            row = conn.execute(
                "SELECT * FROM wb_workflow_versions WHERE id = ?", (workflow_version_id,)
            ).fetchone()
            return self._row_to_wf(row) if row else None

    # ── Execution Targets ───────────────────────────────────────────────────

    def list_targets(self) -> list[dict[str, Any]]:
        with self._conn() as conn:
            rows = conn.execute(
                "SELECT * FROM wb_execution_targets ORDER BY id ASC"
            ).fetchall()
            return [self._row_to_target(r) for r in rows]

    def get_target(self, target_id: str) -> dict[str, Any] | None:
        with self._conn() as conn:
            row = conn.execute(
                "SELECT * FROM wb_execution_targets WHERE id = ?", (target_id,)
            ).fetchone()
            return self._row_to_target(row) if row else None

    def upsert_target(self, target: dict[str, Any]) -> dict[str, Any]:
        now = utc_now()
        tid = target.get("id") or f"target-{uuid.uuid4().hex[:8]}"
        with self._conn() as conn:
            conn.execute(
                """
                INSERT INTO wb_execution_targets
                (id, name, kind, endpoint, model_id, capabilities_json, status, metadata_json, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    name=excluded.name,
                    kind=excluded.kind,
                    endpoint=excluded.endpoint,
                    model_id=excluded.model_id,
                    capabilities_json=excluded.capabilities_json,
                    status=excluded.status,
                    metadata_json=excluded.metadata_json,
                    updated_at=excluded.updated_at
                """,
                (
                    tid,
                    target["name"],
                    target["kind"],
                    target.get("endpoint", ""),
                    target.get("model_id", ""),
                    json.dumps(target.get("capabilities", {})),
                    target.get("status", "configured"),
                    json.dumps(target.get("metadata", {})),
                    now,
                ),
            )
        return self.get_target(tid)  # type: ignore[return-value]

    # ── Runs, Events, Artifacts, Approvals, Idempotency ─────────────────────

    def find_run_by_idempotency(self, project_id: str, idempotency_key: str) -> dict[str, Any] | None:
        with self._conn() as conn:
            row = conn.execute(
                "SELECT * FROM wb_runs WHERE project_id = ? AND idempotency_key = ?",
                (project_id, idempotency_key),
            ).fetchone()
            return self._row_to_run(row) if row else None

    def create_run(
        self,
        *,
        project_id: str,
        workflow_version_id: str,
        target_id: str,
        mode: str,
        actor: str,
        scopes: list[str],
        seed: int,
        budgets: dict[str, Any],
        input_payload: dict[str, Any],
        idempotency_key: str | None = None,
        baseline_run_id: str | None = None,
    ) -> dict[str, Any]:
        now = utc_now()
        run_id = f"run-{uuid.uuid4().hex[:12]}"
        with self._conn() as conn:
            conn.execute(
                """
                INSERT INTO wb_runs
                (id, project_id, workflow_version_id, target_id, mode, status, actor, scopes_json,
                 seed, idempotency_key, budgets_json, usage_json, metrics_json, input_json,
                 baseline_run_id, started_at, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    run_id,
                    project_id,
                    workflow_version_id,
                    target_id,
                    mode,
                    "queued",
                    actor,
                    json.dumps(scopes),
                    seed,
                    idempotency_key,
                    json.dumps(budgets),
                    json.dumps({"steps": 0, "tool_calls": 0, "tokens": 0, "retries": 0}),
                    json.dumps({}),
                    json.dumps(input_payload),
                    baseline_run_id,
                    now,
                    now,
                ),
            )
            row = conn.execute("SELECT * FROM wb_runs WHERE id = ?", (run_id,)).fetchone()
            return self._row_to_run(row)

    def update_run(
        self,
        run_id: str,
        *,
        status: str | None = None,
        usage: dict[str, Any] | None = None,
        metrics: dict[str, Any] | None = None,
        error_message: str | None = None,
        finished: bool = False,
    ) -> dict[str, Any]:
        with self._conn() as conn:
            current = conn.execute("SELECT * FROM wb_runs WHERE id = ?", (run_id,)).fetchone()
            if not current:
                raise KeyError(f"Unknown run_id: {run_id}")
            new_status = status if status is not None else current["status"]
            new_usage = json.dumps(usage) if usage is not None else current["usage_json"]
            new_metrics = json.dumps(metrics) if metrics is not None else current["metrics_json"]
            new_error = error_message if error_message is not None else current["error_message"]
            new_finished = utc_now() if finished else current["finished_at"]
            conn.execute(
                """
                UPDATE wb_runs
                SET status = ?, usage_json = ?, metrics_json = ?, error_message = ?, finished_at = ?
                WHERE id = ?
                """,
                (new_status, new_usage, new_metrics, new_error, new_finished, run_id),
            )
            row = conn.execute("SELECT * FROM wb_runs WHERE id = ?", (run_id,)).fetchone()
            return self._row_to_run(row)

    def get_run(self, run_id: str) -> dict[str, Any] | None:
        with self._conn() as conn:
            row = conn.execute("SELECT * FROM wb_runs WHERE id = ?", (run_id,)).fetchone()
            return self._row_to_run(row) if row else None

    def list_runs(self, project_id: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
        with self._conn() as conn:
            if project_id:
                rows = conn.execute(
                    "SELECT * FROM wb_runs WHERE project_id = ? ORDER BY created_at DESC LIMIT ?",
                    (project_id, limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM wb_runs ORDER BY created_at DESC LIMIT ?",
                    (limit,),
                ).fetchall()
            return [self._row_to_run(r) for r in rows]

    def append_event(
        self,
        run_id: str,
        *,
        event_type: str,
        stage: str,
        payload: dict[str, Any],
    ) -> dict[str, Any]:
        now = utc_now()
        with self._conn() as conn:
            row = conn.execute(
                "SELECT COALESCE(MAX(seq), 0) AS s FROM wb_run_events WHERE run_id = ?",
                (run_id,),
            ).fetchone()
            seq = int(row["s"]) + 1
            conn.execute(
                """
                INSERT INTO wb_run_events (run_id, seq, event_type, stage, payload_json, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (run_id, seq, event_type, stage, json.dumps(payload), now),
            )
            return {
                "run_id": run_id,
                "seq": seq,
                "event_type": event_type,
                "stage": stage,
                "payload": payload,
                "created_at": now,
            }

    def list_events(self, run_id: str, after_seq: int = 0) -> list[dict[str, Any]]:
        with self._conn() as conn:
            rows = conn.execute(
                """
                SELECT * FROM wb_run_events
                WHERE run_id = ? AND seq > ?
                ORDER BY seq ASC
                """,
                (run_id, after_seq),
            ).fetchall()
            return [
                {
                    "run_id": r["run_id"],
                    "seq": int(r["seq"]),
                    "event_type": r["event_type"],
                    "stage": r["stage"],
                    "payload": _loads(r["payload_json"], {}),
                    "created_at": r["created_at"],
                }
                for r in rows
            ]

    def save_artifact(
        self,
        *,
        run_id: str,
        artifact_type: str,
        title: str,
        data: dict[str, Any],
        content_type: str = "application/json",
    ) -> dict[str, Any]:
        now = utc_now()
        art_id = f"art-{uuid.uuid4().hex[:10]}"
        digest = stable_sha256(data)
        with self._conn() as conn:
            conn.execute(
                """
                INSERT INTO wb_run_artifacts
                (id, run_id, artifact_type, title, content_type, data_json, sha256, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (art_id, run_id, artifact_type, title, content_type, json.dumps(data), digest, now),
            )
            return {
                "id": art_id,
                "run_id": run_id,
                "artifact_type": artifact_type,
                "title": title,
                "content_type": content_type,
                "data": data,
                "sha256": digest,
                "created_at": now,
            }

    def list_artifacts(self, run_id: str) -> list[dict[str, Any]]:
        with self._conn() as conn:
            rows = conn.execute(
                "SELECT * FROM wb_run_artifacts WHERE run_id = ? ORDER BY created_at ASC",
                (run_id,),
            ).fetchall()
            return [
                {
                    "id": r["id"],
                    "run_id": r["run_id"],
                    "artifact_type": r["artifact_type"],
                    "title": r["title"],
                    "content_type": r["content_type"],
                    "data": _loads(r["data_json"], {}),
                    "sha256": r["sha256"],
                    "created_at": r["created_at"],
                }
                for r in rows
            ]

    def create_approval(
        self,
        *,
        run_id: str,
        action_type: str,
        target_queue: str,
        proposed_payload: dict[str, Any],
        required_scope: str = "approval:decide",
    ) -> dict[str, Any]:
        now = utc_now()
        app_id = f"appr-{uuid.uuid4().hex[:10]}"
        digest = stable_sha256(proposed_payload)
        with self._conn() as conn:
            conn.execute(
                """
                INSERT INTO wb_approvals
                (id, run_id, action_type, target_queue, proposed_payload_json, payload_sha256,
                 status, required_scope, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    app_id,
                    run_id,
                    action_type,
                    target_queue,
                    json.dumps(proposed_payload),
                    digest,
                    "pending",
                    required_scope,
                    now,
                ),
            )
            row = conn.execute("SELECT * FROM wb_approvals WHERE id = ?", (app_id,)).fetchone()
            return self._row_to_approval(row)

    def get_approval(self, approval_id: str) -> dict[str, Any] | None:
        with self._conn() as conn:
            row = conn.execute(
                "SELECT * FROM wb_approvals WHERE id = ?", (approval_id,)
            ).fetchone()
            return self._row_to_approval(row) if row else None

    def list_approvals(self, run_id: str) -> list[dict[str, Any]]:
        with self._conn() as conn:
            rows = conn.execute(
                "SELECT * FROM wb_approvals WHERE run_id = ? ORDER BY created_at ASC",
                (run_id,),
            ).fetchall()
            return [self._row_to_approval(r) for r in rows]

    def update_approval(
        self,
        approval_id: str,
        *,
        status: str,
        decided_by: str,
        decision_note: str = "",
        executed_result: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        now = utc_now()
        with self._conn() as conn:
            conn.execute(
                """
                UPDATE wb_approvals
                SET status = ?, decided_by = ?, decision_note = ?,
                    executed_result_json = ?, decided_at = ?
                WHERE id = ?
                """,
                (
                    status,
                    decided_by,
                    decision_note,
                    json.dumps(executed_result) if executed_result is not None else None,
                    now,
                    approval_id,
                ),
            )
            row = conn.execute(
                "SELECT * FROM wb_approvals WHERE id = ?", (approval_id,)
            ).fetchone()
            return self._row_to_approval(row)

    def get_tool_idempotency(self, idempotency_key: str) -> dict[str, Any] | None:
        with self._conn() as conn:
            row = conn.execute(
                "SELECT * FROM wb_tool_idempotency WHERE idempotency_key = ?",
                (idempotency_key,),
            ).fetchone()
            if not row:
                return None
            return {
                "idempotency_key": row["idempotency_key"],
                "run_id": row["run_id"],
                "tool_name": row["tool_name"],
                "result": _loads(row["result_json"], {}),
                "created_at": row["created_at"],
            }

    def record_tool_idempotency(
        self, *, idempotency_key: str, run_id: str, tool_name: str, result: dict[str, Any]
    ) -> None:
        with self._conn() as conn:
            conn.execute(
                """
                INSERT OR IGNORE INTO wb_tool_idempotency
                (idempotency_key, run_id, tool_name, result_json, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (idempotency_key, run_id, tool_name, json.dumps(result), utc_now()),
            )

    # ── Audio Jobs ──────────────────────────────────────────────────────────

    def create_audio_job(
        self,
        *,
        run_id: str,
        status: str,
        provider_mode: str,
        cue_sheet: dict[str, Any],
        wav_base64: str | None = None,
        waveform: list[float] | None = None,
        provenance: dict[str, Any] | None = None,
        error_message: str | None = None,
    ) -> dict[str, Any]:
        now = utc_now()
        job_id = f"audio-{uuid.uuid4().hex[:10]}"
        with self._conn() as conn:
            conn.execute(
                """
                INSERT INTO wb_audio_jobs
                (id, run_id, status, provider_mode, cue_sheet_json, wav_base64,
                 waveform_json, provenance_json, error_message, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    job_id,
                    run_id,
                    status,
                    provider_mode,
                    json.dumps(cue_sheet),
                    wav_base64,
                    json.dumps(waveform or []),
                    json.dumps(provenance or {}),
                    error_message,
                    now,
                    now,
                ),
            )
            row = conn.execute("SELECT * FROM wb_audio_jobs WHERE id = ?", (job_id,)).fetchone()
            return self._row_to_audio_job(row)

    def update_audio_job(
        self,
        job_id: str,
        *,
        status: str | None = None,
        cue_sheet: dict[str, Any] | None = None,
        wav_base64: str | None = None,
        waveform: list[float] | None = None,
        provenance: dict[str, Any] | None = None,
        error_message: str | None = None,
    ) -> dict[str, Any]:
        now = utc_now()
        with self._conn() as conn:
            cur = conn.execute("SELECT * FROM wb_audio_jobs WHERE id = ?", (job_id,)).fetchone()
            if not cur:
                raise KeyError(f"Unknown audio job: {job_id}")
            conn.execute(
                """
                UPDATE wb_audio_jobs
                SET status = ?, cue_sheet_json = ?, wav_base64 = ?, waveform_json = ?,
                    provenance_json = ?, error_message = ?, updated_at = ?
                WHERE id = ?
                """,
                (
                    status if status is not None else cur["status"],
                    json.dumps(cue_sheet) if cue_sheet is not None else cur["cue_sheet_json"],
                    wav_base64 if wav_base64 is not None else cur["wav_base64"],
                    json.dumps(waveform) if waveform is not None else cur["waveform_json"],
                    json.dumps(provenance) if provenance is not None else cur["provenance_json"],
                    error_message if error_message is not None else cur["error_message"],
                    now,
                    job_id,
                ),
            )
            row = conn.execute("SELECT * FROM wb_audio_jobs WHERE id = ?", (job_id,)).fetchone()
            return self._row_to_audio_job(row)

    def get_audio_job(self, job_id: str) -> dict[str, Any] | None:
        with self._conn() as conn:
            row = conn.execute("SELECT * FROM wb_audio_jobs WHERE id = ?", (job_id,)).fetchone()
            return self._row_to_audio_job(row) if row else None

    def list_audio_jobs(self, run_id: str) -> list[dict[str, Any]]:
        with self._conn() as conn:
            rows = conn.execute(
                "SELECT * FROM wb_audio_jobs WHERE run_id = ? ORDER BY created_at DESC",
                (run_id,),
            ).fetchall()
            return [self._row_to_audio_job(r) for r in rows]

    # ── Benchmark Reports ───────────────────────────────────────────────────

    def save_benchmark_report(
        self,
        *,
        label: str,
        target_id: str,
        source: str,
        hardware: dict[str, Any],
        workload: dict[str, Any],
        metrics: dict[str, Any],
        project_id: str | None = None,
        run_id: str | None = None,
        notes: str = "",
    ) -> dict[str, Any]:
        now = utc_now()
        rep_id = f"bench-{uuid.uuid4().hex[:10]}"
        with self._conn() as conn:
            conn.execute(
                """
                INSERT INTO wb_benchmark_reports
                (id, project_id, run_id, label, target_id, source,
                 hardware_json, workload_json, metrics_json, notes, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    rep_id,
                    project_id,
                    run_id,
                    label,
                    target_id,
                    source,
                    json.dumps(hardware),
                    json.dumps(workload),
                    json.dumps(metrics),
                    notes,
                    now,
                ),
            )
            row = conn.execute(
                "SELECT * FROM wb_benchmark_reports WHERE id = ?", (rep_id,)
            ).fetchone()
            return self._row_to_bench(row)

    def list_benchmark_reports(self, limit: int = 50) -> list[dict[str, Any]]:
        with self._conn() as conn:
            rows = conn.execute(
                "SELECT * FROM wb_benchmark_reports ORDER BY created_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
            return [self._row_to_bench(r) for r in rows]

    def get_benchmark_report(self, report_id: str) -> dict[str, Any] | None:
        with self._conn() as conn:
            row = conn.execute(
                "SELECT * FROM wb_benchmark_reports WHERE id = ?", (report_id,)
            ).fetchone()
            return self._row_to_bench(row) if row else None

    # ── Row Mappers ─────────────────────────────────────────────────────────

    @staticmethod
    def _row_to_project(r: sqlite3.Row) -> dict[str, Any]:
        return {
            "id": r["id"],
            "name": r["name"],
            "kind": r["kind"],
            "description": r["description"],
            "objective": r["objective"],
            "active_workflow_version_id": r["active_workflow_version_id"],
            "default_target_id": r["default_target_id"],
            "permissions": _loads(r["permissions_json"], {}),
            "created_at": r["created_at"],
            "updated_at": r["updated_at"],
        }

    @staticmethod
    def _row_to_wf(r: sqlite3.Row) -> dict[str, Any]:
        return {
            "id": r["id"],
            "project_id": r["project_id"],
            "version_num": int(r["version_num"]),
            "label": r["label"],
            "prompt_template": r["prompt_template"],
            "system_instructions": r["system_instructions"],
            "fixture_config": _loads(r["fixture_config_json"], {}),
            "tool_policy": _loads(r["tool_policy_json"], {}),
            "budgets": _loads(r["budgets_json"], {}),
            "created_by": r["created_by"],
            "created_at": r["created_at"],
        }

    @staticmethod
    def _row_to_target(r: sqlite3.Row) -> dict[str, Any]:
        return {
            "id": r["id"],
            "name": r["name"],
            "kind": r["kind"],
            "endpoint": r["endpoint"],
            "model_id": r["model_id"],
            "capabilities": _loads(r["capabilities_json"], {}),
            "status": r["status"],
            "metadata": _loads(r["metadata_json"], {}),
            "updated_at": r["updated_at"],
        }

    @staticmethod
    def _row_to_run(r: sqlite3.Row) -> dict[str, Any]:
        return {
            "id": r["id"],
            "project_id": r["project_id"],
            "workflow_version_id": r["workflow_version_id"],
            "target_id": r["target_id"],
            "mode": r["mode"],
            "status": r["status"],
            "actor": r["actor"],
            "scopes": _loads(r["scopes_json"], []),
            "seed": int(r["seed"]),
            "idempotency_key": r["idempotency_key"],
            "budgets": _loads(r["budgets_json"], {}),
            "usage": _loads(r["usage_json"], {}),
            "metrics": _loads(r["metrics_json"], {}),
            "input": _loads(r["input_json"], {}),
            "baseline_run_id": r["baseline_run_id"],
            "error_message": r["error_message"],
            "started_at": r["started_at"],
            "finished_at": r["finished_at"],
            "created_at": r["created_at"],
        }

    @staticmethod
    def _row_to_approval(r: sqlite3.Row) -> dict[str, Any]:
        return {
            "id": r["id"],
            "run_id": r["run_id"],
            "action_type": r["action_type"],
            "target_queue": r["target_queue"],
            "proposed_payload": _loads(r["proposed_payload_json"], {}),
            "payload_sha256": r["payload_sha256"],
            "status": r["status"],
            "required_scope": r["required_scope"],
            "decided_by": r["decided_by"],
            "decision_note": r["decision_note"],
            "executed_result": _loads(r["executed_result_json"], None),
            "created_at": r["created_at"],
            "decided_at": r["decided_at"],
        }

    @staticmethod
    def _row_to_audio_job(r: sqlite3.Row) -> dict[str, Any]:
        return {
            "id": r["id"],
            "run_id": r["run_id"],
            "status": r["status"],
            "provider_mode": r["provider_mode"],
            "cue_sheet": _loads(r["cue_sheet_json"], {}),
            "wav_base64": r["wav_base64"],
            "waveform": _loads(r["waveform_json"], []),
            "provenance": _loads(r["provenance_json"], {}),
            "error_message": r["error_message"],
            "created_at": r["created_at"],
            "updated_at": r["updated_at"],
        }

    @staticmethod
    def _row_to_bench(r: sqlite3.Row) -> dict[str, Any]:
        return {
            "id": r["id"],
            "project_id": r["project_id"],
            "run_id": r["run_id"],
            "label": r["label"],
            "target_id": r["target_id"],
            "source": r["source"],
            "hardware": _loads(r["hardware_json"], {}),
            "workload": _loads(r["workload_json"], {}),
            "metrics": _loads(r["metrics_json"], {}),
            "notes": r["notes"],
            "created_at": r["created_at"],
        }

"""Additive workbench core tables (projects, workflows, runs, events, artifacts, approvals, audio, benchmarks).

Revision ID: 0002_workbench_core
Revises: 0001_initial_schema
Create Date: 2026-12-28
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "0002_workbench_core"
down_revision = "0001_initial_schema"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "wb_projects",
        sa.Column("id", sa.Text(), primary_key=True),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("description", sa.Text(), nullable=False, server_default=""),
        sa.Column("objective", sa.Text(), nullable=False, server_default=""),
        sa.Column("active_workflow_version_id", sa.Text(), nullable=True),
        sa.Column("default_target_id", sa.Text(), nullable=False, server_default="target-offline-fixture"),
        sa.Column("permissions_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("created_at", sa.Text(), nullable=False),
        sa.Column("updated_at", sa.Text(), nullable=False),
    )
    op.create_table(
        "wb_workflow_versions",
        sa.Column("id", sa.Text(), primary_key=True),
        sa.Column("project_id", sa.Text(), sa.ForeignKey("wb_projects.id"), nullable=False),
        sa.Column("version_num", sa.Integer(), nullable=False),
        sa.Column("label", sa.Text(), nullable=False, server_default=""),
        sa.Column("prompt_template", sa.Text(), nullable=False),
        sa.Column("system_instructions", sa.Text(), nullable=False, server_default=""),
        sa.Column("fixture_config_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("tool_policy_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("budgets_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("created_by", sa.Text(), nullable=False, server_default="system"),
        sa.Column("created_at", sa.Text(), nullable=False),
    )
    op.create_table(
        "wb_runs",
        sa.Column("id", sa.Text(), primary_key=True),
        sa.Column("project_id", sa.Text(), sa.ForeignKey("wb_projects.id"), nullable=False),
        sa.Column("workflow_version_id", sa.Text(), sa.ForeignKey("wb_workflow_versions.id"), nullable=False),
        sa.Column("target_id", sa.Text(), nullable=False),
        sa.Column("mode", sa.Text(), nullable=False, server_default="optimized"),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("actor", sa.Text(), nullable=False),
        sa.Column("scopes_json", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("seed", sa.Integer(), nullable=False, server_default="42"),
        sa.Column("idempotency_key", sa.Text(), nullable=True),
        sa.Column("budgets_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("usage_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("metrics_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("input_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("baseline_run_id", sa.Text(), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("started_at", sa.Text(), nullable=True),
        sa.Column("finished_at", sa.Text(), nullable=True),
        sa.Column("created_at", sa.Text(), nullable=False),
    )
    op.create_table(
        "wb_run_events",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("run_id", sa.Text(), sa.ForeignKey("wb_runs.id"), nullable=False),
        sa.Column("seq", sa.Integer(), nullable=False),
        sa.Column("event_type", sa.Text(), nullable=False),
        sa.Column("stage", sa.Text(), nullable=False, server_default="core"),
        sa.Column("payload_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("created_at", sa.Text(), nullable=False),
    )
    op.create_table(
        "wb_run_artifacts",
        sa.Column("id", sa.Text(), primary_key=True),
        sa.Column("run_id", sa.Text(), sa.ForeignKey("wb_runs.id"), nullable=False),
        sa.Column("artifact_type", sa.Text(), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("content_type", sa.Text(), nullable=False, server_default="application/json"),
        sa.Column("data_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("sha256", sa.Text(), nullable=False),
        sa.Column("created_at", sa.Text(), nullable=False),
    )
    op.create_table(
        "wb_approvals",
        sa.Column("id", sa.Text(), primary_key=True),
        sa.Column("run_id", sa.Text(), sa.ForeignKey("wb_runs.id"), nullable=False),
        sa.Column("action_type", sa.Text(), nullable=False),
        sa.Column("target_queue", sa.Text(), nullable=False, server_default="visual-inspection-review"),
        sa.Column("proposed_payload_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("payload_sha256", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False, server_default="pending"),
        sa.Column("required_scope", sa.Text(), nullable=False, server_default="approval:decide"),
        sa.Column("decided_by", sa.Text(), nullable=True),
        sa.Column("decision_note", sa.Text(), nullable=True),
        sa.Column("executed_result_json", sa.Text(), nullable=True),
        sa.Column("created_at", sa.Text(), nullable=False),
        sa.Column("decided_at", sa.Text(), nullable=True),
    )
    op.create_table(
        "wb_audio_jobs",
        sa.Column("id", sa.Text(), primary_key=True),
        sa.Column("run_id", sa.Text(), sa.ForeignKey("wb_runs.id"), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("provider_mode", sa.Text(), nullable=False),
        sa.Column("cue_sheet_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("wav_base64", sa.Text(), nullable=True),
        sa.Column("waveform_json", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("provenance_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("created_at", sa.Text(), nullable=False),
        sa.Column("updated_at", sa.Text(), nullable=False),
    )
    op.create_table(
        "wb_benchmark_reports",
        sa.Column("id", sa.Text(), primary_key=True),
        sa.Column("project_id", sa.Text(), nullable=True),
        sa.Column("run_id", sa.Text(), nullable=True),
        sa.Column("label", sa.Text(), nullable=False),
        sa.Column("target_id", sa.Text(), nullable=False),
        sa.Column("source", sa.Text(), nullable=False, server_default="measured"),
        sa.Column("hardware_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("workload_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("metrics_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("notes", sa.Text(), nullable=False, server_default=""),
        sa.Column("created_at", sa.Text(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("wb_benchmark_reports")
    op.drop_table("wb_audio_jobs")
    op.drop_table("wb_approvals")
    op.drop_table("wb_run_artifacts")
    op.drop_table("wb_run_events")
    op.drop_table("wb_runs")
    op.drop_table("wb_workflow_versions")
    op.drop_table("wb_projects")

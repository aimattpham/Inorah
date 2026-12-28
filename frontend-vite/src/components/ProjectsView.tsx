import { useState } from "react";
import {
  Camera,
  Cpu,
  FolderPlus,
  Music,
  Play,
  RefreshCw,
  ShieldCheck,
  Terminal,
} from "lucide-react";
import type {
  ExecutionTarget,
  HardwareProfile,
  WorkbenchProject,
  WorkbenchRun,
} from "../workbenchApi";

interface ProjectsViewProps {
  projects: WorkbenchProject[];
  targets: ExecutionTarget[];
  hardware: HardwareProfile | null;
  runs: WorkbenchRun[];
  busy: boolean;
  error: string | null;
  onRefresh: () => void;
  onLaunchRun: (opts: {
    projectId: string;
    targetId: string;
    mode: "optimized" | "baseline";
    dropFrameId?: string;
    allowFallback?: boolean;
  }) => void;
  onOpenRun: (runId: string) => void;
  onCreateProject: (payload: {
    name: string;
    kind: string;
    objective: string;
    description: string;
  }) => Promise<void>;
}

const KIND_META: Record<string, { label: string; icon: typeof Camera }> = {
  visual_inspection: { label: "Robotics & Physical AI", icon: Camera },
  agent_eval: { label: "AI DevTools & Evals", icon: Terminal },
  runtime_benchmark: { label: "Inference & Chips", icon: Cpu },
  audio_production: { label: "Generative Audio", icon: Music },
};

export function ProjectsView({
  projects,
  targets,
  hardware,
  runs,
  busy,
  error,
  onRefresh,
  onLaunchRun,
  onOpenRun,
  onCreateProject,
}: ProjectsViewProps) {
  const [selectedTargetId, setSelectedTargetId] = useState("target-offline-fixture");
  const [mode, setMode] = useState<"optimized" | "baseline">("optimized");
  const [dropFrame, setDropFrame] = useState(false);
  const [allowFallback, setAllowFallback] = useState(true);
  const [showCreate, setShowCreate] = useState(false);
  const [newName, setNewName] = useState("");
  const [newKind, setNewKind] = useState("visual_inspection");
  const [newObjective, setNewObjective] = useState("");

  const flagship = projects.find((p) => p.id === "proj-visual-inspection") ?? projects[0];

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newName.trim() || !newObjective.trim()) return;
    await onCreateProject({
      name: newName.trim(),
      kind: newKind,
      objective: newObjective.trim(),
      description: `Custom ${newKind} project created in Inorah Workbench.`,
    });
    setNewName("");
    setNewObjective("");
    setShowCreate(false);
  };

  return (
    <div className="governance-workspace">
      <div className="workspace-header">
        <div>
          <span className="workspace-kicker">AI Engineering Workbench</span>
          <h1 className="workspace-title">Projects &amp; Launch</h1>
          <p className="workspace-description">
            One project, one versioned workflow, one execution target, and one durable run dossier across physical inspection, agent evals, runtime profiling, voice/multimodal Q&amp;A, and generative audio.
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <button
            type="button"
            className="secondary-control"
            onClick={() => setShowCreate((v) => !v)}
          >
            <FolderPlus className="w-4 h-4" />
            New Project
          </button>
          <button
            type="button"
            className="secondary-control"
            onClick={onRefresh}
            disabled={busy}
          >
            <RefreshCw className="w-4 h-4" />
            Refresh
          </button>
        </div>
      </div>

      {error && <div className="inline-error">{error}</div>}

      {/* Flagship Visual Inspection Run Launcher */}
      {flagship && (
        <section className="workspace-card">
          <div className="panel-heading">
            <div className="icon-heading">
              <Camera className="w-5 h-5" />
              <div>
                <span className="workspace-kicker">Flagship Demo</span>
                <h2>{flagship.name}</h2>
              </div>
            </div>
            <span className="status-chip verified">Non-Actuating Simulator Ready</span>
          </div>

          <p className="muted-note" style={{ fontSize: 13.5, color: "var(--ink-2)" }}>
            {flagship.objective}
          </p>

          <div className="filter-row" style={{ marginTop: 14, alignItems: "center" }}>
            <select
              aria-label="Execution target"
              value={selectedTargetId}
              onChange={(e) => setSelectedTargetId(e.target.value)}
            >
              {targets.map((t) => (
                <option key={t.id} value={t.id}>
                  {t.name} ({t.status})
                </option>
              ))}
            </select>

            <div className="segmented" role="group" aria-label="Execution mode">
              <button
                type="button"
                aria-pressed={mode === "optimized"}
                onClick={() => setMode("optimized")}
              >
                Optimized
              </button>
              <button
                type="button"
                aria-pressed={mode === "baseline"}
                onClick={() => setMode("baseline")}
              >
                Baseline
              </button>
            </div>

            <label className="flex items-center gap-2 text-xs font-semibold" style={{ color: "var(--ink-2)" }}>
              <input
                type="checkbox"
                checked={dropFrame}
                onChange={(e) => setDropFrame(e.target.checked)}
              />
              Simulate absent frame-003
            </label>

            <label className="flex items-center gap-2 text-xs font-semibold" style={{ color: "var(--ink-2)" }}>
              <input
                type="checkbox"
                checked={allowFallback}
                onChange={(e) => setAllowFallback(e.target.checked)}
              />
              Fallback to offline fixture
            </label>

            <button
              type="button"
              className="primary-control"
              disabled={busy}
              onClick={() =>
                onLaunchRun({
                  projectId: flagship.id,
                  targetId: selectedTargetId,
                  mode,
                  dropFrameId: dropFrame ? "frame-003" : undefined,
                  allowFallback,
                })
              }
            >
              <Play className="w-4 h-4" />
              {busy ? "Running…" : "Launch Visual Inspection Run"}
            </button>
          </div>
        </section>
      )}

      {/* Optional New Project Form */}
      {showCreate && (
        <section className="workspace-card">
          <div className="panel-heading">
            <h2>Create New Workbench Project</h2>
          </div>
          <form onSubmit={handleCreate} className="grid gap-3">
            <div className="grid gap-3 md:grid-cols-2">
              <div>
                <label className="field-label">Project Name</label>
                <input
                  className="field"
                  value={newName}
                  onChange={(e) => setNewName(e.target.value)}
                  placeholder="e.g. SMT Line B Optical QA"
                  required
                />
              </div>
              <div>
                <label className="field-label">Workflow Kind</label>
                <select
                  className="field"
                  value={newKind}
                  onChange={(e) => setNewKind(e.target.value)}
                >
                  <option value="visual_inspection">Visual Inspection (Robotics &amp; Physical AI)</option>
                  <option value="agent_eval">Text Agent Evaluation</option>
                  <option value="runtime_benchmark">Model &amp; Runtime Comparison</option>
                  <option value="audio_production">Audio Cue Sheet Production</option>
                </select>
              </div>
            </div>
            <div>
              <label className="field-label">Objective</label>
              <textarea
                className="field"
                rows={2}
                value={newObjective}
                onChange={(e) => setNewObjective(e.target.value)}
                placeholder="Describe what the run should inspect, evaluate, profile, or compose."
                required
              />
            </div>
            <div className="flex gap-2">
              <button type="submit" className="primary-control" disabled={busy}>
                Create Project
              </button>
              <button
                type="button"
                className="secondary-control"
                onClick={() => setShowCreate(false)}
              >
                Cancel
              </button>
            </div>
          </form>
        </section>
      )}

      {/* Reusable Workbench Projects Grid */}
      <section className="workspace-card">
        <div className="panel-heading">
          <div className="icon-heading">
            <ShieldCheck className="w-5 h-5" />
            <h2>Workbench Projects ({projects.length})</h2>
          </div>
          {hardware && (
            <span className="context-pill mono">
              {hardware.cpu_model} · {hardware.unified_memory_gb ?? "?"} GB
            </span>
          )}
        </div>

        <div className="sample-grid">
          {projects.map((p) => {
            const meta = KIND_META[p.kind] ?? { label: p.kind, icon: Terminal };
            const Icon = meta.icon;
            return (
              <div key={p.id} className="sample-card" style={{ flexDirection: "column", gap: 10 }}>
                <div className="flex items-start justify-between w-full gap-2">
                  <span className="flex items-center gap-2">
                    <Icon className="w-4 h-4" />
                    <strong>{p.name}</strong>
                  </span>
                  <span className="status-chip neutral">{meta.label}</span>
                </div>
                <p className="muted-note" style={{ margin: 0 }}>
                  {p.description || p.objective}
                </p>
                <div className="flex items-center justify-between w-full gap-2 pt-1">
                  <span className="mono text-xs" style={{ color: "var(--muted)" }}>
                    {p.run_count ?? 0} run(s)
                    {p.last_run ? ` · last: ${p.last_run.status}` : ""}
                  </span>
                  <button
                    type="button"
                    className="secondary-control"
                    style={{ minHeight: 32, padding: "4px 10px", fontSize: 12 }}
                    disabled={busy}
                    onClick={() =>
                      onLaunchRun({
                        projectId: p.id,
                        targetId: selectedTargetId,
                        mode,
                        allowFallback,
                      })
                    }
                  >
                    <Play className="w-3.5 h-3.5" />
                    Run
                  </button>
                </div>
              </div>
            );
          })}
        </div>
      </section>

      {/* Durable Recent Runs Table */}
      <section className="workspace-card">
        <div className="panel-heading">
          <h2>Recent Runs Across Projects</h2>
          <span className="muted-note" style={{ margin: 0 }}>
            Durable SQLite run dossiers — preserved across app restarts
          </span>
        </div>

        {runs.length === 0 ? (
          <div className="empty-state">
            <h2>No runs recorded yet</h2>
            <p>Launch the Visual Inspection Run or any reusable project above to populate the run dossier.</p>
          </div>
        ) : (
          <div className="table-scroll">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Run ID</th>
                  <th>Project</th>
                  <th>Mode / Target</th>
                  <th>Status</th>
                  <th>Tokens</th>
                  <th>Action</th>
                </tr>
              </thead>
              <tbody>
                {runs.slice(0, 15).map((r) => (
                  <tr key={r.id}>
                    <td className="mono">{r.id}</td>
                    <td>{projects.find((p) => p.id === r.project_id)?.name ?? r.project_id}</td>
                    <td>
                      <span className="mono">{r.mode}</span>
                      <small>{r.target_id}</small>
                    </td>
                    <td>
                      <span
                        className={`status-chip ${
                          r.status === "completed"
                            ? "verified"
                            : r.status === "awaiting_approval"
                              ? "pending"
                              : r.status === "failed" || r.status === "timed_out"
                                ? "blocked"
                                : "neutral"
                        }`}
                      >
                        {r.status}
                      </span>
                    </td>
                    <td className="mono">{r.usage?.tokens ?? 0}</td>
                    <td>
                      <button
                        type="button"
                        className="secondary-control"
                        style={{ minHeight: 30, padding: "4px 10px", fontSize: 12 }}
                        onClick={() => onOpenRun(r.id)}
                      >
                        Inspect
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
}

// Typed API client for the Inorah AI Engineering Workbench (/api/workbench/*).

const API_BASE: string =
  import.meta.env.VITE_API_URL ?? import.meta.env.VITE_API_BASE ?? "";

export interface HardwareProfile {
  source: string;
  os: string;
  architecture: string;
  cpu_model: string;
  physical_cpus: number | null;
  logical_cpus: number | null;
  unified_memory_gb: number | null;
  accelerator: string;
  cuda_available: boolean;
  runtimes: Record<string, string>;
  unavailable_counters: string[];
}

export interface ExecutionTarget {
  id: string;
  name: string;
  kind: string;
  endpoint: string;
  model_id: string;
  capabilities: Record<string, boolean>;
  status: string;
  metadata: Record<string, unknown>;
}

export interface WorkflowVersion {
  id: string;
  project_id: string;
  version_num: number;
  label: string;
  prompt_template: string;
  system_instructions: string;
  fixture_config: Record<string, unknown>;
  tool_policy: Record<string, unknown>;
  budgets: Record<string, number>;
  created_by: string;
  created_at: string;
}

export interface WorkbenchProject {
  id: string;
  name: string;
  kind: string;
  description: string;
  objective: string;
  active_workflow_version_id: string | null;
  default_target_id: string;
  permissions: Record<string, unknown>;
  created_at: string;
  updated_at: string;
  run_count?: number;
  last_run?: { id: string; status: string; created_at: string } | null;
  workflow_versions?: WorkflowVersion[];
}

export interface WorkbenchRun {
  id: string;
  project_id: string;
  workflow_version_id: string;
  target_id: string;
  mode: string;
  status: string;
  actor: string;
  scopes: string[];
  seed: number;
  idempotency_key: string | null;
  budgets: Record<string, number>;
  usage: Record<string, number>;
  metrics: Record<string, unknown>;
  input: Record<string, unknown>;
  baseline_run_id: string | null;
  error_message: string | null;
  started_at: string | null;
  finished_at: string | null;
  created_at: string;
}

export interface RunEvent {
  run_id: string;
  seq: number;
  event_type: string;
  stage: string;
  payload: Record<string, unknown>;
  created_at: string;
}

export interface RunArtifact {
  id: string;
  run_id: string;
  artifact_type: string;
  title: string;
  content_type: string;
  data: Record<string, unknown>;
  sha256: string;
  created_at: string;
}

export interface RunApproval {
  id: string;
  run_id: string;
  action_type: string;
  target_queue: string;
  proposed_payload: Record<string, unknown>;
  payload_sha256: string;
  status: string;
  required_scope: string;
  decided_by: string | null;
  decision_note: string | null;
  executed_result: Record<string, unknown> | null;
  created_at: string;
  decided_at: string | null;
}

export interface AudioCue {
  id: string;
  label: string;
  start_ms: number;
  duration_ms: number;
  mood: string;
  tempo_bpm: number;
  prompt: string;
  linked_event_stage?: string | null;
  linked_frame_id?: string | null;
  source_type?: string;
  seed?: number;
  version?: number;
  muted?: boolean;
}

export interface AudioJob {
  id: string;
  run_id: string;
  status: string;
  provider_mode: string;
  cue_sheet: {
    run_id: string;
    title: string;
    total_duration_ms: number;
    provider_mode: string;
    cues: AudioCue[];
  };
  wav_base64: string | null;
  waveform: number[];
  provenance: Record<string, unknown>;
  error_message: string | null;
  created_at: string;
  updated_at: string;
}

export interface RunDossier {
  run: WorkbenchRun;
  project: { id: string; name: string; kind: string; objective: string };
  workflow_version: WorkflowVersion | null;
  target: ExecutionTarget | null;
  events: RunEvent[];
  artifacts: RunArtifact[];
  approvals: RunApproval[];
  audio_jobs: AudioJob[];
}

export interface BenchmarkReport {
  id: string;
  project_id: string | null;
  run_id: string | null;
  label: string;
  target_id: string;
  source: string;
  hardware: Record<string, unknown>;
  workload: Record<string, unknown>;
  metrics: Record<string, unknown>;
  notes: string;
  created_at: string;
}

async function wbFetch<T>(method: "GET" | "POST", path: string, body?: unknown): Promise<T> {
  const headers: Record<string, string> = {};
  if (body !== undefined) headers["Content-Type"] = "application/json";
  const res = await fetch(`${API_BASE}${path}`, {
    method,
    headers,
    body: body !== undefined ? JSON.stringify(body) : undefined,
  });
  if (!res.ok) {
    let msg = `${res.status} ${res.statusText}`;
    try {
      const j = (await res.json()) as { detail?: { message?: string } | string };
      if (typeof j.detail === "string") msg = j.detail;
      else if (j.detail?.message) msg = j.detail.message;
    } catch {
      // keep status text
    }
    throw new Error(msg);
  }
  return (await res.json()) as T;
}

export const wbListProjects = () =>
  wbFetch<{
    projects: WorkbenchProject[];
    targets: ExecutionTarget[];
    hardware: HardwareProfile;
    schema_version: number;
  }>("GET", "/api/workbench/projects");

export const wbGetProject = (projectId: string) =>
  wbFetch<{ project: WorkbenchProject; runs: WorkbenchRun[] }>(
    "GET",
    `/api/workbench/projects/${encodeURIComponent(projectId)}`,
  );

export const wbCreateProject = (payload: {
  name: string;
  kind: string;
  objective: string;
  description?: string;
  default_target_id?: string;
}) => wbFetch<{ project: WorkbenchProject }>("POST", "/api/workbench/projects", payload);

export const wbCreateWorkflowVersion = (
  projectId: string,
  payload: {
    label: string;
    prompt_template: string;
    system_instructions?: string;
    activate?: boolean;
  },
) =>
  wbFetch<{ workflow_version: WorkflowVersion }>(
    "POST",
    `/api/workbench/projects/${encodeURIComponent(projectId)}/workflows`,
    payload,
  );

export const wbDiffWorkflows = (fromId: string, toId: string) =>
  wbFetch<{
    from_version: { id: string; version_num: number; label: string };
    to_version: { id: string; version_num: number; label: string };
    prompt_diff: string[];
    system_diff: string[];
    budgets_changed: boolean;
    fixture_changed: boolean;
  }>(
    "GET",
    `/api/workbench/workflows/diff?from_id=${encodeURIComponent(fromId)}&to_id=${encodeURIComponent(toId)}`,
  );

export const wbStartRun = (payload: {
  project_id: string;
  workflow_version_id?: string;
  target_id?: string;
  mode?: string;
  seed?: number;
  input_overrides?: Record<string, unknown>;
  allow_fallback_to_fixture?: boolean;
}) => wbFetch<RunDossier>("POST", "/api/workbench/runs", payload);

export const wbGetRun = (runId: string) =>
  wbFetch<RunDossier>("GET", `/api/workbench/runs/${encodeURIComponent(runId)}`);

export const wbListRuns = (projectId?: string) =>
  wbFetch<{ runs: WorkbenchRun[] }>(
    "GET",
    projectId
      ? `/api/workbench/runs?project_id=${encodeURIComponent(projectId)}`
      : "/api/workbench/runs",
  );

export const wbCancelRun = (runId: string) =>
  wbFetch<{ run: WorkbenchRun }>("POST", `/api/workbench/runs/${encodeURIComponent(runId)}/cancel`, {
    actor: "operator",
  });

export const wbReplayRun = (
  runId: string,
  payload: { mode?: string; workflow_version_id?: string; target_id?: string } = {},
) => wbFetch<RunDossier>("POST", `/api/workbench/runs/${encodeURIComponent(runId)}/replay`, payload);

export const wbCompareRuns = (baselineId: string, candidateId: string) =>
  wbFetch<{
    baseline_run: Record<string, unknown>;
    candidate_run: Record<string, unknown>;
    same_seed: boolean;
    same_inputs: boolean;
    deltas: Record<string, { baseline: unknown; candidate: unknown; delta: number | null; pct_change: number | null }>;
  }>(
    "GET",
    `/api/workbench/runs/compare/${encodeURIComponent(baselineId)}/${encodeURIComponent(candidateId)}`,
  );

export const wbDecideApproval = (
  runId: string,
  approvalId: string,
  payload: {
    approve: boolean;
    expected_payload_sha256: string;
    actor?: string;
    decision_note?: string;
  },
) =>
  wbFetch<{ approval: RunApproval; run: WorkbenchRun; idempotent_replay: boolean }>(
    "POST",
    `/api/workbench/runs/${encodeURIComponent(runId)}/approvals/${encodeURIComponent(approvalId)}`,
    payload,
  );

export interface RunChatCommitted {
  run_id: string;
  question: string;
  answer: string;
  citations: { type: string; frame_id?: string; timestamp_ms?: number; label: string }[];
  latency_ms: number;
  eos_to_first_audio_ms: number | null;
  audio_wav_base64: string | null;
  voice_runtime: string;
}

export async function wbStreamRunChat(
  runId: string,
  payload: { question: string; synthesize_audio?: boolean; selected_frame_id?: string | null },
  onDelta: (text: string) => void,
  onCommitted: (res: RunChatCommitted) => void,
  signal?: AbortSignal,
): Promise<void> {
  const res = await fetch(`${API_BASE}/api/workbench/runs/${encodeURIComponent(runId)}/chat/stream`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
    signal,
  });
  if (!res.ok || !res.body) {
    throw new Error(`Chat stream failed (${res.status})`);
  }
  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buf = "";
  let currentEvent = "delta";
  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buf += decoder.decode(value, { stream: true });
    const lines = buf.split("\n");
    buf = lines.pop() ?? "";
    for (const line of lines) {
      if (line.startsWith("event:")) {
        currentEvent = line.slice(6).trim();
      } else if (line.startsWith("data:")) {
        const raw = line.slice(5).trim();
        if (!raw) continue;
        const parsed = JSON.parse(raw);
        if (currentEvent === "delta") {
          onDelta(parsed.text || "");
        } else if (currentEvent === "committed") {
          onCommitted(parsed as RunChatCommitted);
        }
      }
    }
  }
}

export const wbUpdateAudio = (
  runId: string,
  payload: {
    cues?: AudioCue[];
    requested_provider?: string;
    authorized_audio_base64?: string | null;
  },
) =>
  wbFetch<{ audio_job: AudioJob }>(
    "POST",
    `/api/workbench/runs/${encodeURIComponent(runId)}/audio`,
    payload,
  );

export const wbListBenchmarks = () =>
  wbFetch<{
    hardware: HardwareProfile;
    targets: ExecutionTarget[];
    reports: BenchmarkReport[];
  }>("GET", "/api/workbench/benchmarks");

export const wbRunBenchmark = (payload: {
  label: string;
  target_id?: string;
  mode: "baseline" | "optimized";
  iterations?: number;
  concurrency?: number;
  seed?: number;
}) => wbFetch<{ report: BenchmarkReport }>("POST", "/api/workbench/benchmarks/run", payload);

export const wbImportBenchmark = (payload: Record<string, unknown>) =>
  wbFetch<{ report: BenchmarkReport }>("POST", "/api/workbench/benchmarks/import", payload);

export const wbBenchmarkExportUrl = (fmt: "csv" | "json") =>
  `${API_BASE}/api/workbench/benchmarks/export.${fmt}`;

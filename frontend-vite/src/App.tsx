import { useCallback, useEffect, useState } from "react";
import {
  Activity,
  Cpu,
  FolderKanban,
  Moon,
  Sun,
} from "lucide-react";
import { ProjectsView } from "./components/ProjectsView";
import { RunReviewView } from "./components/RunReviewView";
import { BenchmarksView } from "./components/BenchmarksView";
import {
  wbCreateProject,
  wbGetRun,
  wbListProjects,
  wbListRuns,
  wbStartRun,
  type ExecutionTarget,
  type HardwareProfile,
  type RunDossier,
  type WorkbenchProject,
  type WorkbenchRun,
} from "./workbenchApi";

type NavTab = "projects" | "run" | "benchmarks";

export function App() {
  const [tab, setTab] = useState<NavTab>("projects");
  const [dark, setDark] = useState(false);
  const [projects, setProjects] = useState<WorkbenchProject[]>([]);
  const [targets, setTargets] = useState<ExecutionTarget[]>([]);
  const [hardware, setHardware] = useState<HardwareProfile | null>(null);
  const [runs, setRuns] = useState<WorkbenchRun[]>([]);
  const [activeDossier, setActiveDossier] = useState<RunDossier | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [online, setOnline] = useState<boolean | null>(null);

  useEffect(() => {
    document.documentElement.classList.toggle("dark", dark);
  }, [dark]);

  const loadOverview = useCallback(async () => {
    try {
      const [projRes, runRes] = await Promise.all([wbListProjects(), wbListRuns()]);
      setProjects(projRes.projects);
      setTargets(projRes.targets);
      setHardware(projRes.hardware);
      setRuns(runRes.runs);
      setOnline(true);
      setError(null);
    } catch (err) {
      setOnline(false);
      setError(err instanceof Error ? err.message : "Failed to connect to Inorah API.");
    }
  }, []);

  useEffect(() => {
    loadOverview();
  }, [loadOverview]);

  const handleOpenRun = async (runId: string) => {
    setBusy(true);
    setError(null);
    try {
      const d = await wbGetRun(runId);
      setActiveDossier(d);
      setTab("run");
      await loadOverview();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  };

  const handleLaunchRun = async (opts: {
    projectId: string;
    targetId: string;
    mode: "optimized" | "baseline";
    dropFrameId?: string;
    allowFallback?: boolean;
  }) => {
    setBusy(true);
    setError(null);
    try {
      const dossier = await wbStartRun({
        project_id: opts.projectId,
        target_id: opts.targetId,
        mode: opts.mode,
        input_overrides: opts.dropFrameId ? { drop_frame_id: opts.dropFrameId } : undefined,
        allow_fallback_to_fixture: opts.allowFallback,
      });
      setActiveDossier(dossier);
      setTab("run");
      await loadOverview();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  };

  const handleCreateProject = async (payload: {
    name: string;
    kind: string;
    objective: string;
    description: string;
  }) => {
    setBusy(true);
    setError(null);
    try {
      await wbCreateProject(payload);
      await loadOverview();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="app-shell">
      {/* Institutional Navy Sidebar */}
      <aside className="sidebar" aria-label="Inorah Workbench Navigation">
        <div className="sidebar-brand">
          <div className="sidebar-mark mono font-bold">IN</div>
          <div>
            <div className="sidebar-name">Inorah</div>
            <div className="sidebar-tag">AI Engineering Workbench</div>
          </div>
        </div>

        <div className="sidebar-section">Workbench</div>
        <nav className="sidebar-nav">
          <button
            type="button"
            className={`sidebar-item ${tab === "projects" ? "active" : ""}`}
            onClick={() => setTab("projects")}
          >
            <FolderKanban className="w-4 h-4" />
            <span>
              <span className="sidebar-item-label">Projects</span>
              <span className="sidebar-item-sub">Launch &amp; durable history</span>
            </span>
          </button>

          <button
            type="button"
            className={`sidebar-item ${tab === "run" ? "active" : ""}`}
            onClick={() => setTab("run")}
          >
            <Activity className="w-4 h-4" />
            <span>
              <span className="sidebar-item-label">Run &amp; Review</span>
              <span className="sidebar-item-sub">Evidence, voice, evals &amp; audio</span>
            </span>
          </button>

          <button
            type="button"
            className={`sidebar-item ${tab === "benchmarks" ? "active" : ""}`}
            onClick={() => setTab("benchmarks")}
          >
            <Cpu className="w-4 h-4" />
            <span>
              <span className="sidebar-item-label">Benchmarks</span>
              <span className="sidebar-item-sub">Hardware, targets &amp; profiles</span>
            </span>
          </button>
        </nav>

        <div className="sidebar-foot">
          <div className="sidebar-foot-card">
            <div className="sidebar-foot-title">Local Runtime</div>
            <div>{hardware ? `${hardware.cpu_model} · ${hardware.unified_memory_gb ?? "?"} GB` : "Detecting host…"}</div>
            <div>{projects.length} projects · {runs.length} runs</div>
          </div>
        </div>
      </aside>

      {/* Main Column */}
      <div className="app-main-col">
        <header className="topbar">
          <div className="topbar-row">
            <div className="mobile-brand">
              <div className="mobile-mark mono font-bold text-xs">IN</div>
              <strong className="topbar-brand">Inorah</strong>
            </div>

            <div className="breadcrumb">
              <span>Workbench</span>
              <span>/</span>
              <strong>
                {tab === "projects"
                  ? "Projects"
                  : tab === "run"
                    ? activeDossier?.run.id ?? "Run & Review"
                    : "Benchmarks"}
              </strong>
            </div>

            {/* Compact mobile switcher */}
            <div className="pack-segmented" role="group" aria-label="Mobile navigation">
              <button type="button" aria-pressed={tab === "projects"} onClick={() => setTab("projects")}>
                Projects
              </button>
              <button type="button" aria-pressed={tab === "run"} onClick={() => setTab("run")}>
                Run
              </button>
              <button type="button" aria-pressed={tab === "benchmarks"} onClick={() => setTab("benchmarks")}>
                Benchmarks
              </button>
            </div>

            <div className="flex items-center gap-2 ml-auto">
              <span className="health-pill">
                <span className={`health-dot ${online === false ? "off" : online === null ? "wait" : ""}`} />
                {online ? "API Online" : online === false ? "Offline" : "Connecting"}
              </span>
              <button
                type="button"
                className="utility-btn"
                aria-label="Toggle color theme"
                onClick={() => setDark((d) => !d)}
              >
                {dark ? <Sun className="w-4 h-4" /> : <Moon className="w-4 h-4" />}
              </button>
            </div>
          </div>
        </header>

        <main className="app-workspace">
          <div className="app-scroll">
            {tab === "projects" && (
              <ProjectsView
                projects={projects}
                targets={targets}
                hardware={hardware}
                runs={runs}
                busy={busy}
                error={error}
                onRefresh={loadOverview}
                onLaunchRun={handleLaunchRun}
                onOpenRun={handleOpenRun}
                onCreateProject={handleCreateProject}
              />
            )}

            {tab === "run" && (
              <RunReviewView
                dossier={activeDossier}
                allRuns={runs}
                onSelectRun={handleOpenRun}
                onDossierUpdated={(d) => {
                  setActiveDossier(d);
                  loadOverview();
                }}
              />
            )}

            {tab === "benchmarks" && <BenchmarksView />}
          </div>
        </main>
      </div>
    </div>
  );
}

export default App;

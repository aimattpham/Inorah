import { useEffect, useState } from "react";
import { Cpu, Download, Play, Upload } from "lucide-react";
import {
  wbBenchmarkExportUrl,
  wbImportBenchmark,
  wbListBenchmarks,
  wbRunBenchmark,
  type BenchmarkReport,
  type ExecutionTarget,
  type HardwareProfile,
} from "../workbenchApi";

const SAMPLE_IMPORT_JSON = JSON.stringify(
  {
    label: "External H100 vLLM FP8 Reference",
    target_id: "target-vllm-remote",
    hardware: { accelerator: "NVIDIA H100 80GB SXM" },
    workload: { name: "visual_inspection_multi_step_agent", mode: "fp8", concurrency: 4 },
    metrics: {
      cold_latency_ms: 42.0,
      p50_latency_ms: 14.2,
      p95_latency_ms: 21.8,
      ttft_p50_ms: 8.4,
      tokens_per_sec: 1420.0,
      peak_host_memory_kb: 4120.0,
      single_run_throughput_rps: 68.5,
      concurrent_throughput_rps: 245.0,
    },
    notes: "Imported external GPU benchmark for side-by-side comparison.",
  },
  null,
  2,
);

export function BenchmarksView() {
  const [hardware, setHardware] = useState<HardwareProfile | null>(null);
  const [targets, setTargets] = useState<ExecutionTarget[]>([]);
  const [reports, setReports] = useState<BenchmarkReport[]>([]);
  const [importText, setImportText] = useState(SAMPLE_IMPORT_JSON);
  const [showImport, setShowImport] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = async () => {
    try {
      const data = await wbListBenchmarks();
      setHardware(data.hardware);
      setTargets(data.targets);
      setReports(data.reports);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  };

  useEffect(() => {
    load();
  }, []);

  const handleRun = async (mode: "baseline" | "optimized") => {
    setBusy(true);
    setError(null);
    try {
      await wbRunBenchmark({
        label: `Local ${hardware?.cpu_model ?? "Host"} (${mode})`,
        mode,
        iterations: 16,
        concurrency: 4,
        seed: 42,
      });
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  };

  const handleImport = async () => {
    setBusy(true);
    setError(null);
    try {
      const parsed = JSON.parse(importText);
      await wbImportBenchmark(parsed);
      setShowImport(false);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="governance-workspace">
      <div className="workspace-header">
        <div>
          <span className="workspace-kicker">Inference Infrastructure &amp; Semiconductor Software</span>
          <h1 className="workspace-title">Benchmarks &amp; Runtime Profiler</h1>
          <p className="workspace-description">
            Measured local host telemetry, provider capability matrix, controlled baseline-vs-optimized runs (cold &amp; warm), and portable external accelerator report import/export.
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <a className="secondary-control" href={wbBenchmarkExportUrl("csv")} download>
            <Download className="w-4 h-4" />
            Export CSV
          </a>
          <a className="secondary-control" href={wbBenchmarkExportUrl("json")} download>
            <Download className="w-4 h-4" />
            Export JSON
          </a>
        </div>
      </div>

      {error && <div className="inline-error">{error}</div>}

      {/* Local Hardware Metadata */}
      {hardware && (
        <div className="kpi-strip">
          <div className="kpi">
            <div className="kpi-label">Local Device (Measured)</div>
            <div className="kpi-value" style={{ fontSize: 19 }}>{hardware.cpu_model}</div>
            <div className="kpi-sub">{hardware.os} · {hardware.architecture}</div>
          </div>
          <div className="kpi kpi-green">
            <div className="kpi-label">Unified Memory</div>
            <div className="kpi-value">{hardware.unified_memory_gb ?? "?"} GB</div>
            <div className="kpi-sub">{hardware.physical_cpus ?? "?"}P / {hardware.logical_cpus ?? "?"}L CPUs</div>
          </div>
          <div className="kpi kpi-amber">
            <div className="kpi-label">Local Runtimes</div>
            <div className="kpi-value" style={{ fontSize: 16 }}>
              Ollama: {hardware.runtimes.ollama_local}
            </div>
            <div className="kpi-sub">vLLM: {hardware.runtimes.vllm_remote}</div>
          </div>
          <div className="kpi kpi-navy">
            <div className="kpi-label">Unavailable Counters</div>
            <div className="kpi-value">{hardware.unavailable_counters.length}</div>
            <div className="kpi-sub">Explicitly labeled (never fabricated)</div>
          </div>
        </div>
      )}

      {/* Target Capability Matrix */}
      <section className="workspace-card">
        <div className="panel-heading">
          <div className="icon-heading">
            <Cpu className="w-5 h-5" />
            <h2>Execution Target Capability Matrix</h2>
          </div>
          <div className="flex flex-wrap gap-2">
            <button type="button" className="secondary-control" disabled={busy} onClick={() => handleRun("baseline")}>
              <Play className="w-4 h-4" />
              Profile Baseline
            </button>
            <button type="button" className="primary-control" disabled={busy} onClick={() => handleRun("optimized")}>
              <Play className="w-4 h-4" />
              Profile Optimized
            </button>
            <button type="button" className="secondary-control" onClick={() => setShowImport((v) => !v)}>
              <Upload className="w-4 h-4" />
              Import Report
            </button>
          </div>
        </div>

        <div className="table-scroll">
          <table className="data-table">
            <thead>
              <tr>
                <th>Target</th>
                <th>Status</th>
                <th>Text</th>
                <th>Image</th>
                <th>Speech</th>
                <th>Audio</th>
                <th>Live Sound</th>
              </tr>
            </thead>
            <tbody>
              {targets.map((t) => (
                <tr key={t.id}>
                  <td>
                    <strong>{t.name}</strong>
                    <small className="mono">{t.model_id}</small>
                  </td>
                  <td>
                    <span className={`status-chip ${t.status === "ready" ? "verified" : t.status === "configured" ? "pending" : "blocked"}`}>
                      {t.status}
                    </span>
                  </td>
                  <td>{t.capabilities.text ? "Yes" : "No"}</td>
                  <td>{t.capabilities.image ? "Yes" : "No"}</td>
                  <td>{t.capabilities.speech ? "Yes" : "No"}</td>
                  <td>{t.capabilities.audio ? "Yes" : "No"}</td>
                  <td>{t.capabilities.live_sound_gen ? "Yes" : "Unconfigured"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      {showImport && (
        <section className="workspace-card">
          <div className="panel-heading">
            <h2>Import External Accelerator Benchmark Report (JSON)</h2>
          </div>
          <textarea
            className="field mono"
            rows={10}
            value={importText}
            onChange={(e) => setImportText(e.target.value)}
          />
          <div className="flex gap-2 mt-3">
            <button type="button" className="primary-control" disabled={busy} onClick={handleImport}>
              Validate &amp; Import
            </button>
            <button type="button" className="secondary-control" onClick={() => setShowImport(false)}>
              Cancel
            </button>
          </div>
        </section>
      )}

      {/* Benchmark Comparison Table */}
      <section className="workspace-card">
        <div className="panel-heading">
          <h2>Measured &amp; Imported Benchmark Reports ({reports.length})</h2>
        </div>

        {reports.length === 0 ? (
          <div className="empty-state">
            <h2>No benchmark reports yet</h2>
            <p>Click Profile Baseline and Profile Optimized above to compare cold/warm latency, memory, and throughput.</p>
          </div>
        ) : (
          <div className="table-scroll">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Label</th>
                  <th>Source</th>
                  <th>Cold (ms)</th>
                  <th>p50 / p95 (ms)</th>
                  <th>TTFT p50</th>
                  <th>Tokens/sec</th>
                  <th>Peak Mem (KB)</th>
                  <th>1 vs Conc RPS</th>
                </tr>
              </thead>
              <tbody>
                {reports.map((r) => {
                  const m = r.metrics || {};
                  return (
                    <tr key={r.id}>
                      <td>
                        <strong>{r.label}</strong>
                        <small className="mono">{r.target_id}</small>
                      </td>
                      <td>
                        <span className={`status-chip ${r.source === "measured" ? "verified" : "pending"}`}>
                          {r.source}
                        </span>
                      </td>
                      <td className="mono">{String(m.cold_latency_ms ?? "—")}</td>
                      <td className="mono">
                        {String(m.p50_latency_ms ?? "—")} / {String(m.p95_latency_ms ?? "—")}
                      </td>
                      <td className="mono">{String(m.ttft_p50_ms ?? "—")}</td>
                      <td className="mono">{String(m.tokens_per_sec ?? "—")}</td>
                      <td className="mono">{String(m.peak_host_memory_kb ?? "—")}</td>
                      <td className="mono">
                        {String(m.single_run_throughput_rps ?? "—")} / {String(m.concurrent_throughput_rps ?? "—")}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
}

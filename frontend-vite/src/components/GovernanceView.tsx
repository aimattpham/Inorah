import { useCallback, useEffect, useRef, useState } from "react";
import { ShieldCheck, ShieldAlert, RefreshCw, ExternalLink, Search, BarChart3, Wrench, Database, Link2, Gauge } from "lucide-react";
import { getAudit, getEvals, getTools, getTrace, verifyAudit, type AuditEntry, type AuditVerifyResponse, type EvalRunSummary, type ToolsResponse, type TraceDetail } from "../api";
import { TraceWaterfall } from "./TraceWaterfall";

interface GovernanceViewProps {
  onVerifyChanged: (result: AuditVerifyResponse) => void;
  onTraceSelect?: (traceId: string) => void;
}

type LedgerEntry = AuditEntry & { trace_id?: string | null; details?: Record<string, unknown>; input_preview?: string };
const displayDate = (s?: string) => s ? new Date(s).toLocaleString() : "—";
const metric = (n: number | null | undefined) => n == null ? "—" : n.toFixed(3);
function decisionClass(s: string) {
  if (["acted", "allowed", "allow", "approved"].includes(s)) return "verified";
  if (["denied", "deny", "refused", "blocked", "no_evidence"].includes(s)) return "blocked";
  if (s === "awaiting_approval") return "pending";
  return "neutral";
}

export function GovernanceView({ onVerifyChanged, onTraceSelect }: GovernanceViewProps) {
  const [entries, setEntries] = useState<LedgerEntry[]>([]);
  const [total, setTotal] = useState(0);
  const [verify, setVerify] = useState<AuditVerifyResponse | null>(null);
  const [tools, setTools] = useState<ToolsResponse | null>(null);
  const [runs, setRuns] = useState<EvalRunSummary[]>([]);
  const [loading, setLoading] = useState(false);
  const [verifying, setVerifying] = useState(false);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [query, setQuery] = useState("");
  const [decision, setDecision] = useState("");
  const [traceId, setTraceId] = useState<string | null>(null);
  const [trace, setTrace] = useState<TraceDetail | null>(null);
  const [traceLoading, setTraceLoading] = useState(false);
  const [traceError, setTraceError] = useState<string | null>(null);
  const traceRequest = useRef(0);
  const verifyCallback = useRef(onVerifyChanged);
  verifyCallback.current = onVerifyChanged;
  const load = useCallback(async () => {
    setLoading(true);
    const results = await Promise.allSettled([getAudit(500), getTools(), getEvals()]);
    const [auditResult, toolsResult, evalResult] = results;
    const nextErrors: Record<string, string> = {};
    const fail = (key: string, reason: unknown) => { nextErrors[key] = reason instanceof Error ? reason.message : String(reason); };
    if (auditResult.status === "fulfilled") {
      setEntries(auditResult.value.data.entries);
      setTotal(auditResult.value.data.total);
    } else fail("ledger", auditResult.reason);
    if (toolsResult.status === "fulfilled") setTools(toolsResult.value.data);
    else fail("tools", toolsResult.reason);
    if (evalResult.status === "fulfilled") setRuns(evalResult.value.data.runs);
    else fail("evals", evalResult.reason);
    setErrors(old => ({ ...nextErrors, ...(old.verify ? { verify: old.verify } : {}) }));
    setLoading(false);
  }, []);
  const runVerify = useCallback(async () => {
    setVerifying(true);
    try {
      const r = await verifyAudit();
      setVerify(r.data);
      verifyCallback.current(r.data);
      setErrors(old => { const next = { ...old }; delete next.verify; return next; });
    } catch (e) {
      setVerify(null);
      setErrors(old => ({ ...old, verify: e instanceof Error ? e.message : String(e) }));
    } finally { setVerifying(false); }
  }, []);
  useEffect(() => { void load(); void runVerify(); }, [load, runVerify]);

  const selectTrace = async (id: string) => {
    const current = ++traceRequest.current;
    setTraceId(id); setTrace(null); setTraceError(null); setTraceLoading(true);
    onTraceSelect?.(id);
    try {
      const r = await getTrace(id);
      if (current === traceRequest.current) setTrace(r.data);
    } catch (e) {
      if (current === traceRequest.current) setTraceError(e instanceof Error ? e.message : String(e));
    } finally { if (current === traceRequest.current) setTraceLoading(false); }
  };
  const filtered = entries.filter(e => (!decision || e.decision === decision) && (!query.trim() ||
    [e.timestamp, e.actor, e.agent, e.event_type, e.tool, e.decision, e.trace_id].join(" ").toLowerCase().includes(query.trim().toLowerCase())));
  const error = (key: string) => errors[key] ? <p className="inline-error" role="alert">{errors[key]}</p> : null;
  const apiBase = (import.meta.env.VITE_API_URL ?? import.meta.env.VITE_API_BASE ?? "").replace(/\/$/, "");

  return <div className="governance-workspace">
    <header className="workspace-header">
      <div><p className="workspace-kicker">Workspace / Compliance &amp; Audit</p><h1 className="workspace-title">Compliance &amp; audit</h1>
      <p className="workspace-description">Inspect governed actions, policy controls and evaluation results.</p></div>
      <button className="secondary-control" type="button" disabled={loading} onClick={() => void load()}><RefreshCw size={15} />{loading ? "Refreshing…" : "Refresh data"}</button>
    </header>
    <div className="kpi-strip" aria-label="Governance summary">
      <div className="kpi kpi-navy"><div className="kpi-top"><span className="kpi-label">Ledger entries</span><span className="kpi-icon"><Database size={15} /></span></div><div className="kpi-value">{total.toLocaleString()}</div><div className="kpi-sub">{entries.length} loaded for review</div></div>
      <div className="kpi kpi-green"><div className="kpi-top"><span className="kpi-label">Chain integrity</span><span className="kpi-icon"><Link2 size={15} /></span></div><div className="kpi-value">{verify ? (verify.valid ? "Verified" : "Failed") : "—"}</div><div className="kpi-sub">{verify ? <span className={verify.valid ? "ok" : "bad"}>{(verify.entries ?? verify.checked ?? 0).toLocaleString()} entries checked</span> : "Awaiting verification"}</div></div>
      <div className="kpi kpi-blue"><div className="kpi-top"><span className="kpi-label">Registered tools</span><span className="kpi-icon"><Wrench size={15} /></span></div><div className="kpi-value">{tools ? tools.tools.length : "—"}</div><div className="kpi-sub">{tools ? `${tools.tools.filter(t => t.mutating).length} mutating · scoped by allowlist` : "Loading policies"}</div></div>
      <div className="kpi kpi-amber"><div className="kpi-top"><span className="kpi-label">Evaluation gates</span><span className="kpi-icon"><Gauge size={15} /></span></div><div className="kpi-value">{runs.length ? `${runs.filter(r => r.gate_pass).length}/${runs.length}` : "—"}</div><div className="kpi-sub">{runs.length ? "saved runs passing" : "No saved runs"}</div></div>
    </div>
    <section className="workspace-card governance-panel">
      <div className="panel-heading"><div><p className="workspace-kicker">Integrity</p><h2>SHA-256 audit ledger</h2></div>
        <button className="primary-control" type="button" disabled={verifying} onClick={() => void runVerify()}><ShieldCheck size={15} />{verifying ? "Verifying…" : "Verify SHA-256 audit chain"}</button>
      </div>
      {verify && <div className={`integrity-banner ${verify.valid ? "verified" : "blocked"}`}>
        {verify.valid ? <ShieldCheck size={18} /> : <ShieldAlert size={18} />}
        <div><strong>{verify.valid ? "Chain integrity verified" : "Chain integrity failed"}</strong>
        <p>{verify.valid ? `${verify.entries ?? verify.checked ?? 0} entries verified against the recorded hash chain.` : verify.reason ?? "The server detected a broken link."}</p></div>
      </div>}
      {error("verify")}{error("ledger")}
      <div className="filter-row">
        <label className="search-field"><Search size={15} /><input value={query} onChange={e => setQuery(e.target.value)} placeholder="Search actor, action or trace" aria-label="Search audit entries" /></label>
        <select value={decision} onChange={e => setDecision(e.target.value)} aria-label="Filter audit decision">
          <option value="">All decisions</option>
          {[...new Set(entries.map(e => e.decision))].sort().map(d => <option value={d} key={d}>{d}</option>)}
        </select>
      </div>
      <p className="muted-note">Showing {filtered.length} of {entries.length} loaded entries · {total} total in ledger</p>
      <div className="table-scroll"><table className="data-table"><thead><tr><th>Timestamp</th><th>Actor</th><th>Action</th><th>Decision</th><th>Trace</th></tr></thead>
        <tbody>{filtered.length ? filtered.map((e, i) => <tr key={e.entry_hash ?? e.seq ?? i}>
          <td>{displayDate(e.timestamp)}</td><td>{e.actor}<small>{e.agent}</small></td>
          <td>{e.event_type}<small>{e.tool ?? ""}</small></td>
          <td><span className={`status-chip ${decisionClass(e.decision)}`}>{e.decision}</span></td>
          <td>{e.trace_id ? <button className="text-control mono" type="button" onClick={() => void selectTrace(e.trace_id!)} title={e.trace_id}>View trace</button> : "—"}</td>
        </tr>) : <tr><td colSpan={5}>{loading ? "Loading ledger…" : "No matching audit entries."}</td></tr>}</tbody>
      </table></div>
      {traceId && <div className="trace-inspector">
        <div className="panel-heading"><h3>Trace waterfall</h3><button className="secondary-control" type="button" onClick={() => { ++traceRequest.current; setTraceId(null); setTrace(null); setTraceLoading(false); }}>Close</button></div>
        <p className="hash-value">{traceId}</p>
        {traceLoading ? <p role="status">Loading trace…</p> : traceError ? <p role="alert" className="inline-error">Trace unavailable. It may have expired. {traceError}</p> : trace && <TraceWaterfall trace={trace} />}
      </div>}
    </section>
    <section className="workspace-card governance-panel">
      <div className="panel-heading"><div className="icon-heading"><Wrench size={17} /><h2>Scoped tool policies</h2></div></div>
      {error("tools")}
      {tools ? <div className="policy-grid">
        <div><h3>Registered tools</h3>{tools.tools.map(t => <div className="policy-item" key={t.name}>
          <div><strong className="mono">{t.name}</strong> <span className={`status-chip ${t.mutating ? "pending" : "neutral"}`}>{t.mutating ? "Mutating" : "Read-only"}</span></div>
          <p>{t.description}</p></div>)}</div>
        <div><h3>Agent allowlists</h3>{Object.entries(tools.policies).map(([name, list]) => <div className="policy-item" key={name}><strong className="mono">{name}</strong>
          <div className="chip-list">{list.length ? list.map(t => <span className="status-chip neutral mono" key={t}>{t}</span>) : <span className="muted-note">No tools</span>}</div></div>)}</div>
      </div> : !errors.tools && <p className="muted-note">Loading tool policies…</p>}
    </section>
    <section className="workspace-card governance-panel">
      <div className="panel-heading"><div className="icon-heading"><BarChart3 size={17} /><h2>Evaluation gates</h2></div>
        <a className="secondary-control" href={`${apiBase}/evals/dashboard`} target="_blank" rel="noreferrer">Open dashboard <ExternalLink size={14} /></a></div>
      {error("evals")}
      <div className="table-scroll"><table className="data-table"><thead><tr><th>Run</th><th>Provider</th><th>Recall@5</th><th>MRR</th><th>Faithfulness</th><th>Latency</th><th>Gate</th></tr></thead>
        <tbody>{runs.length ? runs.map(r => <tr key={r.run_id}><td className="mono">{r.run_id}</td><td>{r.provider ?? "—"}</td>
          <td>{metric(r["recall@5"])}</td><td>{metric(r.mrr)}</td><td>{metric(r.judge_faithfulness ?? r.faithfulness_keywords)}</td>
          <td>{r.avg_latency_ms == null ? "—" : `${Math.round(r.avg_latency_ms)} ms`}</td><td><span className={`status-chip ${r.gate_pass ? "verified" : "blocked"}`}>{r.gate_pass ? "Pass" : "Fail"}</span></td>
        </tr>) : <tr><td colSpan={7}>{loading ? "Loading runs…" : "No saved evaluation runs. Run python -m evals.run --save to publish a run."}</td></tr>}</tbody>
      </table></div>
    </section>
  </div>;
}

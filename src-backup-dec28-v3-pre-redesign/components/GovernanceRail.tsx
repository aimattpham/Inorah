import { Activity, Cpu, ShieldCheck, ShieldAlert, RefreshCw, Layers } from "lucide-react";
import type { AuditVerifyResponse, PackSummary, RoutingResponse, TraceDetail, UsageResponse } from "../api";
import { TraceWaterfall } from "./TraceWaterfall";

interface GovernanceRailProps {
  trace: TraceDetail | null;
  lastTraceId: string | null;
  lastCacheStatus: string | null;
  traceLoading: boolean;
  routing: RoutingResponse | null;
  usage: UsageResponse | null;
  auditVerify: AuditVerifyResponse | null;
  verifying: boolean;
  onVerifyAudit: () => void;
  onRefreshTelemetry: () => void;
  activePack?: PackSummary | null;
}

export function GovernanceRail({ trace, lastTraceId, lastCacheStatus, traceLoading, routing, usage, auditVerify, verifying, onVerifyAudit, onRefreshTelemetry, activePack }: GovernanceRailProps) {
  const budget = routing?.token_budget ?? 0;
  const used = routing?.tokens_used ?? 0;
  const percent = budget > 0 ? Math.min(100, Math.max(0, used / budget * 100)) : 0;
  const lastProvider = trace?.spans?.find(span => span.name === "router.generate" && typeof span.output?.provider === "string")?.output?.provider;
  return <aside aria-label="Governance telemetry" className="governance-rail">
    <div className="rail-heading">
      <div><p className="workspace-kicker">Live telemetry</p><h2>Governance rail</h2></div>
      <button type="button" className="icon-control" onClick={onRefreshTelemetry} aria-label="Refresh governance telemetry" title="Refresh telemetry"><RefreshCw size={15} /></button>
    </div>
    <section className="rail-card">
      <div className="rail-card-title"><Layers size={16} /><h3>Active context</h3></div>
      <div className="rail-pair"><span>Industry pack</span><strong>{activePack?.title ?? "Unavailable"}</strong></div>
      <div className="rail-pair"><span>Citation threshold</span><strong>{activePack ? activePack.min_cosine.toFixed(2) : "—"}</strong></div>
      <div className="rail-pair"><span>Latest trace</span><strong className="mono break-anywhere">{lastTraceId ?? "None yet"}</strong></div>
    </section>
    <section className="rail-card">
      <div className="rail-card-title">{auditVerify?.valid === false ? <ShieldAlert size={16} /> : <ShieldCheck size={16} />}<h3>Audit integrity</h3></div>
      <div className={`integrity-banner ${auditVerify ? auditVerify.valid ? "verified" : "blocked" : "neutral"}`}>
        {auditVerify ? auditVerify.valid ? "SHA-256 chain verified" : "Chain verification failed" : "Not verified yet"}
      </div>
      <div className="rail-pair"><span>Entries checked</span><strong>{auditVerify?.checked ?? auditVerify?.entries ?? "—"}</strong></div>
      {auditVerify?.head_hash && <div className="hash-value" title={auditVerify.head_hash}>Head {auditVerify.head_hash}</div>}
      {auditVerify?.reason && !auditVerify.valid && <p className="status-danger">{auditVerify.reason}</p>}
      <button type="button" className="secondary-control full-control" onClick={onVerifyAudit} disabled={verifying}><ShieldCheck size={14} />{verifying ? "Verifying…" : "Verify SHA-256 chain"}</button>
    </section>
    <section className="rail-card">
      <div className="rail-card-title"><Cpu size={16} /><h3>Model router &amp; budget</h3></div>
      {typeof lastProvider === "string" && <div className="rail-pair"><span>Last routed provider</span><strong>{lastProvider}</strong></div>}
      {routing?.chain?.length ? <div className="provider-list">
        {routing.chain.map((name, index) => {
          const health = routing.health?.[name] as (RoutingResponse["health"][string] & { cooldown_seconds_remaining?: number }) | undefined;
          const remaining = health?.cooldown_seconds_remaining ?? 0;
          const cooling = remaining > 0 || health?.in_cooldown;
          return <div className="provider-row" key={`${name}-${index}`}>
            <div><strong>{name}</strong><small>{index === 0 ? "Primary" : `Fallback ${index}`}</small></div>
            <span className={cooling ? "status-warning" : "status-neutral"}>{cooling ? `Cooldown${remaining ? ` · ${Math.ceil(remaining)}s` : ""}` : "No cooldown"}</span>
            {usage?.providers?.[name] && <small className="provider-usage">{usage.providers[name].total_tokens.toLocaleString()} tokens used</small>}
          </div>;
        })}
      </div> : <p className="muted-note">Router state unavailable.</p>}
      <div className="budget-label"><span>Process token usage</span><strong>{used.toLocaleString()}{budget > 0 ? ` / ${budget.toLocaleString()}` : " · no limit"}</strong></div>
      {budget > 0 && <div className="budget-track" role="progressbar" aria-label="Token budget used" aria-valuenow={Math.round(percent)} aria-valuemin={0} aria-valuemax={100}><span className={percent > 85 ? "high" : ""} style={{ width: `${percent}%` }} /></div>}
      {routing && <p className="muted-note">Configured chain · base cooldown {routing.cooldown_seconds}s. Actual provider appears in the request trace.</p>}
    </section>
    <section className="rail-card">
      <div className="rail-card-title"><Activity size={16} /><h3>Trace waterfall</h3></div>
      {lastCacheStatus && <span className={`status-chip ${lastCacheStatus === "HIT" ? "verified" : "neutral"}`}>Cache {lastCacheStatus}</span>}
      {lastTraceId && <p className="hash-value" title={lastTraceId}>{lastTraceId}</p>}
      {traceLoading ? <p className="muted-note" role="status">Loading trace…</p> : trace ? <>
        <div className="rail-pair"><span>Duration</span><strong>{Math.round(trace.duration_ms)} ms</strong></div>
        <TraceWaterfall trace={trace} />
      </> : <p className="muted-note">{lastTraceId ? "Trace unavailable or no longer retained." : "Run a request to inspect retrieval, provider and agent spans."}</p>}
    </section>
  </aside>;
}

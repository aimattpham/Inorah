import { useState } from "react";
import type { FormEvent } from "react";
import { AlertTriangle, CheckCircle2, FileText, GitBranch, Play, RefreshCw, ShieldAlert, ShieldCheck, UserCheck, XCircle } from "lucide-react";
import { runMultiAgent, submitPackTicket, type MultiAgentResponse, type TicketResponse } from "../api";
import { getPackMeta } from "../packMeta";

type WorkflowMode = "multi" | "single";
interface OperationsViewProps {
  activePack: string;
  onTraceCaptured: (traceId: string | null, cacheStatus: string | null) => void;
}
const STAGES = [
  { specialist: "triage_specialist", label: "Triage" },
  { specialist: "evidence_researcher", label: "Evidence Research" },
  { specialist: "compliance_reviewer", label: "Compliance Review" },
  { specialist: "action_executor", label: "Human Approval & Action" },
];

export function OperationsView({ activePack, onTraceCaptured }: OperationsViewProps) {
  const [workflow, setWorkflow] = useState<WorkflowMode>("multi");
  const [title, setTitle] = useState("");
  const [body, setBody] = useState("");
  const [strictComplete, setStrictComplete] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [rejected, setRejected] = useState(false);
  const [singleResult, setSingleResult] = useState<TicketResponse | null>(null);
  const [multiResult, setMultiResult] = useState<MultiAgentResponse | null>(null);
  const [submitted, setSubmitted] = useState<{ title: string; body: string; strict: boolean } | null>(null);
  const meta = getPackMeta(activePack);
  const result = multiResult ?? singleResult;
  const vetoed = result?.status === "blocked_by_compliance" || multiResult?.compliance.passed === false || singleResult?.compliance?.passed === false;
  const awaiting = result?.status === "awaiting_approval";

  function clearResult() {
    setSingleResult(null); setMultiResult(null); setSubmitted(null); setError(null); setNotice(null); setRejected(false);
  }
  async function execute(t: string, b: string, approve = false, digest?: string, strict = strictComplete) {
    if (!t.trim() || busy) return;
    setBusy(true); setError(null); setNotice(null); setRejected(false);
    if (!approve) { setSingleResult(null); setMultiResult(null); }
    try {
      if (workflow === "single") {
        const env = await submitPackTicket(activePack, t.trim(), b.trim(), approve, digest);
        onTraceCaptured(env.traceId, env.cacheStatus);
        setSingleResult(env.data); setMultiResult(null);
        if (approve && env.data.status === "awaiting_approval") setNotice("The draft changed during review. Review the new draft before approving.");
      } else {
        const env = await runMultiAgent(t.trim(), b.trim(), activePack, approve, strict, digest);
        onTraceCaptured(env.traceId, env.cacheStatus);
        setMultiResult(env.data); setSingleResult(null);
        if (approve && env.data.status === "awaiting_approval") setNotice("The draft changed during review. Review the new draft before approving.");
      }
      setSubmitted({ title: t, body: b, strict });
    } catch (err) { setError(err instanceof Error ? err.message : "Unable to contact the backend."); }
    finally { setBusy(false); }
  }
  function handleSubmit(e: FormEvent) { e.preventDefault(); void execute(title, body); }
  function chooseWorkflow(next: WorkflowMode) {
    if (busy || next === workflow) return;
    setWorkflow(next); clearResult();
  }
  function approveDraft() {
    if (!submitted || !result?.draft_sha256 || !awaiting || vetoed || rejected) return;
    void execute(submitted.title, submitted.body, true, result.draft_sha256, submitted.strict);
  }
  const compliance = multiResult?.compliance ?? singleResult?.compliance;
  const citations = result?.citations ?? [];
  const actionDryRun = result?.action?.dry_run === true;
  return <div className="mx-auto flex w-full max-w-5xl flex-col gap-5">
    <div className="workspace-header flex flex-wrap items-end justify-between gap-3">
      <div><p className="workspace-kicker">Governed workflow</p><h1 className="workspace-title">Case &amp; Claims Triage</h1>
        <p className="workspace-description">Investigate cases, review policy evidence and approve scoped actions in {meta.shortLabel}.</p>
      </div>
      <div className="flex flex-wrap gap-1 rounded-lg border border-[var(--line)] bg-[var(--surface-2)] p-1">
        <button type="button" disabled={busy} aria-pressed={workflow === "multi"} onClick={() => chooseWorkflow("multi")} className={`inline-flex items-center gap-2 rounded-md px-3 py-2 text-xs font-semibold ${workflow === "multi" ? "bg-[var(--surface)] text-[var(--accent)] shadow-sm" : "text-[var(--muted)]"}`}><GitBranch className="h-4 w-4" /> Multi-Agent</button>
        <button type="button" disabled={busy} aria-pressed={workflow === "single"} onClick={() => chooseWorkflow("single")} className={`inline-flex items-center gap-2 rounded-md px-3 py-2 text-xs font-semibold ${workflow === "single" ? "bg-[var(--surface)] text-[var(--accent)] shadow-sm" : "text-[var(--muted)]"}`}><ShieldCheck className="h-4 w-4" /> Single Pack Agent</button>
      </div>
    </div>
    <section className="workspace-card space-y-4 rounded-xl border border-[var(--line)] bg-[var(--surface)] p-5">
      <div className="demo-strip"><p className="workspace-kicker mb-2">Sample cases · runs a dry-run</p>
        <div className="flex flex-wrap gap-2">{meta.incidents.map(inc => <button key={inc.label} type="button" disabled={busy} className="demo-chip" onClick={() => {
          setTitle(inc.title); setBody(inc.body); void execute(inc.title, inc.body);
        }}>{inc.label}</button>)}</div>
      </div>
      <form onSubmit={handleSubmit} className="space-y-3 border-t border-[var(--line)] pt-4">
        <label className="block text-xs font-semibold text-[var(--ink)]">Case title
          <input value={title} disabled={busy} onChange={e => { setTitle(e.target.value); clearResult(); }} placeholder="Enter a case title" className="mt-1.5 block w-full rounded-lg border border-[var(--line)] bg-[var(--surface-2)] px-3 py-2.5 text-sm text-[var(--ink)] outline-none focus:border-[var(--accent)]" />
        </label>
        <label className="block text-xs font-semibold text-[var(--ink)]">Case details
          <textarea value={body} disabled={busy} onChange={e => { setBody(e.target.value); clearResult(); }} placeholder="Describe the incident and relevant context…" rows={3} className="mt-1.5 block w-full rounded-lg border border-[var(--line)] bg-[var(--surface-2)] px-3 py-2.5 text-sm text-[var(--ink)] outline-none focus:border-[var(--accent)]" />
        </label>
        <div className="flex flex-wrap items-center justify-between gap-3">
          {workflow === "multi" && <label className="inline-flex items-center gap-2 text-xs text-[var(--muted)]"><input type="checkbox" disabled={busy} checked={strictComplete} onChange={e => { setStrictComplete(e.target.checked); clearResult(); }} /> Strict completeness veto</label>}
          <button type="submit" disabled={busy || !title.trim()} className="ml-auto inline-flex items-center gap-2 rounded-lg bg-[var(--accent)] px-4 py-2.5 text-sm font-semibold text-white disabled:opacity-50">{busy ? <RefreshCw className="h-4 w-4 animate-spin" /> : <Play className="h-4 w-4" />} {workflow === "multi" ? "Run 4-Stage Pipeline" : "Process Ticket"}</button>
        </div>
      </form>
    </section>
    {error && <div role="alert" className="result-banner rounded-lg border border-[var(--danger-line)] bg-[var(--danger-soft)] p-3 text-sm text-[var(--danger)]"><AlertTriangle className="h-4 w-4 shrink-0" /> {error}</div>}
    {busy && <div role="status" className="workspace-card rounded-xl border border-[var(--line)] bg-[var(--surface)] p-5"><div className="skeleton mb-3 h-4 w-1/3" /><div className="skeleton mb-2 h-3 w-full" /><div className="skeleton h-3 w-2/3" /><p className="mt-3 text-xs text-[var(--muted)]">Running governed workflow…</p></div>}
    {workflow === "multi" && <section className="workspace-card rounded-xl border border-[var(--line)] bg-[var(--surface)] p-5">
      <p className="workspace-kicker mb-3">Four-stage workflow</p>
      <div className="workflow-stepper grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        {STAGES.map((stage, i) => {
          const handoff = multiResult?.handoffs.find(h => h.specialist === stage.specialist);
          const blocked = handoff && ["vetoed", "no_evidence", "blocked_by_compliance"].includes(handoff.outcome);
          const pending = handoff?.outcome === "awaiting_approval";
          return <div key={stage.specialist} className="workflow-stage rounded-lg border border-[var(--line)] p-3">
            <div className="mb-2 flex items-center justify-between"><span className="workspace-kicker">Stage {i + 1}</span>{blocked ? <XCircle className="h-4 w-4 text-[var(--danger)]" /> : pending ? <UserCheck className="h-4 w-4 text-[var(--warning)]" /> : handoff ? <CheckCircle2 className="h-4 w-4 text-[var(--success)]" /> : null}</div>
            <h3 className="text-sm font-semibold text-[var(--ink)]">{stage.label}</h3>
            <p className={`mt-1 text-xs ${blocked ? "text-[var(--danger)]" : pending ? "text-[var(--warning)]" : "text-[var(--muted)]"}`}>{handoff?.outcome.replaceAll("_", " ") ?? "Pending"}</p>
            {handoff && <details className="payload-drawer mt-2 text-xs"><summary className="cursor-pointer font-semibold text-[var(--accent)]">Inspect stage output</summary><pre className="mt-2 overflow-x-auto whitespace-pre-wrap break-all text-[var(--ink-2)]">{JSON.stringify(handoff.summary, null, 2)}</pre></details>}
          </div>;
        })}
      </div>
    </section>}
    {notice && <p role="status" className="rounded-lg border border-[var(--warning-line)] bg-[var(--warning-soft)] p-3 text-sm text-[var(--warning)]">{notice}</p>}
    {result && <section className="approval-gate workspace-card space-y-4 rounded-xl border border-[var(--line)] bg-[var(--surface)] p-5">
      <div className={`result-banner rounded-lg border p-3 ${vetoed || result.status === "no_evidence" ? "border-[var(--danger-line)] bg-[var(--danger-soft)] text-[var(--danger)]" : result.status === "acted" ? "border-[var(--success-line)] bg-[var(--success-soft)] text-[var(--success)]" : "border-[var(--warning-line)] bg-[var(--warning-soft)] text-[var(--warning)]"}`}>
        {vetoed ? <ShieldAlert className="h-5 w-5 shrink-0" /> : <UserCheck className="h-5 w-5 shrink-0" />}
        <div><h2 className="text-sm font-semibold">{vetoed ? "Blocked by Compliance" : result.status === "acted" ? (actionDryRun ? "Approved · simulated action" : "Approved · action processed") : rejected ? "Dry-run retained" : awaiting ? "Awaiting Human Approval" : result.status.replaceAll("_", " ")}</h2>
          {compliance && <p className="text-xs">Compliance review {compliance.passed ? "approved" : "blocked"}{compliance.reason ? ` · ${compliance.reason}` : ""}</p>}
        </div>
      </div>
      <div><p className="workspace-kicker mb-2">Drafted response</p><p className="whitespace-pre-wrap text-sm leading-7 text-[var(--ink)]">{result.draft}</p></div>
      {result.sources.length > 0 && <div><p className="workspace-kicker mb-2">Policy sources</p><div className="flex flex-wrap gap-2">{result.sources.map(source => <span key={source} className="citation-pill inline-flex items-center gap-1"><FileText className="h-3.5 w-3.5" />{source}</span>)}</div></div>}
      {citations.length ? <div className="space-y-2">{citations.map((c, i) => <details key={`${c.chunk_id}-${i}`} className="citation-detail rounded-lg border border-[var(--line)] p-3"><summary className="cursor-pointer text-xs font-semibold text-[var(--accent)]">[{c.number ?? i + 1}] {c.source}{typeof c.cosine === "number" ? ` · cosine ${c.cosine.toFixed(3)}` : ""}</summary><p className="mt-2 text-sm text-[var(--ink-2)]">{c.text ?? c.snippet}</p></details>)}</div> : null}
      {awaiting && !vetoed && !rejected && <div className="flex flex-wrap items-center gap-2 border-t border-[var(--line)] pt-4">
        <button type="button" disabled={busy || !result.draft_sha256} onClick={approveDraft} className="inline-flex items-center gap-2 rounded-lg bg-[var(--accent)] px-4 py-2.5 text-sm font-semibold text-white disabled:opacity-50"><UserCheck className="h-4 w-4" /> Approve &amp; Execute</button>
        <button type="button" disabled={busy} onClick={() => { setRejected(true); setSubmitted(null); setNotice("Dry-run retained. No action was approved or executed. Run a new review to approve."); }} className="rounded-lg border border-[var(--line)] px-4 py-2.5 text-sm font-semibold text-[var(--ink)]">Keep Dry-Run / Reject</button>
        {!result.draft_sha256 && <p className="text-xs text-[var(--warning)]">This backend did not provide a draft fingerprint. Approval is unavailable.</p>}
      </div>}
      {result.action && <details className="payload-drawer"><summary className="cursor-pointer text-xs font-semibold text-[var(--accent)]">Inspect action payload</summary><pre className="mt-2 overflow-x-auto whitespace-pre-wrap break-all text-xs text-[var(--ink-2)]">{JSON.stringify(result.action, null, 2)}</pre></details>}
      {singleResult?.steps.length ? <details className="payload-drawer"><summary className="cursor-pointer text-xs font-semibold text-[var(--accent)]">Inspect workflow steps</summary><ol className="mt-2 list-inside list-decimal text-xs text-[var(--ink-2)]">{singleResult.steps.map((s, i) => <li key={i}>{s}</li>)}</ol></details> : null}
    </section>}
  </div>;
}

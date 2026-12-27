import { useRef, useState } from "react";
import type { FormEvent } from "react";
import { AlertTriangle, CheckCircle2, FileText, Mic, Search, Send, ShieldAlert, Sparkles, Volume2 } from "lucide-react";
import { askPack, runResearch, voiceAsk, type AskResponse, type Citation, type ResearchResponse, type VoiceAskResponse } from "../api";
import { getPackMeta } from "../packMeta";

type CopilotMode = "ask" | "research" | "voice";
interface CopilotViewProps {
  activePack: string;
  onTraceCaptured: (traceId: string | null, cacheStatus: string | null) => void;
}
interface CopilotEntry {
  id: string;
  mode: CopilotMode;
  question: string;
  payload?: AskResponse | ResearchResponse | VoiceAskResponse;
  research?: ResearchResponse;
  voice?: VoiceAskResponse;
  error?: string;
}

function AnswerText({ text, citations, select }: {
  text: string; citations: Citation[]; select: (index: number) => void;
}) {
  return <div className="whitespace-pre-wrap text-sm leading-7 text-[var(--ink)]">
    {text.split(/(\[\d+\])/g).map((part, index) => {
      const match = /^\[(\d+)\]$/.exec(part);
      const number = match ? Number(match[1]) : 0;
      const citationIndex = citations.findIndex((c, i) => (c.number ?? i + 1) === number);
      return number > 0 && citationIndex >= 0
        ? <button key={index} type="button" className="citation-pill mx-0.5" onClick={() => select(citationIndex)} aria-label={`Inspect citation ${number}`}>{number}</button>
        : <span key={index}>{part}</span>;
    })}
  </div>;
}

function ResultCard({ entry }: { entry: CopilotEntry }) {
  const [selected, setSelected] = useState<number | null>(null);
  const detailRef = useRef<HTMLDivElement>(null);
  const payload = entry.payload;
  const citations = payload?.citations ?? [];
  const citation = selected !== null ? citations[selected] : null;
  function select(index: number) {
    setSelected(index);
    window.setTimeout(() => detailRef.current?.scrollIntoView({ behavior: "smooth", block: "nearest" }), 0);
  }
  return <article className="workspace-card rounded-xl border border-[var(--line)] bg-[var(--surface)] p-5">
    <div className="mb-4">
      <p className="workspace-kicker">{entry.mode === "ask" ? "Citation RAG" : entry.mode === "research" ? "Deep research" : "Voice response"}</p>
      <h2 className="mt-1 text-base font-semibold text-[var(--ink)]">{entry.question}</h2>
    </div>
    {entry.error && <div role="alert" className="result-banner rounded-lg border border-[var(--danger-line)] bg-[var(--danger-soft)] p-3 text-sm text-[var(--danger)]"><AlertTriangle className="h-4 w-4 shrink-0" />{entry.error}</div>}
    {payload && <div className="space-y-4">
      <div className={`result-banner rounded-lg border p-3 ${payload.refused ? "border-[var(--danger-line)] bg-[var(--danger-soft)] text-[var(--danger)]" : "border-[var(--success-line)] bg-[var(--success-soft)] text-[var(--success)]"}`}>
        {payload.refused ? <ShieldAlert className="h-5 w-5 shrink-0" /> : <CheckCircle2 className="h-5 w-5 shrink-0" />}
        <div className="min-w-0">
          <p className="text-sm font-semibold">{payload.refused ? "Governed Refusal" : "Grounded Answer"}</p>
          <p className="text-xs">{payload.refused ? "The available policy evidence did not support a reliable answer. The system declined to invent one." : `${citations.length} cited source chunk${citations.length === 1 ? "" : "s"}`}</p>
        </div>
        <div className="ml-auto flex flex-wrap gap-1 text-xs"><span className="rounded-full border border-current px-2 py-1">{payload.provider ?? "Provider unavailable"}</span>{payload.latency_ms != null && <span className="rounded-full border border-current px-2 py-1">{payload.latency_ms} ms</span>}</div>
      </div>
      <AnswerText text={payload.answer} citations={citations} select={select} />
      {entry.research && <div className="space-y-3">
        <div className="rounded-lg border border-[var(--line)] p-3">
          <h3 className="mb-2 text-sm font-semibold text-[var(--ink)]">Research questions</h3>
          <ul className="space-y-2">{entry.research.subquestions.map((q, i) => <li key={i} className="flex flex-wrap justify-between gap-2 text-xs text-[var(--ink-2)]"><span>{q.question}</span><span className="font-semibold">{q.covered ? "Covered" : "Uncovered"}</span></li>)}</ul>
        </div>
        {entry.research.gaps.map((gap, i) => <div key={i} className="result-banner rounded-lg border border-[var(--warning-line)] bg-[var(--warning-soft)] p-3 text-xs text-[var(--warning)]"><AlertTriangle className="h-4 w-4 shrink-0" /><div><p className="font-semibold">Uncovered evidence gap</p><p>{gap}</p></div></div>)}
      </div>}
      {entry.voice && <div className="space-y-2 rounded-lg border border-[var(--line)] p-3">
        <p className="flex items-center gap-2 text-sm font-semibold text-[var(--ink)]"><Volume2 className="h-4 w-4" />Voice response</p>
        {entry.voice.audio_wav_base64 && <audio controls className="w-full" src={`data:audio/wav;base64,${entry.voice.audio_wav_base64}`} />}
        {entry.voice.spoken_answer && <p className="text-xs text-[var(--muted)]">{entry.voice.spoken_answer}</p>}
      </div>}
      {citations.length > 0 && <section className="space-y-2 border-t border-[var(--line)] pt-3">
        <h3 className="flex items-center gap-2 text-xs font-semibold text-[var(--muted)]"><FileText className="h-4 w-4" />Retrieved policy evidence</h3>
        <div className="flex flex-wrap gap-2">{citations.map((c, i) => <button key={`${c.chunk_id}-${i}`} type="button" className="citation-pill" aria-pressed={selected === i} onClick={() => select(i)}>{c.number ?? i + 1} · {c.source}</button>)}</div>
        {citation && <div ref={detailRef} className="citation-detail rounded-lg border border-[var(--accent-line)] bg-[var(--surface-2)] p-3">
          <p className="break-all text-xs font-semibold text-[var(--accent)]">{citation.source}</p>
          <p className="mt-1 break-all text-xs text-[var(--muted)]">{citation.chunk_id}{typeof citation.cosine === "number" ? ` · cosine ${citation.cosine.toFixed(4)}` : ""}</p>
          <p className="mt-2 text-sm leading-6 text-[var(--ink-2)]">{citation.text ?? citation.snippet}</p>
        </div>}
      </section>}
    </div>}
  </article>;
}

export function CopilotView({ activePack, onTraceCaptured }: CopilotViewProps) {
  const [mode, setMode] = useState<CopilotMode>("ask");
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const [entries, setEntries] = useState<CopilotEntry[]>([]);
  const meta = getPackMeta(activePack);
  async function submitQuestion(raw: string) {
    const question = raw.trim();
    if (!question || busy) return;
    setInput(question);
    setBusy(true);
    const id = `${Date.now()}-${Math.random().toString(36).slice(2, 6)}`;
    try {
      if (mode === "ask") {
        const env = await askPack(activePack, question);
        onTraceCaptured(env.traceId, env.cacheStatus);
        setEntries(prev => [{ id, mode, question, payload: env.data }, ...prev]);
      } else if (mode === "research") {
        const env = await runResearch(question, activePack);
        onTraceCaptured(env.traceId, env.cacheStatus);
        setEntries(prev => [{ id, mode, question, payload: env.data, research: env.data }, ...prev]);
      } else {
        const env = await voiceAsk(question, activePack, true);
        onTraceCaptured(env.traceId, env.cacheStatus);
        setEntries(prev => [{ id, mode, question, payload: env.data, voice: env.data }, ...prev]);
      }
    } catch (err) {
      setEntries(prev => [{ id, mode, question, error: err instanceof Error ? err.message : "Unable to contact the backend." }, ...prev]);
    } finally { setBusy(false); }
  }
  function handleSubmit(e: FormEvent) { e.preventDefault(); void submitQuestion(input); }
  return <div className="mx-auto flex w-full max-w-5xl flex-col gap-5">
    <div className="workspace-header flex flex-wrap items-end justify-between gap-3">
      <div><p className="workspace-kicker">Policy intelligence</p><h1 className="workspace-title">Policy Copilot</h1>
        <p className="workspace-description">Ask questions against {meta.shortLabel} with evidence and explicit refusal when policy coverage is missing.</p></div>
      <div className="flex flex-wrap gap-1 rounded-lg border border-[var(--line)] bg-[var(--surface-2)] p-1">
        {([{ id: "ask", label: "Citation RAG", icon: Search }, { id: "research", label: "Deep Research", icon: Sparkles }, { id: "voice", label: "Voice Ask", icon: Mic }] as const).map(({ id, label, icon: Icon }) =>
          <button key={id} type="button" disabled={busy} aria-pressed={mode === id} onClick={() => setMode(id)} className={`inline-flex items-center gap-1.5 rounded-md px-3 py-2 text-xs font-semibold ${mode === id ? "bg-[var(--surface)] text-[var(--accent)] shadow-sm" : "text-[var(--muted)]"}`}><Icon className="h-4 w-4" />{label}</button>)}
      </div>
    </div>
    <section className="workspace-card space-y-4 rounded-xl border border-[var(--line)] bg-[var(--surface)] p-5">
      <div className="demo-strip"><p className="workspace-kicker mb-2">Explore sample questions</p>
        <div className="flex flex-wrap gap-2">{meta.questions.map(q => <button key={q.label} type="button" disabled={busy} onClick={() => void submitQuestion(q.question)} className={`demo-chip ${q.outOfScope ? "text-[var(--danger)]" : ""}`}>{q.outOfScope && <AlertTriangle className="h-3.5 w-3.5" />}{q.label}</button>)}</div>
      </div>
      <form onSubmit={handleSubmit} className="flex flex-wrap gap-2 border-t border-[var(--line)] pt-4">
        <input value={input} onChange={e => setInput(e.target.value)} aria-label="Question" placeholder={mode === "voice" ? "Enter a transcript for spoken output…" : "Ask a policy question…"} className="min-w-0 flex-1 basis-56 rounded-lg border border-[var(--line)] bg-[var(--surface-2)] px-3 py-2.5 text-sm text-[var(--ink)] outline-none focus:border-[var(--accent)]" />
        <button type="submit" disabled={busy || !input.trim()} className="inline-flex items-center gap-2 rounded-lg bg-[var(--accent)] px-4 py-2.5 text-sm font-semibold text-white disabled:opacity-50"><Send className="h-4 w-4" />{mode === "ask" ? "Ask" : mode === "research" ? "Research" : "Speak"}</button>
      </form>
    </section>
    {busy && <div role="status" className="workspace-card rounded-xl border border-[var(--line)] bg-[var(--surface)] p-5"><div className="skeleton mb-3 h-4 w-1/3" /><div className="skeleton mb-2 h-3 w-full" /><div className="skeleton h-3 w-2/3" /><p className="mt-3 text-xs text-[var(--muted)]">Retrieving policy evidence…</p></div>}
    {!busy && entries.length === 0 && <div className="rounded-xl border border-dashed border-[var(--line)] p-8 text-center text-sm text-[var(--muted)]"><FileText className="mx-auto mb-2 h-5 w-5" />Select a sample or ask your own policy question.</div>}
    {entries.map(entry => <ResultCard key={entry.id} entry={entry} />)}
  </div>;
}

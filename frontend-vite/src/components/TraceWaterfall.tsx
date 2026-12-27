import type { TraceDetail, TraceSpan } from "../api";

type Span = TraceSpan & { parent_span_id?: string | null; started_at?: string; error?: string };
type Trace = TraceDetail & { tree?: Span[] };

function orderedSpans(trace: Trace): { span: Span; depth: number }[] {
  const tree = trace.tree;
  if (tree?.length) {
    const result: { span: Span; depth: number }[] = [];
    const walk = (nodes: Span[], depth: number) => {
      for (const span of nodes) {
        result.push({ span, depth });
        if (span.children?.length) walk(span.children, depth + 1);
      }
    };
    walk(tree, 0);
    return result;
  }
  const spans: Span[] = trace.spans ?? [];
  const byId = new Map(spans.map(s => [s.span_id, s]));
  return spans.map(span => {
    let depth = 0;
    let parent = span.parent_span_id ?? span.parent_id;
    const seen = new Set([span.span_id]);
    while (parent && byId.has(parent) && !seen.has(parent)) {
      seen.add(parent);
      depth++;
      const p = byId.get(parent);
      parent = p?.parent_span_id ?? p?.parent_id;
    }
    return { span, depth };
  });
}

export function TraceWaterfall({ trace }: { trace: TraceDetail }) {
  const spans = orderedSpans(trace);
  const startTimes = spans.map(({ span }) => span.started_at ? Date.parse(span.started_at) : NaN);
  const traceStart = trace.started_at ? Date.parse(trace.started_at) : NaN;
  const first = Number.isFinite(traceStart) ? traceStart : Math.min(...startTimes.filter(Number.isFinite));
  const total = Math.max(trace.duration_ms || 0, ...spans.map(({ span }, i) =>
    (Number.isFinite(first) && Number.isFinite(startTimes[i]) ? Math.max(0, startTimes[i] - first) : 0) + span.duration_ms), 1);
  if (!spans.length) return <p className="muted-note">This trace has no recorded spans.</p>;
  return <div className="trace-waterfall" aria-label="Trace span waterfall">
    <div className="waterfall-scale"><span>0 ms</span><span>{Math.round(total)} ms</span></div>
    {spans.map(({ span, depth }, i) => {
      const offset = Number.isFinite(first) && Number.isFinite(startTimes[i]) ? Math.max(0, startTimes[i] - first) : 0;
      const left = Math.min(99, offset / total * 100);
      const width = Math.min(100 - left, Math.max(1, span.duration_ms / total * 100));
      return <details className="span-row" key={span.span_id}>
        <summary>
          <span className="span-label" style={{ paddingLeft: Math.min(depth, 5) * 10 }}>{depth > 0 ? "↳ " : ""}{span.name}</span>
          <span className="span-duration">{Math.round(span.duration_ms)} ms</span>
          <span className="span-track"><span className={span.status === "error" ? "span-bar error" : "span-bar"} style={{ marginLeft: `${left}%`, width: `${width}%` }} /></span>
        </summary>
        <div className="span-detail">
          <span>Status: {span.status ?? "not reported"}</span>
          {span.started_at && <span>Started: {span.started_at}</span>}
          {span.error && <span className="status-danger">{span.error}</span>}
          {(span.input || span.output || span.metadata) && <details className="payload-drawer"><summary>Inspect span payload</summary><pre>{JSON.stringify({ input: span.input, output: span.output, metadata: span.metadata }, null, 2)}</pre></details>}
        </div>
      </details>;
    })}
  </div>;
}

import { useState, useEffect, useCallback } from "react";
import {
  Activity,
  CheckCircle2,
  Command,
  Database,
  GitBranch,
  Layers,
  MessageSquareText,
  ShieldCheck,
  X,
} from "lucide-react";
import {
  getHealth,
  getPacks,
  getRouting,
  getTrace,
  getUsage,
  ingestSamplePack,
  verifyAudit,
  type AuditVerifyResponse,
  type HealthResponse,
  type PackSummary,
  type RoutingResponse,
  type TraceDetail,
  type UsageResponse,
} from "./api";
import { TopBar } from "./components/TopBar";
import { GovernanceRail } from "./components/GovernanceRail";
import { CopilotView } from "./components/CopilotView";
import { OperationsView } from "./components/OperationsView";
import { GovernanceView } from "./components/GovernanceView";
import { getPackMeta, PACK_ORDER } from "./packMeta";

type ViewId = "copilot" | "operations" | "governance" | "telemetry";

const DESKTOP_NAV: {
  id: Exclude<ViewId, "telemetry">;
  label: string;
  sub: string;
  icon: typeof ShieldCheck;
}[] = [
  {
    id: "copilot",
    label: "Citation Copilot",
    sub: "RAG · Research · Voice",
    icon: MessageSquareText,
  },
  {
    id: "operations",
    label: "Governed Ops",
    sub: "Multi-Agent · Approval Gate",
    icon: GitBranch,
  },
  {
    id: "governance",
    label: "Governance & Evals",
    sub: "Audit · Tools · CI Gates",
    icon: ShieldCheck,
  },
];

const MOBILE_NAV: {
  id: ViewId;
  label: string;
  icon: typeof ShieldCheck;
}[] = [
  { id: "copilot", label: "Copilot", icon: MessageSquareText },
  { id: "operations", label: "Ops Gate", icon: GitBranch },
  { id: "governance", label: "Audit", icon: ShieldCheck },
  { id: "telemetry", label: "Telemetry", icon: Activity },
];

export default function App() {
  const [view, setView] = useState<ViewId>("copilot");
  const [activePack, setActivePack] = useState<string>("support");
  const [railOpen, setRailOpen] = useState(false);
  const [paletteOpen, setPaletteOpen] = useState(false);

  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [healthError, setHealthError] = useState<string | null>(null);
  const [packs, setPacks] = useState<PackSummary[]>([]);
  const [routing, setRouting] = useState<RoutingResponse | null>(null);
  const [usage, setUsage] = useState<UsageResponse | null>(null);
  const [auditVerify, setAuditVerify] = useState<AuditVerifyResponse | null>(null);
  const [verifying, setVerifying] = useState(false);
  const [ingesting, setIngesting] = useState(false);

  const [lastTraceId, setLastTraceId] = useState<string | null>(null);
  const [lastCacheStatus, setLastCacheStatus] = useState<string | null>(null);
  const [trace, setTrace] = useState<TraceDetail | null>(null);
  const [traceLoading, setTraceLoading] = useState(false);

  // Global Cmd+K / Ctrl+K shortcut for Quick Command Palette
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setPaletteOpen((v) => !v);
      } else if (e.key === "Escape") {
        setPaletteOpen(false);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, []);

  const refreshTelemetry = useCallback(async () => {
    try {
      const h = await getHealth();
      setHealth(h.data);
      setHealthError(null);
    } catch (err) {
      setHealthError(err instanceof Error ? err.message : "Unreachable");
    }

    const [packsRes, routingRes, usageRes, verifyRes] = await Promise.allSettled([
      getPacks(),
      getRouting(),
      getUsage(),
      verifyAudit(),
    ]);
    if (packsRes.status === "fulfilled") {
      setPacks(packsRes.value.data.packs);
      if (
        packsRes.value.data.packs.length > 0 &&
        !packsRes.value.data.packs.some((p) => p.name === activePack)
      ) {
        setActivePack(packsRes.value.data.packs[0].name);
      }
    }
    if (routingRes.status === "fulfilled") setRouting(routingRes.value.data);
    if (usageRes.status === "fulfilled") setUsage(usageRes.value.data);
    if (verifyRes.status === "fulfilled") setAuditVerify(verifyRes.value.data);
  }, [activePack]);

  useEffect(() => {
    void refreshTelemetry();
    const timer = window.setInterval(() => {
      void refreshTelemetry();
    }, 30000);
    return () => window.clearInterval(timer);
  }, [refreshTelemetry]);

  const handleTraceCaptured = useCallback(
    async (traceId: string | null, cacheStatus: string | null) => {
      setLastTraceId(traceId);
      setLastCacheStatus(cacheStatus);
      void refreshTelemetry();
      if (!traceId) return;
      setTraceLoading(true);
      try {
        const res = await getTrace(traceId);
        setTrace(res.data);
      } catch {
        setTrace(null);
      } finally {
        setTraceLoading(false);
      }
    },
    [refreshTelemetry],
  );

  const handleVerifyAudit = useCallback(async () => {
    setVerifying(true);
    try {
      const res = await verifyAudit();
      setAuditVerify(res.data);
    } finally {
      setVerifying(false);
    }
  }, []);

  const handleIngestSample = useCallback(async () => {
    setIngesting(true);
    try {
      const res = await ingestSamplePack("data/sample_kb");
      void handleTraceCaptured(res.traceId, res.cacheStatus);
      await refreshTelemetry();
    } finally {
      setIngesting(false);
    }
  }, [handleTraceCaptured, refreshTelemetry]);

  const activeDesktopView = view === "telemetry" ? "copilot" : view;

  return (
    <div className="flex min-h-screen flex-col pb-20 xl:pb-0">
      <TopBar
        health={health}
        healthError={healthError}
        packs={packs}
        activePack={activePack}
        onSelectPack={setActivePack}
        onIngestSample={() => void handleIngestSample()}
        ingesting={ingesting}
        railOpen={railOpen}
        onToggleRail={() => setRailOpen((v) => !v)}
        onOpenCommandPalette={() => setPaletteOpen(true)}
      />

      <div className="flex min-h-0 flex-1 flex-col xl:flex-row">
        {/* Desktop Luxury Left Navigation Sidebar */}
        <aside
          aria-label="Workspace navigation"
          className="hidden shrink-0 flex-col justify-between border-r border-slate-800/80 bg-[#070b14]/80 p-3.5 backdrop-blur-xl xl:flex xl:w-64"
        >
          <div className="space-y-1.5">
            <span className="block px-3 pb-2 pt-1 text-[10px] font-bold uppercase tracking-wider text-slate-500">
              Command Modules
            </span>
            {DESKTOP_NAV.map((item) => {
              const Icon = item.icon;
              const active = activeDesktopView === item.id;
              return (
                <button
                  key={item.id}
                  type="button"
                  onClick={() => setView(item.id)}
                  className={`flex w-full items-center gap-3 rounded-2xl border px-3.5 py-3 text-left transition-all ${
                    active
                      ? "border-emerald-400/35 bg-gradient-to-r from-emerald-500/15 to-teal-500/5 text-white shadow-sm"
                      : "border-transparent text-slate-400 hover:bg-white/[0.04] hover:text-slate-100"
                  }`}
                >
                  <div
                    className={`flex h-8 w-8 shrink-0 items-center justify-center rounded-xl ${
                      active
                        ? "bg-emerald-500/20 text-emerald-300"
                        : "bg-slate-800/70 text-slate-400"
                    }`}
                  >
                    <Icon className="h-4 w-4" />
                  </div>
                  <div className="min-w-0 leading-tight">
                    <div className="text-xs font-bold whitespace-nowrap">
                      {item.label}
                    </div>
                    <div className="mt-0.5 text-[10.5px] text-slate-500">
                      {item.sub}
                    </div>
                  </div>
                </button>
              );
            })}
          </div>

          {/* Persistent Audit Chain Health Card */}
          <div className="space-y-2.5 border-t border-slate-800/80 pt-4">
            <div className="rounded-2xl border border-emerald-500/20 bg-emerald-500/[0.06] p-3">
              <div className="flex items-center justify-between text-[11px] font-semibold text-emerald-200">
                <span className="inline-flex items-center gap-1.5">
                  <CheckCircle2 className="h-3.5 w-3.5 text-emerald-400" />
                  SHA-256 Ledger
                </span>
                <span className="font-mono text-[10px] text-emerald-300">
                  {auditVerify?.valid === false ? "ALERT" : "VERIFIED"}
                </span>
              </div>
              <p className="mt-1 text-[10.5px] leading-relaxed text-slate-400">
                Every tool call, citation refusal, and approval gate is hash-chained.
              </p>
            </div>
          </div>
        </aside>

        {/* Main Command Workspace */}
        <main className="min-w-0 flex-1 overflow-y-auto p-3.5 sm:p-5 lg:p-6">
          {view === "copilot" && (
            <CopilotView
              activePack={activePack}
              onTraceCaptured={(tid, cache) => void handleTraceCaptured(tid, cache)}
            />
          )}
          {view === "operations" && (
            <OperationsView
              activePack={activePack}
              onTraceCaptured={(tid, cache) => void handleTraceCaptured(tid, cache)}
            />
          )}
          {view === "governance" && (
            <GovernanceView onVerifyChanged={setAuditVerify} />
          )}
          {view === "telemetry" && (
            <div className="xl:hidden">
              <GovernanceRail
                trace={trace}
                lastTraceId={lastTraceId}
                lastCacheStatus={lastCacheStatus}
                traceLoading={traceLoading}
                routing={routing}
                usage={usage}
                auditVerify={auditVerify}
                verifying={verifying}
                onVerifyAudit={() => void handleVerifyAudit()}
                onRefreshTelemetry={() => void refreshTelemetry()}
              />
            </div>
          )}
        </main>

        {/* Persistent Right Governance & Trace Rail (Desktop) */}
        <div className={`${railOpen ? "block" : "hidden"} xl:block`}>
          <GovernanceRail
            trace={trace}
            lastTraceId={lastTraceId}
            lastCacheStatus={lastCacheStatus}
            traceLoading={traceLoading}
            routing={routing}
            usage={usage}
            auditVerify={auditVerify}
            verifying={verifying}
            onVerifyAudit={() => void handleVerifyAudit()}
            onRefreshTelemetry={() => void refreshTelemetry()}
          />
        </div>
      </div>

      {/* Native iOS & Android Frosted-Glass Bottom Navigation Bar */}
      <nav
        aria-label="Mobile navigation"
        className="safe-bottom fixed inset-x-0 bottom-0 z-30 border-t border-slate-800/90 bg-[#060a13]/92 px-2 pt-2 backdrop-blur-2xl xl:hidden"
      >
        <div className="mx-auto grid max-w-md grid-cols-4 gap-1">
          {MOBILE_NAV.map((item) => {
            const Icon = item.icon;
            const active = view === item.id;
            return (
              <button
                key={item.id}
                type="button"
                onClick={() => setView(item.id)}
                className={`flex flex-col items-center justify-center gap-1 rounded-2xl py-1.5 text-[11px] font-semibold transition ${
                  active ? "text-emerald-300" : "text-slate-500"
                }`}
              >
                <Icon
                  className={`h-5 w-5 transition ${
                    active ? "scale-110 text-emerald-400" : ""
                  }`}
                />
                <span>{item.label}</span>
              </button>
            );
          })}
        </div>
      </nav>

      {/* Cmd+K Quick Command Palette */}
      {paletteOpen && (
        <div
          className="fixed inset-0 z-50 flex items-start justify-center bg-black/75 p-4 pt-20 backdrop-blur-md"
          onClick={() => setPaletteOpen(false)}
        >
          <div
            className="inorah-elevated w-full max-w-lg overflow-hidden rounded-3xl"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-center justify-between border-b border-slate-800 px-5 py-3.5">
              <div className="flex items-center gap-2 text-xs font-bold text-white">
                <Command className="h-4 w-4 text-emerald-400" />
                Inorah Quick Command
              </div>
              <button
                type="button"
                onClick={() => setPaletteOpen(false)}
                className="rounded-full p-1 text-slate-400 hover:bg-white/10 hover:text-white"
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            <div className="divide-y divide-slate-800/80 p-3 text-xs">
              <div className="pb-2.5">
                <div className="px-2 pb-1.5 text-[10px] font-bold uppercase tracking-wider text-slate-500">
                  Switch Workspace
                </div>
                <div className="grid grid-cols-3 gap-1.5">
                  {DESKTOP_NAV.map((item) => {
                    const Icon = item.icon;
                    return (
                      <button
                        key={item.id}
                        type="button"
                        onClick={() => {
                          setView(item.id);
                          setPaletteOpen(false);
                        }}
                        className="flex items-center gap-2 rounded-xl border border-slate-800 bg-slate-900/70 px-3 py-2.5 font-semibold text-slate-200 hover:border-emerald-500/40 hover:text-white"
                      >
                        <Icon className="h-3.5 w-3.5 text-emerald-400" />
                        <span className="truncate">{item.label}</span>
                      </button>
                    );
                  })}
                </div>
              </div>

              <div className="py-2.5">
                <div className="px-2 pb-1.5 text-[10px] font-bold uppercase tracking-wider text-slate-500">
                  Switch Domain Pack
                </div>
                <div className="grid grid-cols-2 gap-1.5">
                  {PACK_ORDER.map((name) => {
                    const meta = getPackMeta(name);
                    return (
                      <button
                        key={name}
                        type="button"
                        onClick={() => {
                          setActivePack(name);
                          setPaletteOpen(false);
                        }}
                        className={`flex items-center justify-between rounded-xl border px-3 py-2 font-semibold transition ${
                          activePack === name
                            ? "border-emerald-400/40 bg-emerald-500/15 text-emerald-200"
                            : "border-slate-800 bg-slate-900/70 text-slate-300 hover:border-slate-700"
                        }`}
                      >
                        <span className="inline-flex items-center gap-1.5">
                          <Layers className="h-3.5 w-3.5 text-emerald-400" />
                          {meta.shortLabel}
                        </span>
                        <span className="font-mono text-[10px] text-slate-400">
                          {meta.complianceTag}
                        </span>
                      </button>
                    );
                  })}
                </div>
              </div>

              <div className="flex flex-wrap gap-2 pt-2.5">
                <button
                  type="button"
                  onClick={() => {
                    void handleVerifyAudit();
                    setPaletteOpen(false);
                  }}
                  className="inline-flex flex-1 items-center justify-center gap-1.5 rounded-xl border border-emerald-500/35 bg-emerald-500/15 px-3 py-2.5 font-bold text-emerald-200 hover:bg-emerald-500/25"
                >
                  <ShieldCheck className="h-3.5 w-3.5" />
                  Verify SHA-256 Audit Chain
                </button>
                <button
                  type="button"
                  onClick={() => {
                    void handleIngestSample();
                    setPaletteOpen(false);
                  }}
                  className="inline-flex flex-1 items-center justify-center gap-1.5 rounded-xl border border-sky-500/35 bg-sky-500/15 px-3 py-2.5 font-bold text-sky-200 hover:bg-sky-500/25"
                >
                  <Database className="h-3.5 w-3.5" />
                  Re-Ingest Sample KB
                </button>
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

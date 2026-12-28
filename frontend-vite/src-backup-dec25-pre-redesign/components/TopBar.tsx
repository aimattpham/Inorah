import { useState } from "react";
import {
  Activity,
  Check,
  Command,
  Copy,
  Database,
  Layers,
  PanelRightClose,
  PanelRightOpen,
  RefreshCw,
  ShieldCheck,
  Smartphone,
  X,
  Zap,
} from "lucide-react";
import type { HealthResponse, PackSummary } from "../api";
import { getPackMeta, PACK_ORDER } from "../packMeta";

interface TopBarProps {
  health: HealthResponse | null;
  healthError: string | null;
  packs: PackSummary[];
  activePack: string;
  onSelectPack: (pack: string) => void;
  onIngestSample: () => void;
  ingesting: boolean;
  railOpen: boolean;
  onToggleRail: () => void;
  onOpenCommandPalette: () => void;
}

export function TopBar({
  health,
  healthError,
  packs,
  activePack,
  onSelectPack,
  onIngestSample,
  ingesting,
  railOpen,
  onToggleRail,
  onOpenCommandPalette,
}: TopBarProps) {
  const [mobileModalOpen, setMobileModalOpen] = useState(false);
  const [copied, setCopied] = useState(false);

  const orderedPacks =
    packs.length > 0
      ? [...packs].sort((a, b) => {
          const ia = PACK_ORDER.indexOf(a.name as (typeof PACK_ORDER)[number]);
          const ib = PACK_ORDER.indexOf(b.name as (typeof PACK_ORDER)[number]);
          return (ia === -1 ? 99 : ia) - (ib === -1 ? 99 : ib);
        })
      : PACK_ORDER.map((name) => ({
          name,
          title: getPackMeta(name).shortLabel,
          domain: name,
          description: "",
          chunks: 0,
          min_cosine: 0.2,
          categories: [],
          action_tool: "",
          loaded: false,
        }));

  const isHealthy = health?.status === "ok";
  const needsIngest = health !== null && health.chunks === 0;
  const currentOrigin =
    typeof window !== "undefined" ? window.location.origin : "";

  function copyOrigin() {
    if (typeof navigator !== "undefined" && navigator.clipboard && currentOrigin) {
      navigator.clipboard.writeText(currentOrigin).catch(() => {});
      setCopied(true);
      setTimeout(() => setCopied(false), 1800);
    }
  }

  return (
    <>
      <header className="safe-top sticky top-0 z-30 border-b border-slate-800/80 bg-[#070b14]/88 backdrop-blur-2xl">
        <div className="flex items-center justify-between gap-2 px-3.5 pb-2.5 sm:px-5">
          {/* Brand + Live Status */}
          <div className="flex min-w-0 items-center gap-3">
            <div className="flex items-center gap-2.5">
              <div className="relative flex h-9 w-9 shrink-0 items-center justify-center rounded-xl border border-emerald-400/35 bg-gradient-to-br from-emerald-500/25 via-teal-500/15 to-sky-500/20 text-emerald-300 shadow-lg shadow-emerald-950/50">
                <ShieldCheck className="h-4.5 w-4.5" />
                {isHealthy && (
                  <span className="absolute -right-0.5 -top-0.5 h-2.5 w-2.5 rounded-full border-2 border-[#070b14] bg-emerald-400" />
                )}
              </div>
              <div className="min-w-0 leading-tight">
                <div className="flex items-center gap-2">
                  <span className="text-[15px] font-bold tracking-tight text-white">
                    Inorah
                  </span>
                  <span className="hidden rounded-full border border-emerald-500/25 bg-emerald-500/10 px-2 py-0.5 font-mono text-[10px] font-semibold uppercase tracking-wider text-emerald-300 sm:inline">
                    AI Command
                  </span>
                </div>
                <p className="hidden truncate text-[11px] text-slate-400 md:block">
                  Enterprise AI Governance, Citation RAG &amp; Approval Gates
                </p>
              </div>
            </div>

            <div className="hidden h-5 w-px bg-slate-800/90 md:block" />

            {/* Live /health Telemetry Pills */}
            {healthError ? (
              <div className="flex items-center gap-1.5 rounded-full border border-rose-500/35 bg-rose-500/12 px-2.5 py-1 text-[11px] font-semibold text-rose-300">
                <span className="h-1.5 w-1.5 rounded-full bg-rose-400" />
                <span>Offline</span>
              </div>
            ) : health ? (
              <div className="flex items-center gap-1.5">
                <div className="flex items-center gap-1.5 rounded-full border border-emerald-500/30 bg-emerald-500/10 px-2.5 py-1 text-[11px] font-semibold text-emerald-300">
                  <span className="h-1.5 w-1.5 rounded-full bg-emerald-400 animate-pulse" />
                  <span className="font-mono uppercase">{health.provider}</span>
                </div>
                <div className="hidden items-center gap-1.5 rounded-full border border-slate-700/70 bg-slate-900/80 px-2.5 py-1 font-mono text-[11px] text-slate-300 tabular-nums sm:flex">
                  <Database className="h-3 w-3 text-emerald-400/80" />
                  <span>{health.chunks} chunks</span>
                </div>
                <div className="hidden items-center gap-1.5 rounded-full border border-slate-700/70 bg-slate-900/80 px-2.5 py-1 font-mono text-[11px] text-slate-400 tabular-nums lg:flex">
                  <Zap className="h-3 w-3 text-amber-400/80" />
                  <span>
                    cache {health.cache?.disabled ? "off" : `${health.cache?.entries ?? 0}`}
                  </span>
                </div>
                <div className="hidden items-center gap-1.5 rounded-full border border-slate-700/70 bg-slate-900/80 px-2.5 py-1 font-mono text-[11px] text-slate-400 tabular-nums lg:flex">
                  <Activity className="h-3 w-3 text-sky-400/80" />
                  <span>
                    traces {health.tracing?.enabled ? health.tracing.stored : "off"}
                  </span>
                </div>
              </div>
            ) : (
              <div className="flex items-center gap-1.5 rounded-full border border-slate-800 bg-slate-900/80 px-2.5 py-1 text-[11px] text-slate-400">
                <RefreshCw className="h-3 w-3 animate-spin" />
                <span>Syncing…</span>
              </div>
            )}
          </div>

          {/* Right Controls: Cmd+K, Ingest, iOS/Android Install, Telemetry */}
          <div className="flex shrink-0 items-center gap-1.5">
            <button
              type="button"
              onClick={onOpenCommandPalette}
              title="Quick Command Palette (⌘K)"
              className="hidden items-center gap-2 rounded-xl border border-slate-700/70 bg-slate-900/80 px-3 py-1.5 text-xs text-slate-300 transition hover:border-emerald-500/40 hover:text-white md:inline-flex"
            >
              <Command className="h-3.5 w-3.5 text-emerald-400" />
              <span>Quick Command</span>
              <kbd className="rounded bg-slate-800 px-1.5 py-0.5 font-mono text-[10px] text-slate-400">
                ⌘K
              </kbd>
            </button>

            {needsIngest && (
              <button
                type="button"
                onClick={onIngestSample}
                disabled={ingesting}
                className="inline-flex items-center gap-1.5 rounded-xl border border-amber-400/40 bg-amber-500/15 px-3 py-1.5 text-xs font-semibold text-amber-200 transition hover:bg-amber-500/25 disabled:opacity-50"
              >
                {ingesting ? (
                  <RefreshCw className="h-3.5 w-3.5 animate-spin" />
                ) : (
                  <Database className="h-3.5 w-3.5" />
                )}
                <span className="hidden sm:inline">
                  {ingesting ? "Ingesting…" : "Ingest KB"}
                </span>
              </button>
            )}

            <button
              type="button"
              onClick={() => setMobileModalOpen(true)}
              title="Install on iPhone & Android"
              className="inline-flex h-8 w-8 items-center justify-center rounded-xl border border-slate-700/70 bg-slate-900/80 text-slate-300 transition hover:border-emerald-500/40 hover:text-white"
            >
              <Smartphone className="h-3.5 w-3.5" />
            </button>

            <button
              type="button"
              onClick={onToggleRail}
              aria-label="Toggle telemetry rail"
              className="hidden items-center gap-1.5 rounded-xl border border-slate-700/70 bg-slate-900/80 px-2.5 py-1.5 text-xs font-medium text-slate-300 transition hover:border-slate-600 hover:text-white sm:inline-flex xl:hidden"
            >
              {railOpen ? (
                <PanelRightClose className="h-3.5 w-3.5" />
              ) : (
                <PanelRightOpen className="h-3.5 w-3.5" />
              )}
              <span>Telemetry</span>
            </button>
          </div>
        </div>

        {/* Domain Pack Pill Bar */}
        <div className="no-scrollbar flex items-center gap-2 overflow-x-auto border-t border-slate-800/70 bg-[#050911]/90 px-3.5 py-2 sm:px-5">
          <span className="inline-flex shrink-0 items-center gap-1.5 pr-1 text-[10px] font-bold uppercase tracking-wider text-slate-500">
            <Layers className="h-3 w-3 text-emerald-400/80" />
            Pack
          </span>
          <div className="flex items-center gap-1.5">
            {orderedPacks.map((pack) => {
              const meta = getPackMeta(pack.name);
              const active = pack.name === activePack;
              return (
                <button
                  key={pack.name}
                  type="button"
                  onClick={() => onSelectPack(pack.name)}
                  className={`inline-flex shrink-0 items-center gap-1.5 rounded-full border px-3 py-1 text-xs font-semibold transition ${
                    active
                      ? "border-emerald-400/45 bg-gradient-to-r from-emerald-500/20 to-teal-500/15 text-emerald-100 shadow-sm shadow-emerald-950/50"
                      : "border-slate-800/90 bg-slate-900/60 text-slate-400 hover:border-slate-700 hover:text-slate-200"
                  }`}
                >
                  <span>{meta.shortLabel}</span>
                  <span
                    className={`rounded-full px-1.5 py-0 font-mono text-[9.5px] font-bold ${
                      active
                        ? "bg-emerald-400/20 text-emerald-300"
                        : "bg-slate-800/90 text-slate-500"
                    }`}
                  >
                    {meta.complianceTag}
                  </span>
                </button>
              );
            })}
          </div>
        </div>
      </header>

      {/* Install on iPhone / Android Modal */}
      {mobileModalOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4 backdrop-blur-md">
          <div className="inorah-elevated w-full max-w-md rounded-3xl p-6 space-y-4">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2 text-sm font-bold text-white">
                <Smartphone className="h-4 w-4 text-emerald-400" />
                Install Inorah on iPhone &amp; Android
              </div>
              <button
                type="button"
                onClick={() => setMobileModalOpen(false)}
                className="rounded-full p-1.5 text-slate-400 hover:bg-white/10 hover:text-white"
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            <p className="text-xs leading-relaxed text-slate-300">
              Connect your iPhone or Android to the same Wi-Fi network as your
              MacBook, open the LAN URL printed by{" "}
              <span className="font-semibold text-white">Inorah.app</span>, and
              install it to your Home Screen for a full-screen native experience.
            </p>

            {currentOrigin && (
              <div className="flex items-center gap-2 rounded-2xl border border-slate-700/80 bg-black/40 p-2.5">
                <code className="flex-1 truncate text-xs text-emerald-300">
                  {currentOrigin}
                </code>
                <button
                  type="button"
                  onClick={copyOrigin}
                  className="inline-flex items-center gap-1 rounded-xl bg-white/10 px-3 py-1.5 text-xs font-semibold text-white hover:bg-white/20"
                >
                  {copied ? (
                    <>
                      <Check className="h-3.5 w-3.5 text-emerald-400" />
                      Copied
                    </>
                  ) : (
                    <>
                      <Copy className="h-3.5 w-3.5" />
                      Copy
                    </>
                  )}
                </button>
              </div>
            )}

            <div className="space-y-2 rounded-2xl border border-slate-800 bg-slate-900/60 p-3.5 text-xs text-slate-300">
              <div>
                <span className="font-bold text-white">iOS (Safari):</span> Tap
                Share →{" "}
                <span className="text-emerald-300">Add to Home Screen</span>.
              </div>
              <div>
                <span className="font-bold text-white">Android (Chrome):</span>{" "}
                Tap Menu (⋮) →{" "}
                <span className="text-sky-300">Install App</span>.
              </div>
            </div>
          </div>
        </div>
      )}
    </>
  );
}

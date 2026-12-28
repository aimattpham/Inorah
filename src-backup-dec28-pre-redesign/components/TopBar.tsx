import { useState, useEffect } from "react";
import {
  Check, Command, Copy, Database, GitBranch, Layers, MessageSquareText,
  Moon, PanelRightClose, PanelRightOpen, RefreshCw, ShieldCheck, Smartphone, Sun, X,
} from "lucide-react";
import type { HealthResponse } from "../api";
import { getPackMeta, PACK_ORDER } from "../packMeta";

export type TopBarView = "copilot" | "operations" | "governance";

const VIEW_TABS: { id: TopBarView; label: string; icon: typeof ShieldCheck }[] = [
  { id: "copilot", label: "Policy Copilot", icon: MessageSquareText },
  { id: "operations", label: "Case & Claims Triage", icon: GitBranch },
  { id: "governance", label: "Compliance & Audit", icon: ShieldCheck },
];

interface TopBarProps {
  view: TopBarView;
  onSelectView: (view: TopBarView) => void;
  health: HealthResponse | null;
  healthError: string | null;
  activePack: string;
  onSelectPack: (pack: string) => void;
  onIngestSample: () => void;
  ingesting: boolean;
  railOpen: boolean;
  onToggleRail: () => void;
  onOpenCommandPalette: () => void;
}

export function TopBar({
  view, onSelectView, health, healthError, activePack, onSelectPack,
  onIngestSample, ingesting, railOpen, onToggleRail, onOpenCommandPalette,
}: TopBarProps) {
  const [installOpen, setInstallOpen] = useState(false);
  const [copied, setCopied] = useState(false);
  const [copyError, setCopyError] = useState(false);
  const [dark, setDark] = useState(() => document.documentElement.classList.contains("dark"));

  useEffect(() => {
    document.documentElement.classList.toggle("dark", dark);
    try { localStorage.setItem("inorah-theme", dark ? "dark" : "light"); } catch { /* storage unavailable */ }
  }, [dark]);
  useEffect(() => {
    const close = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        setInstallOpen(false);
      }
    };
    window.addEventListener("keydown", close);
    return () => window.removeEventListener("keydown", close);
  }, []);

  async function copyOrigin() {
    try {
      await navigator.clipboard.writeText(window.location.origin);
      setCopied(true);
      setCopyError(false);
      window.setTimeout(() => setCopied(false), 1800);
    } catch { setCopyError(true); }
  }

  return (
    <>
      <header className="safe-top sticky top-0 z-30 border-b border-[var(--line)] bg-[var(--surface)]">
        <div className="flex flex-wrap items-center justify-between gap-3 px-4 py-3 sm:px-6">
          <div className="topbar-brand flex min-w-0 items-center gap-3">
            <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-[var(--accent)] text-white">
              <ShieldCheck className="h-5 w-5" aria-hidden="true" />
            </div>
            <div className="min-w-0">
              <div className="text-lg font-bold tracking-tight text-[var(--ink)]">Inorah</div>
              <p className="text-xs text-[var(--muted)]">Governed AI · Financial &amp; Insurance Operations</p>
            </div>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <span className="rounded-full border border-[var(--line)] px-2.5 py-1 text-xs text-[var(--muted)]" role="status">
              {healthError ? "Backend offline" : health ? `● ${health.provider}` : "Connecting…"}
            </span>
            <button type="button" className="rounded-md border border-[var(--line)] p-2 text-[var(--ink-2)]" onClick={onOpenCommandPalette} title="Quick command" aria-label="Quick command"><Command className="h-4 w-4" /></button>
            <button type="button" className="rounded-md border border-[var(--line)] p-2 text-[var(--ink-2)]" onClick={() => setDark(v => !v)} aria-label={dark ? "Switch to light mode" : "Switch to dark mode"}>{dark ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}</button>
            <button type="button" className="rounded-md border border-[var(--line)] p-2 text-[var(--ink-2)]" onClick={() => setInstallOpen(true)} aria-label="Install Inorah" title="Install Inorah"><Smartphone className="h-4 w-4" /></button>
            <button type="button" onClick={onToggleRail} aria-label="Toggle governance rail" className="hidden items-center gap-1.5 rounded-md border border-[var(--line)] p-2 text-xs text-[var(--ink-2)] sm:inline-flex xl:hidden">{railOpen ? <PanelRightClose className="h-4 w-4" /> : <PanelRightOpen className="h-4 w-4" />} Governance</button>
            {health?.chunks === 0 && <button type="button" disabled={ingesting} onClick={onIngestSample} className="inline-flex items-center gap-1.5 rounded-md border border-[var(--line)] px-2 py-1.5 text-xs text-[var(--ink)]">{ingesting ? <RefreshCw className="h-4 w-4 animate-spin" /> : <Database className="h-4 w-4" />} Ingest sample KB</button>}
          </div>
        </div>
        <div className="flex flex-wrap items-center justify-between gap-2 border-t border-[var(--line)] px-4 sm:px-6">
          <nav aria-label="Workspace views" className="flex flex-wrap items-center gap-1">
            {VIEW_TABS.map(({ id, label, icon: Icon }) => <button key={id} type="button" onClick={() => onSelectView(id)} aria-current={view === id ? "page" : undefined} className={`inline-flex items-center gap-2 border-b-2 px-2 py-3 text-xs font-semibold sm:px-3 sm:text-sm ${view === id ? "border-[var(--accent)] text-[var(--accent)]" : "border-transparent text-[var(--muted)] hover:text-[var(--ink)]"}`}><Icon className="h-4 w-4 shrink-0" />{label}</button>)}
          </nav>
          <div role="group" aria-label="Industry workspace" className="pack-switcher relative flex flex-wrap items-center gap-2 py-2">
            <Layers className="h-4 w-4 text-[var(--muted)]" />
            {PACK_ORDER.map(name => <button key={name} type="button" aria-pressed={activePack === name} onClick={() => onSelectPack(name)} className={`rounded-md border px-2.5 py-1.5 text-xs font-semibold ${activePack === name ? "border-[var(--accent-line)] bg-[var(--accent-soft)] text-[var(--accent)]" : "border-[var(--line)] text-[var(--ink-2)]"}`}>{getPackMeta(name).shortLabel}</button>)}
          </div>
        </div>
      </header>
      {installOpen && <div className="fixed inset-0 z-50 flex items-center justify-center bg-[var(--scrim)] p-4" onClick={() => setInstallOpen(false)}>
        <section role="dialog" aria-modal="true" aria-label="Install Inorah" className="inorah-elevated w-full max-w-md space-y-4 rounded-xl p-6" onClick={e => e.stopPropagation()}>
          <div className="flex items-center justify-between"><h2 className="font-semibold text-[var(--ink)]">Install Inorah</h2><button type="button" onClick={() => setInstallOpen(false)} aria-label="Close install dialog"><X className="h-4 w-4" /></button></div>
          <p className="text-sm text-[var(--ink-2)]">Open this address on your device. In Safari, use Share → Add to Home Screen. In Chrome, use the menu → Install App when available.</p>
          <div className="flex items-center gap-2"><code className="min-w-0 flex-1 break-all text-xs">{window.location.origin}</code><button type="button" onClick={() => void copyOrigin()} className="inline-flex items-center gap-1 rounded-md border border-[var(--line)] px-3 py-1.5 text-xs">{copied ? <Check className="h-4 w-4" /> : <Copy className="h-4 w-4" />}{copied ? "Copied" : "Copy"}</button></div>
          {copyError && <p role="alert" className="text-xs text-[var(--danger)]">Clipboard unavailable. Select and copy the address above.</p>}
        </section>
      </div>}
    </>
  );
}

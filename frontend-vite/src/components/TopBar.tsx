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

  const viewLabel = VIEW_TABS.find(t => t.id === view)?.label ?? "Workspace";
  return (
    <>
      <header className="topbar safe-top">
        <div className="topbar-row">
          <div className="mobile-brand">
            <div className="mobile-mark"><ShieldCheck className="h-4 w-4" aria-hidden="true" /></div>
            <div>
              <div className="text-[15px] font-bold tracking-tight text-[var(--ink)]">Inorah</div>
              <div className="text-[11px] text-[var(--muted)]">Governed AI Operations</div>
            </div>
          </div>
          <nav aria-label="Breadcrumb" className="breadcrumb hidden lg:flex">
            <span>Inorah</span><span aria-hidden="true">/</span><strong>{viewLabel}</strong>
            <span aria-hidden="true">·</span><span>{getPackMeta(activePack).shortLabel}</span>
          </nav>
          <div className="ml-auto flex flex-wrap items-center gap-2">
            <span className="health-pill" role="status">
              <span className={`health-dot ${healthError ? "off" : health ? "" : "wait"}`} aria-hidden="true" />
              {healthError ? "Backend offline" : health ? `Backend online · ${health.provider}` : "Connecting to backend…"}
            </span>
            <div role="group" aria-label="Industry workspace" className="pack-segmented">
              {PACK_ORDER.map(name => <button key={name} type="button" aria-pressed={activePack === name} onClick={() => onSelectPack(name)}>{getPackMeta(name).shortLabel}</button>)}
            </div>
            <button type="button" className="utility-btn" onClick={onOpenCommandPalette} title="Quick command" aria-label="Quick command"><Command className="h-4 w-4" /><span className="hidden sm:inline">Quick command</span><kbd>⌘K</kbd></button>
            <button type="button" className="utility-btn" onClick={() => setDark(v => !v)} aria-label={dark ? "Switch to light mode" : "Switch to dark mode"} title={dark ? "Light mode" : "Dark mode"}>{dark ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}</button>
            <button type="button" className="utility-btn" onClick={() => setInstallOpen(true)} aria-label="Install Inorah" title="Install Inorah"><Smartphone className="h-4 w-4" /></button>
            <button type="button" onClick={onToggleRail} aria-label="Toggle governance rail" className="utility-btn rail-toggle-btn">{railOpen ? <PanelRightClose className="h-4 w-4" /> : <PanelRightOpen className="h-4 w-4" />}<span className="hidden sm:inline">Governance</span></button>
            {health?.chunks === 0 && <button type="button" disabled={ingesting} onClick={onIngestSample} className="utility-btn">{ingesting ? <RefreshCw className="h-4 w-4 animate-spin" /> : <Database className="h-4 w-4" />} Ingest sample KB</button>}
          </div>
        </div>
        <nav aria-label="Workspace views" className="flex items-center gap-1 overflow-x-auto px-3 lg:hidden">
          {VIEW_TABS.map(({ id, label, icon: Icon }) => <button key={id} type="button" onClick={() => onSelectView(id)} aria-current={view === id ? "page" : undefined} className={`inline-flex shrink-0 items-center gap-2 border-b-2 px-2.5 py-2.5 text-[13px] font-semibold ${view === id ? "border-[var(--accent)] text-[var(--accent)]" : "border-transparent text-[var(--muted)] hover:text-[var(--ink)]"}`}><Icon className="h-4 w-4 shrink-0" />{label}</button>)}
        </nav>
      </header>
      {installOpen && <div className="fixed inset-0 z-50 flex items-center justify-center bg-[var(--scrim)] p-4" onClick={() => setInstallOpen(false)}>
        <section role="dialog" aria-modal="true" aria-label="Install Inorah" className="inorah-elevated w-full max-w-md space-y-4 p-6" onClick={e => e.stopPropagation()}>
          <div className="flex items-center justify-between"><h2 className="font-semibold text-[var(--ink)]">Install Inorah</h2><button type="button" onClick={() => setInstallOpen(false)} aria-label="Close install dialog"><X className="h-4 w-4" /></button></div>
          <p className="text-sm text-[var(--ink-2)]">Open this address on your device. In Safari, use Share → Add to Home Screen. In Chrome, use the menu → Install App when available.</p>
          <div className="flex items-center gap-2"><code className="min-w-0 flex-1 break-all text-xs">{window.location.origin}</code><button type="button" onClick={() => void copyOrigin()} className="inline-flex items-center gap-1 rounded-md border border-[var(--line)] px-3 py-1.5 text-xs">{copied ? <Check className="h-4 w-4" /> : <Copy className="h-4 w-4" />}{copied ? "Copied" : "Copy"}</button></div>
          {copyError && <p role="alert" className="text-xs text-[var(--danger)]">Clipboard unavailable. Select and copy the address above.</p>}
        </section>
      </div>}
    </>
  );
}

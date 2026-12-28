import { useEffect, useRef, useState } from "react";
import {
  Camera,
  CheckCircle2,
  Download,
  GitCompare,
  MessageSquare,
  Mic,
  MicOff,
  Music,
  Play,
  RotateCcw,
  ShieldAlert,
  Square,
  Volume2,
  XCircle,
} from "lucide-react";
import {
  wbCancelRun,
  wbCompareRuns,
  wbCreateWorkflowVersion,
  wbDecideApproval,
  wbDiffWorkflows,
  wbGetProject,
  wbReplayRun,
  wbStreamRunChat,
  wbUpdateAudio,
  type AudioCue,
  type RunChatCommitted,
  type RunDossier,
  type WorkbenchProject,
  type WorkbenchRun,
} from "../workbenchApi";

interface RunReviewViewProps {
  dossier: RunDossier | null;
  allRuns: WorkbenchRun[];
  onSelectRun: (runId: string) => void;
  onDossierUpdated: (dossier: RunDossier) => void;
}

type RunTab = "timeline" | "evidence" | "workflow" | "audio";

interface FrameRecord {
  frame_id: string;
  timestamp_ms: number;
  camera_id: string;
  lighting_lux: number;
  sensor_status: string;
  classification: string;
  confidence: number;
  bbox: number[] | null;
  summary: string;
  svg_data_uri: string | null;
}

export function RunReviewView({
  dossier,
  allRuns,
  onSelectRun,
  onDossierUpdated,
}: RunReviewViewProps) {
  const [tab, setTab] = useState<RunTab>("timeline");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [selectedFrameId, setSelectedFrameId] = useState<string>("frame-002");
  const [selectedStepSeq, setSelectedStepSeq] = useState<number | null>(null);

  // Streaming conversation + Push-to-Talk voice state
  const [question, setQuestion] = useState("What defects or ambiguous frames need review?");
  const [provisionalText, setProvisionalText] = useState("");
  const [chatHistory, setChatHistory] = useState<RunChatCommitted[]>([]);
  const [synthVoice, setSynthVoice] = useState(true);
  const [listening, setListening] = useState(false);
  const [voiceNote, setVoiceNote] = useState<string>("Text ready; push-to-talk uses browser SpeechRecognition when available.");
  const abortRef = useRef<AbortController | null>(null);
  const audioElRef = useRef<HTMLAudioElement | null>(null);

  // Workflow revision editor + diff + run comparison
  const [projectDetail, setProjectDetail] = useState<WorkbenchProject | null>(null);
  const [draftLabel, setDraftLabel] = useState("v2 — Tightened Prompt & Threshold");
  const [draftPrompt, setDraftPrompt] = useState("");
  const [draftSystem, setDraftSystem] = useState("");
  const [diffResult, setDiffResult] = useState<string[] | null>(null);
  const [compareTargetId, setCompareTargetId] = useState<string>("");
  const [compareResult, setCompareResult] = useState<Record<string, unknown> | null>(null);

  // Audio cue sheet editor
  const [cues, setCues] = useState<AudioCue[]>([]);
  const [audioNotice, setAudioNotice] = useState<string | null>(null);

  useEffect(() => {
    if (!dossier) return;
    setError(null);
    setChatHistory([]);
    setProvisionalText("");
    setDiffResult(null);
    setCompareResult(null);
    setAudioNotice(null);
    setDraftPrompt(dossier.workflow_version?.prompt_template ?? "");
    setDraftSystem(dossier.workflow_version?.system_instructions ?? "");
    const latestJob = dossier.audio_jobs[0];
    setCues(latestJob?.cue_sheet?.cues ?? []);
    wbGetProject(dossier.project.id)
      .then((r) => setProjectDetail(r.project))
      .catch(() => setProjectDetail(null));
  }, [dossier?.run.id]);

  if (!dossier) {
    return (
      <div className="governance-workspace">
        <div className="empty-state">
          <h2>No active run selected</h2>
          <p>Launch the flagship Visual Inspection Run or select any existing run from the Projects tab.</p>
        </div>
      </div>
    );
  }

  const run = dossier.run;
  const sensorArtifact = dossier.artifacts.find((a) => a.artifact_type === "sensor_sequence");
  const frames: FrameRecord[] = ((sensorArtifact?.data?.frames as FrameRecord[]) ?? []);
  const activeFrame = frames.find((f) => f.frame_id === selectedFrameId) ?? frames[0] ?? null;
  const reportArtifact = dossier.artifacts.find((a) => a.artifact_type === "inspection_report");
  const scorecardArtifact = dossier.artifacts.find((a) => a.artifact_type === "eval_scorecard");
  const mediaManifest = dossier.artifacts.find((a) => a.artifact_type === "media_sync_manifest");
  const latestAudioJob = dossier.audio_jobs[0] ?? null;

  const handleApproval = async (approvalId: string, sha256: string, approve: boolean) => {
    setBusy(true);
    setError(null);
    try {
      await wbDecideApproval(run.id, approvalId, {
        approve,
        expected_payload_sha256: sha256,
        actor: "reviewer",
        decision_note: approve
          ? "Approved simulated review queue entry after frame evidence verification."
          : "Rejected by reviewer.",
      });
      onSelectRun(run.id);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  };

  const handleCancel = async () => {
    setBusy(true);
    setError(null);
    try {
      await wbCancelRun(run.id);
      onSelectRun(run.id);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  };

  const handleReplay = async (nextMode?: "baseline" | "optimized") => {
    setBusy(true);
    setError(null);
    try {
      const next = await wbReplayRun(run.id, nextMode ? { mode: nextMode } : {});
      onDossierUpdated(next);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  };

  const handleAskStream = async (e?: React.FormEvent) => {
    e?.preventDefault();
    if (!question.trim()) return;
    abortRef.current?.abort();
    const ctrl = new AbortController();
    abortRef.current = ctrl;
    setProvisionalText("");
    setError(null);
    try {
      await wbStreamRunChat(
        run.id,
        {
          question: question.trim(),
          synthesize_audio: synthVoice,
          selected_frame_id: activeFrame?.frame_id ?? null,
        },
        (delta) => setProvisionalText((prev) => prev + delta),
        (committed) => {
          setProvisionalText("");
          setChatHistory((prev) => [committed, ...prev]);
        },
        ctrl.signal,
      );
    } catch (err) {
      if ((err as Error).name !== "AbortError") {
        setError(err instanceof Error ? err.message : String(err));
      }
    }
  };

  const handleStopVoice = () => {
    abortRef.current?.abort();
    if (audioElRef.current) {
      audioElRef.current.pause();
      audioElRef.current.currentTime = 0;
    }
  };

  const handlePushToTalk = () => {
    const win = window as unknown as {
      SpeechRecognition?: new () => {
        lang: string;
        interimResults: boolean;
        onresult: ((ev: { results: ArrayLike<ArrayLike<{ transcript: string }>> }) => void) | null;
        onerror: (() => void) | null;
        onend: (() => void) | null;
        start: () => void;
      };
      webkitSpeechRecognition?: new () => {
        lang: string;
        interimResults: boolean;
        onresult: ((ev: { results: ArrayLike<ArrayLike<{ transcript: string }>> }) => void) | null;
        onerror: (() => void) | null;
        onend: (() => void) | null;
        start: () => void;
      };
    };
    const SR = win.SpeechRecognition || win.webkitSpeechRecognition;
    if (!SR) {
      setVoiceNote("Browser SpeechRecognition API unavailable in this WebView; text input and local WAV playback remain active.");
      return;
    }
    const rec = new SR();
    rec.lang = "en-US";
    rec.interimResults = false;
    setListening(true);
    setVoiceNote("Listening… speak your question about this run.");
    rec.onresult = (ev) => {
      const transcript = ev.results?.[0]?.[0]?.transcript ?? "";
      if (transcript) {
        setQuestion(transcript);
        setVoiceNote(`Transcribed: "${transcript}"`);
      }
    };
    rec.onerror = () => {
      setListening(false);
      setVoiceNote("Microphone capture unavailable or denied; text Q&A remains active.");
    };
    rec.onend = () => setListening(false);
    rec.start();
  };

  const handlePublishWorkflow = async () => {
    setBusy(true);
    setError(null);
    try {
      const created = await wbCreateWorkflowVersion(dossier.project.id, {
        label: draftLabel.trim() || "New Revision",
        prompt_template: draftPrompt,
        system_instructions: draftSystem,
        activate: true,
      });
      const prevId = dossier.workflow_version?.id;
      if (prevId) {
        const diff = await wbDiffWorkflows(prevId, created.workflow_version.id);
        setDiffResult(diff.prompt_diff.length ? diff.prompt_diff : ["No prompt lines changed."]);
      }
      const proj = await wbGetProject(dossier.project.id);
      setProjectDetail(proj.project);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  };

  const handleCompare = async () => {
    if (!compareTargetId) return;
    setBusy(true);
    setError(null);
    try {
      const cmp = await wbCompareRuns(compareTargetId, run.id);
      setCompareResult(cmp as unknown as Record<string, unknown>);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  };

  const handleRenderAudio = async (provider: "offline_procedural_fixture" | "live_sound_gen") => {
    setBusy(true);
    setAudioNotice(null);
    setError(null);
    try {
      const res = await wbUpdateAudio(run.id, {
        cues,
        requested_provider: provider,
      });
      if (res.audio_job.status === "failed") {
        setAudioNotice(res.audio_job.error_message || "Live sound provider unavailable; previous cues preserved.");
      } else {
        setAudioNotice(`Rendered ${res.audio_job.provider_mode} (${res.audio_job.cue_sheet.total_duration_ms}ms).`);
      }
      onSelectRun(run.id);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  };

  const handleDownloadManifest = () => {
    const payload = mediaManifest?.data ?? { run_id: run.id, cue_sheet: latestAudioJob?.cue_sheet };
    const blob = new Blob([JSON.stringify(payload, null, 2)], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `${run.id}_media_sync_manifest.json`;
    a.click();
    URL.revokeObjectURL(url);
  };

  const selectedEvent =
    dossier.events.find((e) => e.seq === selectedStepSeq) ?? dossier.events[dossier.events.length - 1] ?? null;

  return (
    <div className="governance-workspace">
      <div className="workspace-header">
        <div>
          <span className="workspace-kicker">{dossier.project.name} · {run.id}</span>
          <h1 className="workspace-title">Run &amp; Review Dossier</h1>
          <p className="workspace-description">
            Target: <strong className="mono">{run.target_id}</strong> · Mode: <strong className="mono">{run.mode}</strong> · Seed: <strong className="mono">{run.seed}</strong> · Tokens: <strong className="mono">{run.usage?.tokens ?? 0}</strong>
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <span
            className={`status-chip ${
              run.status === "completed"
                ? "verified"
                : run.status === "awaiting_approval"
                  ? "pending"
                  : run.status === "failed" || run.status === "timed_out"
                    ? "blocked"
                    : "neutral"
            }`}
          >
            {run.status}
          </span>
          {(run.status === "running" || run.status === "awaiting_approval") && (
            <button type="button" className="secondary-control" disabled={busy} onClick={handleCancel}>
              <XCircle className="w-4 h-4" />
              Cancel
            </button>
          )}
          <button type="button" className="secondary-control" disabled={busy} onClick={() => handleReplay()}>
            <RotateCcw className="w-4 h-4" />
            Replay
          </button>
        </div>
      </div>

      {error && <div className="inline-error">{error}</div>}
      {run.error_message && (
        <div className="integrity-banner blocked">
          <ShieldAlert className="w-4 h-4" />
          <span>{run.error_message}</span>
        </div>
      )}

      {/* Run Sub-Navigation */}
      <div className="segmented mb-4" role="tablist" aria-label="Run dossier sections">
        <button type="button" aria-pressed={tab === "timeline"} onClick={() => setTab("timeline")}>
          <CheckCircle2 className="w-4 h-4" />
          Timeline &amp; Approval ({dossier.events.length})
        </button>
        <button type="button" aria-pressed={tab === "evidence"} onClick={() => setTab("evidence")}>
          <Camera className="w-4 h-4" />
          Evidence &amp; Voice/Chat ({frames.length})
        </button>
        <button type="button" aria-pressed={tab === "workflow"} onClick={() => setTab("workflow")}>
          <GitCompare className="w-4 h-4" />
          Workflow &amp; Eval
        </button>
        <button type="button" aria-pressed={tab === "audio"} onClick={() => setTab("audio")}>
          <Music className="w-4 h-4" />
          Audio Cue Sheet ({cues.length})
        </button>
      </div>

      {/* TAB 1: TIMELINE & APPROVAL */}
      {tab === "timeline" && (
        <>
          {dossier.approvals.length > 0 && (
            <section className="workspace-card">
              <div className="panel-heading">
                <div className="icon-heading">
                  <ShieldAlert className="w-5 h-5" />
                  <h2>Human Approval Gate</h2>
                </div>
                <span className="status-chip pending">Separated Proposal vs Dispatch</span>
              </div>

              {dossier.approvals.map((ap) => (
                <div key={ap.id} className="approval-gate mb-3">
                  <div className="flex flex-wrap items-center justify-between gap-2 mb-2">
                    <div>
                      <strong className="mono">{ap.action_type}</strong> → queue <span className="mono">{ap.target_queue}</span>
                    </div>
                    <span className={`status-chip ${ap.status === "approved" ? "verified" : ap.status === "pending" ? "pending" : "blocked"}`}>
                      {ap.status}
                    </span>
                  </div>
                  <div className="hash-value mb-2">payload_sha256: {ap.payload_sha256}</div>
                  <pre className="mono text-xs overflow-x-auto p-2 rounded" style={{ background: "var(--surface)" }}>
                    {JSON.stringify(ap.proposed_payload, null, 2)}
                  </pre>

                  {ap.status === "pending" && (
                    <div className="flex flex-wrap gap-2 mt-3">
                      <button
                        type="button"
                        className="primary-control"
                        disabled={busy}
                        onClick={() => handleApproval(ap.id, ap.payload_sha256, true)}
                      >
                        <CheckCircle2 className="w-4 h-4" />
                        Approve &amp; Dispatch Queue Entry
                      </button>
                      <button
                        type="button"
                        className="secondary-control"
                        disabled={busy}
                        onClick={() => handleApproval(ap.id, ap.payload_sha256, false)}
                      >
                        <XCircle className="w-4 h-4" />
                        Reject
                      </button>
                    </div>
                  )}

                  {ap.executed_result && (
                    <div className="mt-2 text-xs mono" style={{ color: "var(--success)" }}>
                      Dispatched: {JSON.stringify(ap.executed_result)}
                    </div>
                  )}
                </div>
              ))}
            </section>
          )}

          <section className="workspace-card">
            <div className="panel-heading">
              <h2>Durable Run Timeline</h2>
              <span className="muted-note" style={{ margin: 0 }}>Click any step to inspect payload</span>
            </div>
            <div className="grid gap-4 lg:grid-cols-2">
              <div className="table-scroll" style={{ marginTop: 0 }}>
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>#</th>
                      <th>Stage</th>
                      <th>Event</th>
                    </tr>
                  </thead>
                  <tbody>
                    {dossier.events.map((ev) => (
                      <tr
                        key={ev.seq}
                        onClick={() => setSelectedStepSeq(ev.seq)}
                        style={{ cursor: "pointer" }}
                      >
                        <td className="mono">{ev.seq}</td>
                        <td className="mono">{ev.stage}</td>
                        <td><strong>{ev.event_type}</strong></td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>

              <div className="trace-inspector" style={{ marginTop: 0 }}>
                <h3 className="mb-2">
                  Step Inspector {selectedEvent ? `(#${selectedEvent.seq} · ${selectedEvent.event_type})` : ""}
                </h3>
                <pre className="mono text-xs overflow-x-auto">
                  {JSON.stringify(selectedEvent?.payload ?? {}, null, 2)}
                </pre>
              </div>
            </div>
          </section>
        </>
      )}

      {/* TAB 2: EVIDENCE & STREAMING VOICE/CHAT */}
      {tab === "evidence" && (
        <div className="grid gap-4 lg:grid-cols-2">
          <section className="workspace-card">
            <div className="panel-heading">
              <div className="icon-heading">
                <Camera className="w-5 h-5" />
                <h2>Sensor Frame Evidence</h2>
              </div>
              <span className="status-chip verified">Actuation Isolated</span>
            </div>

            {frames.length === 0 ? (
              <p className="muted-note">This run has no camera frames (text/audio/benchmark project).</p>
            ) : (
              <>
                <div className="chip-list mb-3">
                  {frames.map((f) => (
                    <button
                      key={f.frame_id}
                      type="button"
                      className="demo-chip"
                      style={
                        activeFrame?.frame_id === f.frame_id
                          ? { background: "var(--frame)", color: "#fff" }
                          : undefined
                      }
                      onClick={() => setSelectedFrameId(f.frame_id)}
                    >
                      {f.frame_id} ({f.classification})
                    </button>
                  ))}
                </div>

                {activeFrame && (
                  <div className="citation-detail">
                    {activeFrame.svg_data_uri ? (
                      <img
                        src={activeFrame.svg_data_uri}
                        alt={activeFrame.frame_id}
                        style={{ width: "100%", borderRadius: 8, border: "1.5px solid var(--frame)" }}
                      />
                    ) : (
                      <div className="integrity-banner blocked">
                        Frame {activeFrame.frame_id} is absent from sensor buffer (explicit uncertainty).
                      </div>
                    )}
                    <div className="mt-3 text-xs mono">
                      <strong>{activeFrame.frame_id}</strong> · t={activeFrame.timestamp_ms}ms · {activeFrame.lighting_lux} lux · conf={activeFrame.confidence}
                    </div>
                    <p className="muted-note" style={{ color: "var(--ink-2)" }}>
                      {activeFrame.summary}
                    </p>
                  </div>
                )}
              </>
            )}

            {reportArtifact && (
              <div className="mt-3 text-xs" style={{ color: "var(--ink-2)" }}>
                <strong>Summary:</strong> {String(reportArtifact.data.summary ?? "")}
              </div>
            )}
          </section>

          <section className="workspace-card">
            <div className="panel-heading">
              <div className="icon-heading">
                <MessageSquare className="w-5 h-5" />
                <h2>Streaming Run Conversation &amp; Voice</h2>
              </div>
              <button type="button" className="secondary-control" style={{ minHeight: 30, padding: "4px 8px" }} onClick={handleStopVoice}>
                <Square className="w-3.5 h-3.5" />
                Stop
              </button>
            </div>

            <form onSubmit={handleAskStream} className="grid gap-2">
              <textarea
                className="field"
                rows={2}
                value={question}
                onChange={(e) => setQuestion(e.target.value)}
                placeholder="Ask about defects, glare, approvals, or metrics in this run…"
              />
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex flex-wrap items-center gap-2">
                  <button type="button" className="secondary-control" onClick={handlePushToTalk}>
                    {listening ? <MicOff className="w-4 h-4" /> : <Mic className="w-4 h-4" />}
                    {listening ? "Listening…" : "Push-to-Talk"}
                  </button>
                  <label className="flex items-center gap-1.5 text-xs font-semibold">
                    <input
                      type="checkbox"
                      checked={synthVoice}
                      onChange={(e) => setSynthVoice(e.target.checked)}
                    />
                    Voice Audio Reply
                  </label>
                </div>
                <button type="submit" className="primary-control">
                  Ask Run
                </button>
              </div>
              <p className="muted-note" style={{ margin: 0 }}>{voiceNote}</p>
            </form>

            {provisionalText && (
              <div className="integrity-banner pending mt-3">
                <span><strong>Streaming (provisional):</strong> {provisionalText}</span>
              </div>
            )}

            <div className="grid gap-3 mt-3">
              {chatHistory.map((turn, idx) => (
                <div key={idx} className="citation-detail">
                  <div className="text-xs font-bold mb-1">Q: {turn.question}</div>
                  <div className="text-sm mb-2">{turn.answer}</div>
                  <div className="chip-list mb-2">
                    {turn.citations.map((c, ci) => (
                      <button
                        key={ci}
                        type="button"
                        className="citation-pill"
                        onClick={() => c.frame_id && setSelectedFrameId(c.frame_id)}
                      >
                        {c.frame_id ?? c.label}
                      </button>
                    ))}
                  </div>
                  <div className="mono text-xs" style={{ color: "var(--muted)" }}>
                    latency={turn.latency_ms}ms
                    {turn.eos_to_first_audio_ms !== null ? ` · eos_to_first_audio=${turn.eos_to_first_audio_ms}ms` : ""}
                  </div>
                  {turn.audio_wav_base64 && (
                    <div className="mt-2 flex items-center gap-2">
                      <Volume2 className="w-4 h-4" />
                      <audio
                        ref={idx === 0 ? audioElRef : undefined}
                        controls
                        src={`data:audio/wav;base64,${turn.audio_wav_base64}`}
                        style={{ height: 32, width: "100%" }}
                      />
                    </div>
                  )}
                </div>
              ))}
            </div>
          </section>
        </div>
      )}

      {/* TAB 3: WORKFLOW EDITOR, DIFF, EVAL SCORECARD & RUN COMPARISON */}
      {tab === "workflow" && (
        <div className="grid gap-4">
          <section className="workspace-card">
            <div className="panel-heading">
              <h2>Workflow Revision Editor ({dossier.workflow_version?.label ?? "v1"})</h2>
              <span className="mono text-xs">{projectDetail?.workflow_versions?.length ?? 1} revision(s)</span>
            </div>
            <div className="grid gap-3">
              <div>
                <label className="field-label">New Revision Label</label>
                <input className="field" value={draftLabel} onChange={(e) => setDraftLabel(e.target.value)} />
              </div>
              <div>
                <label className="field-label">Prompt Template</label>
                <textarea className="field mono" rows={3} value={draftPrompt} onChange={(e) => setDraftPrompt(e.target.value)} />
              </div>
              <div>
                <label className="field-label">System Instructions</label>
                <textarea className="field mono" rows={2} value={draftSystem} onChange={(e) => setDraftSystem(e.target.value)} />
              </div>
              <div className="flex flex-wrap gap-2">
                <button type="button" className="primary-control" disabled={busy} onClick={handlePublishWorkflow}>
                  Publish Revision &amp; Diff
                </button>
                <button type="button" className="secondary-control" disabled={busy} onClick={() => handleReplay("baseline")}>
                  Replay as Baseline
                </button>
                <button type="button" className="secondary-control" disabled={busy} onClick={() => handleReplay("optimized")}>
                  Replay as Optimized
                </button>
              </div>
              {diffResult && (
                <pre className="hash-value" style={{ whiteSpace: "pre-wrap" }}>
                  {diffResult.join("\n")}
                </pre>
              )}
            </div>
          </section>

          <section className="workspace-card">
            <div className="panel-heading">
              <h2>Eval Scorecard &amp; Run-vs-Baseline Comparison</h2>
            </div>
            {scorecardArtifact ? (
              <pre className="hash-value mb-3" style={{ whiteSpace: "pre-wrap" }}>
                {JSON.stringify(scorecardArtifact.data, null, 2)}
              </pre>
            ) : (
              <p className="muted-note">No eval scorecard attached to this run.</p>
            )}

            <div className="filter-row">
              <select
                aria-label="Baseline run to compare"
                value={compareTargetId}
                onChange={(e) => setCompareTargetId(e.target.value)}
              >
                <option value="">Select baseline run to compare…</option>
                {allRuns
                  .filter((r) => r.id !== run.id)
                  .map((r) => (
                    <option key={r.id} value={r.id}>
                      {r.id} ({r.mode}, {r.status})
                    </option>
                  ))}
              </select>
              <button type="button" className="secondary-control" disabled={!compareTargetId || busy} onClick={handleCompare}>
                <GitCompare className="w-4 h-4" />
                Compare Runs
              </button>
            </div>
            {compareResult && (
              <pre className="hash-value mt-3" style={{ whiteSpace: "pre-wrap" }}>
                {JSON.stringify(compareResult, null, 2)}
              </pre>
            )}
          </section>
        </div>
      )}

      {/* TAB 4: AI MUSIC & GENERATIVE AUDIO CUE SHEET */}
      {tab === "audio" && (
        <section className="workspace-card">
          <div className="panel-heading">
            <div className="icon-heading">
              <Music className="w-5 h-5" />
              <h2>Synchronized Audio Cue Sheet</h2>
            </div>
            <span className="status-chip neutral">
              {latestAudioJob?.provider_mode ?? "offline_procedural_fixture"}
            </span>
          </div>

          {audioNotice && <div className="integrity-banner pending">{audioNotice}</div>}

          {latestAudioJob?.wav_base64 && (
            <div className="citation-detail mb-4">
              <div className="flex items-center justify-between gap-2 mb-2">
                <strong className="text-xs">
                  {String(latestAudioJob.provenance?.label ?? "Playable 16 kHz PCM WAV preview")}
                </strong>
                <span className="mono text-xs">{latestAudioJob.cue_sheet.total_duration_ms} ms</span>
              </div>
              {/* Waveform bars */}
              <div className="flex items-end gap-1 h-12 mb-2" aria-label="Audio waveform preview">
                {(latestAudioJob.waveform ?? []).map((peak, i) => (
                  <span
                    key={i}
                    style={{
                      flex: 1,
                      height: `${Math.max(12, Math.round(peak * 100))}%`,
                      background: "var(--accent)",
                      borderRadius: 2,
                    }}
                  />
                ))}
              </div>
              <audio
                controls
                src={`data:audio/wav;base64,${latestAudioJob.wav_base64}`}
                style={{ width: "100%", height: 36 }}
              />
            </div>
          )}

          <div className="grid gap-3 mb-4">
            {cues.map((cue, idx) => (
              <div key={cue.id} className="provider-row" style={{ flexDirection: "column", alignItems: "stretch", gap: 8 }}>
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <strong>
                    {cue.id} · {cue.label} <span className="mono text-xs">(v{cue.version ?? 1})</span>
                  </strong>
                  <label className="flex items-center gap-1.5 text-xs font-semibold">
                    <input
                      type="checkbox"
                      checked={Boolean(cue.muted)}
                      onChange={(e) => {
                        const next = [...cues];
                        next[idx] = { ...cue, muted: e.target.checked };
                        setCues(next);
                      }}
                    />
                    Mute
                  </label>
                </div>
                <div className="grid gap-2 md:grid-cols-3">
                  <input
                    className="field"
                    value={cue.label}
                    onChange={(e) => {
                      const next = [...cues];
                      next[idx] = { ...cue, label: e.target.value };
                      setCues(next);
                    }}
                    placeholder="Cue label"
                  />
                  <input
                    className="field mono"
                    type="number"
                    value={cue.duration_ms}
                    onChange={(e) => {
                      const next = [...cues];
                      next[idx] = { ...cue, duration_ms: Number(e.target.value) || 1200 };
                      setCues(next);
                    }}
                    placeholder="Duration ms"
                  />
                  <select
                    className="field"
                    value={cue.mood}
                    onChange={(e) => {
                      const next = [...cues];
                      next[idx] = { ...cue, mood: e.target.value };
                      setCues(next);
                    }}
                  >
                    <option value="focused">Focused</option>
                    <option value="alert">Alert</option>
                    <option value="ambiguous">Ambiguous</option>
                    <option value="kinetic">Kinetic</option>
                    <option value="resolved">Resolved</option>
                  </select>
                </div>
                <input
                  className="field"
                  value={cue.prompt}
                  onChange={(e) => {
                    const next = [...cues];
                    next[idx] = { ...cue, prompt: e.target.value };
                    setCues(next);
                  }}
                  placeholder="Cue brief / prompt"
                />
              </div>
            ))}
          </div>

          <div className="flex flex-wrap gap-2">
            <button
              type="button"
              className="primary-control"
              disabled={busy}
              onClick={() => handleRenderAudio("offline_procedural_fixture")}
            >
              <Play className="w-4 h-4" />
              Save &amp; Render Procedural Fixture
            </button>
            <button
              type="button"
              className="secondary-control"
              disabled={busy}
              onClick={() => handleRenderAudio("live_sound_gen")}
            >
              Test Live Sound Provider
            </button>
            <button
              type="button"
              className="secondary-control"
              onClick={handleDownloadManifest}
            >
              <Download className="w-4 h-4" />
              Export Synchronized Manifest JSON
            </button>
          </div>
        </section>
      )}
    </div>
  );
}

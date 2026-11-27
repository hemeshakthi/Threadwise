import React, { useEffect, useState } from 'react';
import { api } from '../api/client';
import {
  ProactiveSignalItem,
  ProjectPulseResponse,
  ResolvedCitation,
  SignalsListResponse,
} from '../types';
import {
  Activity,
  BellOff,
  CheckCircle2,
  Clock,
  Eye,
  HelpCircle,
  Info,
  RefreshCw,
  ShieldAlert,
  X,
} from 'lucide-react';

interface OverviewRiskPanelProps {
  workspaceId: string;
  onInspectCitation: (evidenceId: string, existingCitation?: ResolvedCitation | null) => void;
  onNavigateTab: (tab: 'tasks' | 'decisions' | 'timeline' | 'ingestion') => void;
}

export const OverviewRiskPanel: React.FC<OverviewRiskPanelProps> = ({
  workspaceId,
  onInspectCitation,
  onNavigateTab,
}) => {
  const [signalsData, setSignalsData] = useState<SignalsListResponse | null>(null);
  const [pulse, setPulse] = useState<ProjectPulseResponse | null>(null);
  const [pulseDays, setPulseDays] = useState(7);
  const [showResolved, setShowResolved] = useState(false);
  const [showDismissed, setShowDismissed] = useState(false);
  const [recomputing, setRecomputing] = useState(false);
  const [selectedSignal, setSelectedSignal] = useState<ProactiveSignalItem | null>(null);
  const [error, setError] = useState<string | null>(null);

  const loadData = async () => {
    setError(null);
    try {
      const sigRes = await api.getSignals(workspaceId, {
        include_resolved: showResolved,
        include_dismissed: showDismissed,
      });
      setSignalsData(sigRes);
      const pulseRes = await api.getProjectPulse(workspaceId, pulseDays);
      setPulse(pulseRes);
    } catch (err: any) {
      setError(err.message || 'Failed to load proactive risk signals');
    }
  };

  useEffect(() => {
    loadData();
  }, [workspaceId, showResolved, showDismissed, pulseDays]);

  const handleRecompute = async () => {
    setRecomputing(true);
    setError(null);
    try {
      const res = await api.recomputeSignals(workspaceId);
      setSignalsData(res);
      const pulseRes = await api.getProjectPulse(workspaceId, pulseDays);
      setPulse(pulseRes);
    } catch (err: any) {
      setError(err.message || 'Failed to recompute signals');
    } finally {
      setRecomputing(false);
    }
  };

  const openWhyDetail = async (sig: ProactiveSignalItem) => {
    try {
      const detail = await api.getSignalDetail(workspaceId, sig.id);
      setSelectedSignal(detail);
    } catch {
      setSelectedSignal(sig);
    }
  };

  const handleSignalAction = async (
    sigId: string,
    action: 'acknowledge' | 'dismiss' | 'snooze' | 'resolve' | 'reopen'
  ) => {
    setError(null);
    try {
      const updated = await api.updateSignalStatus(workspaceId, sigId, {
        action,
        note: `User ${action} from Overview risk panel`,
      });
      if (selectedSignal?.id === sigId) {
        setSelectedSignal(updated);
      }
      await loadData();
    } catch (err: any) {
      setError(err.message || 'Failed to update signal');
    }
  };

  const severityBadge = (sev: string) => {
    if (sev === 'high') return 'bg-red-950/70 border-red-700/70 text-red-300';
    if (sev === 'medium') return 'bg-amber-950/70 border-amber-700/70 text-amber-300';
    return 'bg-sky-950/70 border-sky-700/70 text-sky-300';
  };

  return (
    <div data-testid="overview-risk-panel" className="bg-slate-800/80 border border-slate-700/60 rounded-xl p-5 space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h3 className="text-sm font-bold text-slate-100 flex items-center space-x-2">
            <ShieldAlert className="w-4 h-4 text-amber-400" />
            <span>Proactive Risks, Knowledge Gaps & Project Pulse</span>
          </h3>
          <p className="text-[11px] text-slate-400 mt-0.5">
            Evidence-backed conditions only — no fabricated health score or speculative probability.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2 text-xs">
          <select
            value={pulseDays}
            onChange={(e) => setPulseDays(Number(e.target.value))}
            className="bg-slate-900 border border-slate-700 rounded-lg px-2 py-1 text-slate-200 text-xs"
            aria-label="Project pulse window"
          >
            <option value={7}>Pulse: Last 7 days</option>
            <option value={14}>Pulse: Last 14 days</option>
            <option value={30}>Pulse: Last 30 days</option>
          </select>

          <button
            onClick={handleRecompute}
            disabled={recomputing}
            className="inline-flex items-center space-x-1 px-2.5 py-1 rounded-lg bg-slate-900 hover:bg-slate-700 border border-slate-700 text-slate-200 text-xs"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${recomputing ? 'animate-spin' : ''}`} />
            <span>{recomputing ? 'Checking...' : 'Recompute Signals'}</span>
          </button>
        </div>
      </div>

      {error && (
        <div className="p-2.5 rounded-lg bg-red-950/50 border border-red-800 text-xs text-red-200">{error}</div>
      )}

      {/* Project Pulse Strip (Strictly Observed Metrics) */}
      {pulse && (
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-xs">
          <div className="bg-slate-900/70 border border-slate-700/60 rounded-lg p-3">
            <div className="text-[11px] text-slate-400 flex items-center space-x-1">
              <Activity className="w-3.5 h-3.5 text-emerald-400" />
              <span>Changed ({pulse.period.days}d)</span>
            </div>
            <div className="text-lg font-bold text-white mt-0.5">{pulse.newly_changed_items.length}</div>
          </div>
          <div className="bg-slate-900/70 border border-slate-700/60 rounded-lg p-3">
            <div className="text-[11px] text-slate-400">Open Work Items</div>
            <div className="text-lg font-bold text-sky-300 mt-0.5">{pulse.open_work.total_open}</div>
          </div>
          <div className="bg-slate-900/70 border border-slate-700/60 rounded-lg p-3">
            <div className="text-[11px] text-slate-400">Confirmed Milestones</div>
            <div className="text-lg font-bold text-emerald-300 mt-0.5">
              {pulse.milestones_summary.confirmed_completed.length}
            </div>
          </div>
          <div className="bg-slate-900/70 border border-slate-700/60 rounded-lg p-3">
            <div className="text-[11px] text-slate-400">Active High / Med Risks</div>
            <div className="text-lg font-bold text-amber-300 mt-0.5">
              {(signalsData?.counts.active_high || 0) + (signalsData?.counts.active_medium || 0)}
            </div>
          </div>
        </div>
      )}

      {/* Filter Toggles */}
      <div className="flex flex-wrap items-center justify-between gap-2 text-xs pt-1">
        <div className="flex items-center gap-3 text-slate-300">
          <label className="flex items-center space-x-1.5 cursor-pointer">
            <input
              type="checkbox"
              checked={showResolved}
              onChange={(e) => setShowResolved(e.target.checked)}
            />
            <span>Show resolved</span>
          </label>
          <label className="flex items-center space-x-1.5 cursor-pointer">
            <input
              type="checkbox"
              checked={showDismissed}
              onChange={(e) => setShowDismissed(e.target.checked)}
            />
            <span>Show dismissed</span>
          </label>
        </div>
        {signalsData && (
          <span className="text-[11px] text-slate-400">
            Showing {signalsData.items.length} signal(s)
          </span>
        )}
      </div>

      {/* Signals List */}
      {!signalsData || signalsData.items.length === 0 ? (
        <div className="p-4 rounded-xl bg-slate-900/50 border border-slate-700/50 text-xs text-slate-400 flex items-center space-x-2">
          <CheckCircle2 className="w-4 h-4 text-emerald-400" />
          <span>No active risk signals or knowledge gaps matched in the reviewed workspace sources.</span>
        </div>
      ) : (
        <div className="space-y-2.5 max-h-96 overflow-y-auto pr-1">
          {signalsData.items.map((sig) => (
            <div
              key={sig.id}
              className={`bg-slate-900/75 border rounded-xl p-3.5 space-y-2 ${
                sig.status === 'resolved' || sig.status === 'dismissed'
                  ? 'border-slate-800 opacity-65'
                  : 'border-slate-700/70'
              }`}
            >
              <div className="flex flex-wrap items-start justify-between gap-2">
                <div className="space-y-1">
                  <div className="flex flex-wrap items-center gap-1.5">
                    <span className={`px-2 py-0.5 rounded border text-[10px] font-bold uppercase ${severityBadge(sig.severity)}`}>
                      {sig.severity}
                    </span>
                    <span className="px-2 py-0.5 rounded bg-slate-800 text-slate-300 font-mono text-[10px]">
                      {sig.signal_type}
                    </span>
                    <span className="px-2 py-0.5 rounded bg-slate-950 border border-slate-800 text-slate-400 text-[10px]">
                      {sig.status}
                    </span>
                    {sig.owner_name && (
                      <span className="text-[11px] text-slate-300">Owner: <strong>{sig.owner_name}</strong></span>
                    )}
                  </div>
                  <div className="text-xs font-semibold text-white">{sig.title}</div>
                  <p className="text-[11px] text-slate-300">{sig.explanation}</p>
                </div>

                <div className="flex flex-wrap items-center gap-1.5 shrink-0">
                  <button
                    onClick={() => openWhyDetail(sig)}
                    className="inline-flex items-center space-x-1 px-2 py-1 rounded-lg bg-sky-950/60 hover:bg-sky-900/70 border border-sky-700/60 text-sky-300 text-[11px] font-medium"
                  >
                    <HelpCircle className="w-3 h-3" />
                    <span>Why am I seeing this?</span>
                  </button>
                  {sig.evidence_ids[0] && (
                    <button
                      onClick={() => onInspectCitation(sig.evidence_ids[0], sig.citations[0] || null)}
                      className="inline-flex items-center space-x-1 px-2 py-1 rounded-lg bg-slate-800 hover:bg-slate-700 text-emerald-300 text-[11px]"
                    >
                      <Eye className="w-3 h-3" />
                      <span>Evidence</span>
                    </button>
                  )}
                </div>
              </div>
            </div>
          ))}
        </div>
      )}

      {/* "Why am I seeing this?" Detail Modal */}
      {selectedSignal && (
        <div
          data-testid="signal-detail-modal"
          className="fixed inset-0 z-50 bg-black/70 backdrop-blur-sm flex items-center justify-center p-4"
        >
          <div className="bg-slate-900 border border-slate-700 rounded-2xl max-w-2xl w-full max-h-[85vh] overflow-y-auto p-6 space-y-4 shadow-2xl">
            <div className="flex items-start justify-between gap-3">
              <div>
                <div className="flex items-center gap-2 mb-1">
                  <span className={`px-2 py-0.5 rounded border text-[10px] font-bold uppercase ${severityBadge(selectedSignal.severity)}`}>
                    {selectedSignal.severity}
                  </span>
                  <span className="text-xs font-mono text-slate-400">{selectedSignal.signal_type}</span>
                </div>
                <h3 className="text-base font-bold text-white">{selectedSignal.title}</h3>
              </div>
              <button
                onClick={() => setSelectedSignal(null)}
                className="text-slate-400 hover:text-white p-1"
                aria-label="Close signal detail"
              >
                <X className="w-5 h-5" />
              </button>
            </div>

            <div className="p-3.5 rounded-xl bg-slate-950 border border-slate-800 space-y-2 text-xs">
              <div className="font-semibold text-emerald-300 flex items-center space-x-1.5">
                <Info className="w-4 h-4" />
                <span>Why am I seeing this?</span>
              </div>
              <p className="text-slate-200 leading-relaxed">{selectedSignal.explanation}</p>
              <div className="text-[11px] text-slate-400 pt-1 border-t border-slate-800/80 space-y-1">
                <div><strong>Scope Reviewed:</strong> {selectedSignal.scope_reviewed}</div>
                <div><strong>Detection Method:</strong> {selectedSignal.detection_method}</div>
                {selectedSignal.source_freshness && (
                  <div><strong>Source Freshness:</strong> {selectedSignal.source_freshness}</div>
                )}
                <div><strong>Recommended Next Action:</strong> {selectedSignal.recommended_next_action}</div>
              </div>
            </div>

            {/* Linked Entities & Quick Navigation */}
            {selectedSignal.affected_entities.length > 0 && (
              <div className="space-y-1.5">
                <div className="text-[11px] font-semibold uppercase text-slate-400">Affected Records</div>
                <div className="flex flex-wrap gap-2">
                  {selectedSignal.affected_entities.map((ae) => (
                    <button
                      key={`${ae.kind}-${ae.id}`}
                      onClick={() => {
                        setSelectedSignal(null);
                        if (ae.kind === 'task') onNavigateTab('tasks');
                        else if (ae.kind === 'decision') onNavigateTab('decisions');
                        else if (ae.kind === 'source') onNavigateTab('ingestion');
                        else onNavigateTab('timeline');
                      }}
                      className="px-2.5 py-1 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-xs text-slate-200"
                    >
                      [{ae.kind}] {ae.label} &rarr;
                    </button>
                  ))}
                </div>
              </div>
            )}

            {/* Supporting Source Evidence */}
            {selectedSignal.evidence_ids.length > 0 && (
              <div className="space-y-1.5">
                <div className="text-[11px] font-semibold uppercase text-slate-400">
                  Linked Evidence ({selectedSignal.evidence_ids.length})
                </div>
                <div className="space-y-1.5">
                  {selectedSignal.evidence_ids.map((eid, i) => {
                    const cit = selectedSignal.citations[i];
                    return (
                      <div
                        key={eid}
                        className="p-2.5 rounded-xl bg-slate-950/80 border border-slate-800 flex items-center justify-between gap-2 text-xs"
                      >
                        <div className="text-slate-300 truncate">
                          {cit ? `[${cit.sender || cit.source_filename}] "${cit.exact_excerpt}"` : `Evidence ${eid}`}
                        </div>
                        <button
                          onClick={() => onInspectCitation(eid, cit || null)}
                          className="text-emerald-400 hover:text-emerald-300 underline shrink-0"
                        >
                          Inspect
                        </button>
                      </div>
                    );
                  })}
                </div>
              </div>
            )}

            {/* Lifecycle Actions */}
            <div className="flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-slate-800 text-xs">
              <div className="flex flex-wrap gap-2">
                {selectedSignal.status !== 'acknowledged' && selectedSignal.status !== 'resolved' && (
                  <button
                    onClick={() => handleSignalAction(selectedSignal.id, 'acknowledge')}
                    className="px-3 py-1.5 rounded-lg bg-sky-950/60 hover:bg-sky-900/70 border border-sky-700/60 text-sky-200"
                  >
                    Acknowledge
                  </button>
                )}
                {selectedSignal.status !== 'snoozed' && selectedSignal.status !== 'resolved' && (
                  <button
                    onClick={() => handleSignalAction(selectedSignal.id, 'snooze')}
                    className="inline-flex items-center space-x-1 px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-200"
                  >
                    <Clock className="w-3.5 h-3.5" />
                    <span>Snooze (3d)</span>
                  </button>
                )}
                {selectedSignal.status !== 'dismissed' && (
                  <button
                    onClick={() => handleSignalAction(selectedSignal.id, 'dismiss')}
                    className="inline-flex items-center space-x-1 px-3 py-1.5 rounded-lg bg-amber-950/50 hover:bg-amber-900/60 border border-amber-800/60 text-amber-200"
                  >
                    <BellOff className="w-3.5 h-3.5" />
                    <span>Dismiss (keeps evidence)</span>
                  </button>
                )}
                {selectedSignal.status !== 'resolved' ? (
                  <button
                    onClick={() => handleSignalAction(selectedSignal.id, 'resolve')}
                    className="px-3 py-1.5 rounded-lg bg-emerald-950/60 hover:bg-emerald-900/70 border border-emerald-700/60 text-emerald-200"
                  >
                    Mark Resolved
                  </button>
                ) : (
                  <button
                    onClick={() => handleSignalAction(selectedSignal.id, 'reopen')}
                    className="px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-200"
                  >
                    Reopen
                  </button>
                )}
              </div>
              <span className="text-[11px] text-slate-400">Status: <strong>{selectedSignal.status}</strong></span>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};

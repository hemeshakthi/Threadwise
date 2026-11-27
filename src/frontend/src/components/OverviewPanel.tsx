import React, { useEffect, useState } from 'react';
import {
  WorkspaceOverview,
  ResolvedCitation,
  Source,
} from '../types';
import { api } from '../api/client';
import { EvidenceModal } from './EvidenceModal';
import { OverviewRiskPanel } from './OverviewRiskPanel';
import { formatStatusLabel, isUnknownStatus, statusBadgeClass } from '../utils/statusDisplay';
import {
  Activity,
  AlertTriangle,
  Calendar,
  CheckCircle2,
  Clock,
  FileText,
  GitBranch,
  HelpCircle,
  Loader2,
  RefreshCw,
  ShieldAlert,
  UserCheck,
  Users,
} from 'lucide-react';

interface Props {
  workspaceId: string;
  workspaceName: string;
  sources: Source[];
  onNavigateTab: (tab: 'tasks' | 'decisions' | 'timeline' | 'ingestion') => void;
}

export const OverviewPanel: React.FC<Props> = ({
  workspaceId,
  workspaceName,
  sources,
  onNavigateTab,
}) => {
  const [overview, setOverview] = useState<WorkspaceOverview | null>(null);
  const [loading, setLoading] = useState(true);
  const [extracting, setExtracting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [showSuperseded, setShowSuperseded] = useState(false);
  const [taskGrouping, setTaskGrouping] = useState<'owner' | 'status'>('owner');
  const [activeCitation, setActiveCitation] = useState<ResolvedCitation | null>(null);

  const loadOverview = async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await api.getOverview(workspaceId);
      setOverview(data);
    } catch (err: any) {
      setError(err.message || 'Failed to load workspace overview');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadOverview();
  }, [workspaceId, sources.length]);

  const handleExtract = async () => {
    setExtracting(true);
    setError(null);
    try {
      await api.triggerExtract(workspaceId);
      await loadOverview();
    } catch (err: any) {
      setError(err.message || 'Extraction failed');
    } finally {
      setExtracting(false);
    }
  };

  const openEvidence = async (evidenceId: string, existingCitation?: ResolvedCitation | null) => {
    if (existingCitation) {
      setActiveCitation(existingCitation);
      return;
    }
    try {
      const resolved = await api.resolveEvidence(workspaceId, evidenceId);
      setActiveCitation(resolved);
    } catch (err: any) {
      setError(err.message || 'Could not resolve evidence citation');
    }
  };

  if (loading) {
    return (
      <div className="bg-slate-800/70 border border-slate-700/60 rounded-xl p-10 flex items-center justify-center space-x-3 text-slate-300 text-sm">
        <Loader2 className="w-5 h-5 animate-spin text-emerald-400" />
        <span>Loading workspace intelligence...</span>
      </div>
    );
  }

  if (error && !overview) {
    return (
      <div className="bg-red-950/40 border border-red-700/60 rounded-xl p-6 text-red-200 space-y-3">
        <div className="flex items-center space-x-2 font-semibold">
          <AlertTriangle className="w-5 h-5 text-red-400" />
          <span>Failed to load project state</span>
        </div>
        <p className="text-xs text-red-300">{error}</p>
        <button
          onClick={loadOverview}
          className="px-3 py-1.5 bg-red-900/70 hover:bg-red-800 rounded-lg text-xs font-medium"
        >
          Retry
        </button>
      </div>
    );
  }

  if (!overview || (overview.sources.length === 0 && overview.tasks.length === 0 && overview.confirmed_decisions.length === 0)) {
    return (
      <div
        className="bg-slate-800/60 border border-dashed border-slate-700 rounded-2xl p-10 text-center space-y-3"
        data-testid="overview-empty-state"
      >
        <Activity className="w-10 h-10 text-slate-500 mx-auto" />
        <h3 className="text-base font-semibold text-slate-200">
          No project data indexed in {workspaceName}
        </h3>
        <p className="text-xs text-slate-400 max-w-md mx-auto">
          Upload a WhatsApp chat export or project document to extract tasks, decisions, owners, blockers, and milestones grounded in exact source lines.
        </p>
        <button
          onClick={() => onNavigateTab('ingestion')}
          className="px-4 py-2 bg-emerald-600 hover:bg-emerald-500 text-white rounded-lg text-xs font-semibold transition"
        >
          Go to Source Ingestion
        </button>
      </div>
    );
  }

  const { counts } = overview;

  // Group tasks by status cleanly
  const tasksByStatus: Record<string, typeof overview.tasks> = {};
  for (const t of overview.tasks) {
    const key = t.current_status || 'unknown';
    if (!tasksByStatus[key]) tasksByStatus[key] = [];
    tasksByStatus[key].push(t);
  }

  const explicitBlockers = overview.tasks.filter(
    (t) => t.current_status === 'blocked' || Boolean(t.blocker_summary)
  );

  return (
    <div className="space-y-6" data-testid="overview-panel">
      {error && (
        <div className="bg-red-950/40 border border-red-700/60 rounded-xl px-4 py-2.5 text-xs text-red-200 flex items-center justify-between">
          <span>{error}</span>
          <button onClick={() => setError(null)} className="text-red-300 hover:text-white">
            Dismiss
          </button>
        </div>
      )}

      {/* Header + Re-run extraction */}
      <div className="flex flex-wrap items-center justify-between gap-3 bg-slate-800/80 border border-slate-700/60 rounded-xl p-4">
        <div>
          <h2 className="text-base font-bold text-slate-100 flex items-center space-x-2">
            <Activity className="w-4 h-4 text-emerald-400" />
            <span>State of Project: {workspaceName}</span>
          </h2>
          <p className="text-xs text-slate-400 mt-0.5">
            Derived strictly from {overview.sources.length} ingested source(s). Every item links back to verbatim evidence.
          </p>
        </div>
        <div className="flex items-center space-x-2">
          <button
            onClick={handleExtract}
            disabled={extracting}
            className="flex items-center space-x-1.5 px-3 py-1.5 bg-slate-700 hover:bg-slate-600 disabled:opacity-50 text-slate-200 rounded-lg text-xs font-medium transition"
          >
            {extracting ? (
              <Loader2 className="w-3.5 h-3.5 animate-spin" />
            ) : (
              <RefreshCw className="w-3.5 h-3.5" />
            )}
            <span>{extracting ? 'Extracting...' : 'Refresh Extraction'}</span>
          </button>
        </div>
      </div>

      {/* Top Metrics */}
      <div className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-7 gap-3">
        <div className="bg-slate-800/80 border border-slate-700/60 p-3.5 rounded-xl">
          <div className="text-[11px] text-slate-400 font-medium">Confirmed Done</div>
          <div className="text-2xl font-bold text-emerald-400 mt-1" data-testid="metric-confirmed-done">
            {counts.confirmed_completed}
          </div>
        </div>
        <div className="bg-slate-800/80 border border-slate-700/60 p-3.5 rounded-xl">
          <div className="text-[11px] text-slate-400 font-medium">Unconfirmed Done</div>
          <div className="text-2xl font-bold text-amber-400 mt-1" data-testid="metric-unconfirmed-done">
            {counts.completion_unconfirmed}
          </div>
        </div>
        <div className="bg-slate-800/80 border border-slate-700/60 p-3.5 rounded-xl">
          <div className="text-[11px] text-slate-400 font-medium">In Progress / Assigned</div>
          <div className="text-2xl font-bold text-sky-400 mt-1">{counts.in_progress}</div>
        </div>
        <div className="bg-slate-800/80 border border-slate-700/60 p-3.5 rounded-xl">
          <div className="text-[11px] text-slate-400 font-medium">Blocked</div>
          <div className="text-2xl font-bold text-red-400 mt-1">{counts.blocked}</div>
        </div>
        <div className="bg-slate-800/80 border border-slate-700/60 p-3.5 rounded-xl">
          <div className="text-[11px] text-slate-400 font-medium">Unassigned</div>
          <div className="text-2xl font-bold text-orange-400 mt-1">{counts.unassigned}</div>
        </div>
        <div className="bg-slate-800/80 border border-slate-700/60 p-3.5 rounded-xl">
          <div className="text-[11px] text-slate-400 font-medium">Confirmed Decisions</div>
          <div className="text-2xl font-bold text-teal-400 mt-1">{counts.confirmed_decisions}</div>
        </div>
        <div className="bg-slate-800/80 border border-slate-700/60 p-3.5 rounded-xl">
          <div className="text-[11px] text-slate-400 font-medium">Superseded Decisions</div>
          <div className="text-2xl font-bold text-slate-300 mt-1">{counts.superseded_decisions}</div>
        </div>
      </div>

      {/* Phase 12 — Proactive Risks, Knowledge Gaps & Project Pulse */}
      <OverviewRiskPanel
        workspaceId={workspaceId}
        onInspectCitation={openEvidence}
        onNavigateTab={onNavigateTab}
      />

      {/* Confirmed Decisions & Superseded Decisions */}
      <div className="bg-slate-800/80 border border-slate-700/60 rounded-xl p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 className="text-sm font-bold text-slate-100 flex items-center space-x-2">
            <GitBranch className="w-4 h-4 text-emerald-400" />
            <span>Current Confirmed Decisions ({overview.confirmed_decisions.length})</span>
          </h3>
          <div className="flex items-center space-x-3">
            {overview.superseded_decisions.length > 0 && (
              <button
                onClick={() => setShowSuperseded((v) => !v)}
                className="text-xs text-slate-300 hover:text-emerald-300 underline"
              >
                {showSuperseded
                  ? 'Hide Superseded Decisions'
                  : `View Superseded / Reversed (${overview.superseded_decisions.length})`}
              </button>
            )}
            <button
              onClick={() => onNavigateTab('decisions')}
              className="text-xs text-emerald-400 hover:text-emerald-300 font-medium"
            >
              Open Decisions Explorer &rarr;
            </button>
          </div>
        </div>

        {overview.confirmed_decisions.length === 0 ? (
          <p className="text-xs text-slate-400">No active confirmed decisions recorded yet.</p>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
            {overview.confirmed_decisions.map((d) => (
              <div
                key={d.id}
                className="bg-slate-900/70 border border-slate-700/70 rounded-lg p-3.5 space-y-1.5"
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="text-xs font-semibold text-emerald-300 uppercase tracking-wide">
                    {d.topic}
                  </span>
                  {isUnknownStatus(d.current_status) ? (
                    <span className="text-[10px] text-slate-400">Status unknown</span>
                  ) : (
                    <span
                      className={`text-[10px] px-2 py-0.5 rounded-full border font-semibold ${statusBadgeClass(
                        d.current_status
                      )}`}
                    >
                      {formatStatusLabel(d.current_status)}
                    </span>
                  )}
                </div>
                <p className="text-sm text-slate-100 font-medium">{d.current_decision_text}</p>
                <div className="flex items-center justify-between text-[11px] text-slate-400 pt-1">
                  <span>
                    {d.confirmed_by ? `Confirmed by ${d.confirmed_by}` : d.proposed_by ? `By ${d.proposed_by}` : 'Source-backed'}
                  </span>
                  {d.evidence_ids[0] && (
                    <button
                      onClick={() => openEvidence(d.evidence_ids[0])}
                      className="text-emerald-400 hover:text-emerald-300 underline"
                    >
                      Inspect evidence
                    </button>
                  )}
                </div>
              </div>
            ))}
          </div>
        )}

        {showSuperseded && overview.superseded_decisions.length > 0 && (
          <div className="border-t border-slate-700/60 pt-3 space-y-2">
            <div className="text-xs font-semibold text-slate-400 uppercase tracking-wide">
              Superseded / Reversed Decisions
            </div>
            <div className="space-y-2">
              {overview.superseded_decisions.map((d) => (
                <div
                  key={d.id}
                  className="bg-slate-900/40 border border-slate-700/40 rounded-lg p-3 flex items-center justify-between gap-3"
                >
                  <div>
                    <span className="text-xs font-semibold text-slate-400">{d.topic}: </span>
                    <span className="text-xs text-slate-300 line-through">{d.current_decision_text}</span>
                  </div>
                  {d.evidence_ids[0] && (
                    <button
                      onClick={() => openEvidence(d.evidence_ids[0])}
                      className="text-[11px] text-slate-400 hover:text-emerald-300 underline shrink-0"
                    >
                      Evidence
                    </button>
                  )}
                </div>
              ))}
            </div>
          </div>
        )}
      </div>

      {/* Tasks grouped by Owner or Status */}
      <div className="bg-slate-800/80 border border-slate-700/60 rounded-xl p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 className="text-sm font-bold text-slate-100 flex items-center space-x-2">
            <Users className="w-4 h-4 text-sky-400" />
            <span>Tasks & Ownership ({overview.tasks.length})</span>
          </h3>
          <div className="flex items-center space-x-2">
            <div className="inline-flex rounded-lg bg-slate-900 border border-slate-700 p-0.5 text-xs">
              <button
                onClick={() => setTaskGrouping('owner')}
                className={`px-2.5 py-1 rounded-md font-medium ${
                  taskGrouping === 'owner' ? 'bg-slate-700 text-white' : 'text-slate-400'
                }`}
              >
                By Owner
              </button>
              <button
                onClick={() => setTaskGrouping('status')}
                className={`px-2.5 py-1 rounded-md font-medium ${
                  taskGrouping === 'status' ? 'bg-slate-700 text-white' : 'text-slate-400'
                }`}
              >
                By Status
              </button>
            </div>
            <button
              onClick={() => onNavigateTab('tasks')}
              className="text-xs text-emerald-400 hover:text-emerald-300 font-medium"
            >
              Open Tasks & Corrections &rarr;
            </button>
          </div>
        </div>

        {taskGrouping === 'owner' ? (
          overview.owners.length === 0 ? (
            <p className="text-xs text-slate-400">No task owners identified yet.</p>
          ) : (
            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3">
              {overview.owners.map((owner) => (
                <div
                  key={owner.owner_name}
                  className="bg-slate-900/70 border border-slate-700/70 rounded-lg p-3.5 space-y-2"
                >
                  <div className="flex items-center justify-between">
                    <span className="text-sm font-bold text-slate-100 flex items-center space-x-1.5">
                      <UserCheck className="w-3.5 h-3.5 text-emerald-400" />
                      <span>{owner.owner_name}</span>
                    </span>
                    <span className="text-[11px] text-slate-400">
                      {owner.completed_count} done / {owner.assigned_tasks.length} total
                    </span>
                  </div>
                  <div className="space-y-1.5">
                    {owner.assigned_tasks.map((t) => (
                      <div
                        key={t.id}
                        className="text-xs bg-slate-800/80 border border-slate-700/50 rounded p-2 flex items-center justify-between gap-2"
                      >
                        <button
                          onClick={() => t.evidence_ids[0] && openEvidence(t.evidence_ids[0])}
                          className="text-left text-slate-200 hover:text-emerald-300 truncate"
                          title={t.title}
                        >
                          {t.title}
                        </button>
                        {isUnknownStatus(t.current_status) ? (
                          <span className="text-[10px] text-slate-400 shrink-0">Status unknown</span>
                        ) : (
                          <span
                            className={`text-[10px] px-1.5 py-0.5 rounded border shrink-0 ${statusBadgeClass(
                              t.current_status
                            )}`}
                          >
                            {formatStatusLabel(t.current_status)}
                          </span>
                        )}
                      </div>
                    ))}
                  </div>
                </div>
              ))}
            </div>
          )
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
            {Object.entries(tasksByStatus).map(([statusKey, list]) => (
              <div
                key={statusKey}
                className="bg-slate-900/70 border border-slate-700/70 rounded-lg p-3.5 space-y-2"
              >
                <div className="flex items-center justify-between">
                  <span className="text-xs font-bold uppercase text-slate-300">
                    {formatStatusLabel(statusKey)} ({list.length})
                  </span>
                </div>
                <div className="space-y-1.5">
                  {list.map((t) => (
                    <div
                      key={t.id}
                      className="text-xs bg-slate-800/80 border border-slate-700/50 rounded p-2 flex items-center justify-between gap-2"
                    >
                      <button
                        onClick={() => t.evidence_ids[0] && openEvidence(t.evidence_ids[0])}
                        className="text-left text-slate-200 hover:text-emerald-300 truncate"
                      >
                        {t.title}
                      </button>
                      <span className="text-[11px] text-slate-400 shrink-0">
                        {t.current_owner_name || 'Unassigned'}
                      </span>
                    </div>
                  ))}
                </div>
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Unassigned / Ambiguous / Blockers & Milestones */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
        {/* Unresolved / Ambiguous / Blockers */}
        <div className="bg-slate-800/80 border border-slate-700/60 rounded-xl p-5 space-y-4">
          <h3 className="text-sm font-bold text-slate-100 flex items-center space-x-2">
            <ShieldAlert className="w-4 h-4 text-amber-400" />
            <span>Unassigned Work, Ambiguity & Blockers</span>
          </h3>

          <div className="space-y-3 text-xs">
            <div>
              <div className="text-slate-400 font-semibold mb-1">
                Unassigned / Proposed Tasks ({overview.unresolved.unassigned_tasks.length + overview.unresolved.proposed_tasks.length})
              </div>
              {overview.unresolved.unassigned_tasks.length + overview.unresolved.proposed_tasks.length === 0 ? (
                <p className="text-slate-500">None flagged.</p>
              ) : (
                <div className="space-y-1.5">
                  {[...overview.unresolved.unassigned_tasks, ...overview.unresolved.proposed_tasks].map((t) => (
                    <div
                      key={t.id}
                      className="bg-orange-950/30 border border-orange-800/40 rounded-lg px-3 py-2 flex items-center justify-between"
                    >
                      <span className="text-orange-200 font-medium">{t.title}</span>
                      {t.evidence_ids[0] && (
                        <button
                          onClick={() => openEvidence(t.evidence_ids[0])}
                          className="text-orange-300 hover:text-white underline"
                        >
                          Evidence
                        </button>
                      )}
                    </div>
                  ))}
                </div>
              )}
            </div>

            <div>
              <div className="text-slate-400 font-semibold mb-1">
                Conflicting Ownership / Ambiguous Work ({overview.unresolved.conflicting_tasks.length})
              </div>
              {overview.unresolved.conflicting_tasks.length === 0 ? (
                <p className="text-slate-500">No active ownership conflicts.</p>
              ) : (
                <div className="space-y-1.5">
                  {overview.unresolved.conflicting_tasks.map((t) => (
                    <div
                      key={t.id}
                      className="bg-amber-950/30 border border-amber-800/40 rounded-lg px-3 py-2 flex items-center justify-between gap-2"
                    >
                      <div>
                        <span className="text-amber-200 font-medium">{t.title}</span>
                        {t.conflict_notes && (
                          <p className="text-[11px] text-amber-300/80">{t.conflict_notes}</p>
                        )}
                      </div>
                      {t.evidence_ids[0] && (
                        <button
                          onClick={() => openEvidence(t.evidence_ids[0])}
                          className="text-amber-300 hover:text-white underline shrink-0"
                        >
                          Evidence
                        </button>
                      )}
                    </div>
                  ))}
                </div>
              )}
            </div>

            <div>
              <div className="text-slate-400 font-semibold mb-1">
                Explicit Blockers ({explicitBlockers.length})
              </div>
              {explicitBlockers.length === 0 ? (
                <p className="text-slate-500">No explicit blockers recorded.</p>
              ) : (
                <div className="space-y-1.5">
                  {explicitBlockers.map((t) => (
                    <div
                      key={t.id}
                      className="bg-red-950/30 border border-red-800/40 rounded-lg px-3 py-2 flex items-center justify-between gap-2"
                    >
                      <div>
                        <span className="text-red-200 font-medium">{t.title}</span>
                        {t.blocker_summary && (
                          <p className="text-[11px] text-red-300/80">{t.blocker_summary}</p>
                        )}
                      </div>
                      {t.evidence_ids[0] && (
                        <button
                          onClick={() => openEvidence(t.evidence_ids[0])}
                          className="text-red-300 hover:text-white underline shrink-0"
                        >
                          Evidence
                        </button>
                      )}
                    </div>
                  ))}
                </div>
              )}
            </div>

            {overview.unresolved.unconfirmed_completions.length > 0 && (
              <div>
                <div className="text-slate-400 font-semibold mb-1">
                  Unconfirmed Completion Claims ({overview.unresolved.unconfirmed_completions.length})
                </div>
                <div className="space-y-1.5">
                  {overview.unresolved.unconfirmed_completions.map((t) => (
                    <div
                      key={t.id}
                      className="bg-slate-900/70 border border-slate-700 rounded-lg px-3 py-2 flex items-center justify-between"
                    >
                      <span className="text-slate-200">
                        {t.title} ({t.current_owner_name || 'unattributed'})
                      </span>
                      {t.evidence_ids[0] && (
                        <button
                          onClick={() => openEvidence(t.evidence_ids[0])}
                          className="text-emerald-400 hover:text-emerald-300 underline"
                        >
                          Verify
                        </button>
                      )}
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>
        </div>

        {/* Milestones & Dates */}
        <div className="bg-slate-800/80 border border-slate-700/60 rounded-xl p-5 space-y-4">
          <h3 className="text-sm font-bold text-slate-100 flex items-center space-x-2">
            <Calendar className="w-4 h-4 text-teal-400" />
            <span>Milestones & Target Dates ({overview.milestones.length})</span>
          </h3>
          {overview.milestones.length === 0 ? (
            <p className="text-xs text-slate-400">No evidence-backed milestones detected.</p>
          ) : (
            <div className="space-y-2.5">
              {overview.milestones.map((m) => (
                <div
                  key={m.id}
                  className="bg-slate-900/70 border border-slate-700/70 rounded-lg p-3 flex items-center justify-between gap-3"
                >
                  <div>
                    <div className="text-xs font-semibold text-slate-100">{m.title}</div>
                    <div className="text-[11px] text-slate-400 mt-0.5">
                      Date phrase: <span className="text-teal-300">{m.target_date_raw || 'Unspecified'}</span>
                      {m.target_date_iso ? ` (${m.target_date_iso})` : ''}
                    </div>
                  </div>
                  <div className="flex items-center space-x-2 shrink-0">
                    {!isUnknownStatus(m.status) ? (
                      <span
                        className={`text-[10px] px-2 py-0.5 rounded-full border ${statusBadgeClass(
                          m.status
                        )}`}
                      >
                        {formatStatusLabel(m.status)}
                      </span>
                    ) : (
                      <span className="text-[10px] text-slate-400">Status unknown</span>
                    )}
                    <button
                      onClick={() => openEvidence(m.evidence_id, m.citation)}
                      className="text-[11px] text-emerald-400 hover:text-emerald-300 underline"
                    >
                      Source
                    </button>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>

      {/* Recent Source-Backed Changes & Latest Ingestion Status */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
        <div className="bg-slate-800/80 border border-slate-700/60 rounded-xl p-5 space-y-3">
          <div className="flex items-center justify-between">
            <h3 className="text-sm font-bold text-slate-100 flex items-center space-x-2">
              <Clock className="w-4 h-4 text-sky-400" />
              <span>Recent Source-Backed Changes</span>
            </h3>
            <button
              onClick={() => onNavigateTab('timeline')}
              className="text-xs text-emerald-400 hover:text-emerald-300 font-medium"
            >
              View Full Timeline &rarr;
            </button>
          </div>
          {overview.recent_events.length === 0 ? (
            <p className="text-xs text-slate-400">No tracked changes yet.</p>
          ) : (
            <div className="space-y-2 max-h-64 overflow-y-auto pr-1">
              {overview.recent_events.map((ev, idx) => (
                <div
                  key={`${ev.evidence_id}-${idx}`}
                  className="bg-slate-900/70 border border-slate-700/60 rounded-lg px-3 py-2 flex items-center justify-between gap-2 text-xs"
                >
                  <div className="min-w-0">
                    <div className="text-slate-200 font-medium truncate">
                      <span className="text-[10px] uppercase text-slate-400 mr-1.5">[{ev.kind}]</span>
                      {ev.label}
                    </div>
                    <div className="text-[11px] text-slate-400">
                      {ev.actor ? `${ev.actor} • ` : ''}
                      {ev.occurred_at}
                    </div>
                  </div>
                  <button
                    onClick={() => openEvidence(ev.evidence_id, ev.citation)}
                    className="text-[11px] text-emerald-400 hover:text-emerald-300 underline shrink-0"
                  >
                    Evidence
                  </button>
                </div>
              ))}
            </div>
          )}
        </div>

        <div className="bg-slate-800/80 border border-slate-700/60 rounded-xl p-5 space-y-3">
          <div className="flex items-center justify-between">
            <h3 className="text-sm font-bold text-slate-100 flex items-center space-x-2">
              <FileText className="w-4 h-4 text-emerald-400" />
              <span>Latest Ingestion Status</span>
            </h3>
            <button
              onClick={() => onNavigateTab('ingestion')}
              className="text-xs text-emerald-400 hover:text-emerald-300 font-medium"
            >
              Manage Sources &rarr;
            </button>
          </div>
          <div className="space-y-2">
            {overview.sources.map((s) => (
              <div
                key={s.id}
                className="bg-slate-900/70 border border-slate-700/60 rounded-lg px-3 py-2 flex items-center justify-between text-xs"
              >
                <div>
                  <div className="text-slate-100 font-medium">
                    {s.filename} (v{s.version})
                  </div>
                  <div className="text-[11px] text-slate-400">
                    {s.file_type} • {s.record_count} records
                  </div>
                </div>
                <span className="inline-flex items-center space-x-1 text-[11px] text-emerald-300">
                  {s.status === 'completed' ? (
                    <CheckCircle2 className="w-3.5 h-3.5 text-emerald-400" />
                  ) : (
                    <HelpCircle className="w-3.5 h-3.5 text-amber-400" />
                  )}
                  <span>{s.status}</span>
                </span>
              </div>
            ))}
          </div>
        </div>
      </div>

      {activeCitation && (
        <EvidenceModal
          workspaceId={workspaceId}
          citation={activeCitation}
          onClose={() => setActiveCitation(null)}
        />
      )}
    </div>
  );
};

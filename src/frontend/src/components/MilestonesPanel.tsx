import React, { useEffect, useState } from 'react';
import { api } from '../api/client';
import { MilestoneDetailItem, ResolvedCitation } from '../types';
import { EvidenceModal } from './EvidenceModal';
import { AlertCircle, Calendar, CheckCircle2, Clock, Eye, Flag } from 'lucide-react';

interface MilestonesPanelProps {
  workspaceId: string;
}

export const MilestonesPanel: React.FC<MilestonesPanelProps> = ({ workspaceId }) => {
  const [milestones, setMilestones] = useState<MilestoneDetailItem[]>([]);
  const [loading, setLoading] = useState(false);
  const [statusFilter, setStatusFilter] = useState('');
  const [asOfDate, setAsOfDate] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [activeCitation, setActiveCitation] = useState<ResolvedCitation | null>(null);

  const loadMilestones = async () => {
    setLoading(true);
    setError(null);
    try {
      const rows = await api.getMilestonesDetailed(workspaceId, {
        status: statusFilter || undefined,
        as_of_date: asOfDate || undefined,
      });
      setMilestones(rows);
    } catch (err: any) {
      setError(err.message || 'Failed to load milestones');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadMilestones();
  }, [workspaceId, statusFilter, asOfDate]);

  const handleCorrectStatus = async (m: MilestoneDetailItem, newStatus: string) => {
    setError(null);
    try {
      await api.correctMilestone(workspaceId, m.id, {
        status_value: newStatus,
        actual_date_iso: newStatus === 'completed' ? new Date().toISOString().slice(0, 10) : m.actual_date_iso,
        reason: `User marked milestone '${m.title}' as ${newStatus}`,
      });
      await loadMilestones();
    } catch (err: any) {
      setError(err.message || 'Failed to update milestone');
    }
  };

  const badgeStyle = (effStatus: string) => {
    switch (effStatus) {
      case 'completed':
        return 'bg-emerald-950/60 border-emerald-700/70 text-emerald-300';
      case 'completion_unconfirmed':
      case 'at_risk':
        return 'bg-amber-950/60 border-amber-700/70 text-amber-300';
      case 'blocked':
        return 'bg-red-950/60 border-red-700/70 text-red-300';
      case 'in_progress':
      case 'planned':
        return 'bg-sky-950/60 border-sky-700/70 text-sky-300';
      default:
        return 'bg-slate-800 border-slate-700 text-slate-300';
    }
  };

  return (
    <div data-testid="milestones-panel" className="space-y-5">
      <div className="bg-slate-900/80 border border-slate-800 rounded-2xl p-5 flex flex-wrap items-center justify-between gap-4">
        <div>
          <h2 className="text-base font-bold text-white flex items-center space-x-2">
            <Flag className="w-5 h-5 text-emerald-400" />
            <span>Milestones & Schedule History</span>
          </h2>
          <p className="text-xs text-slate-400 mt-0.5">
            Tracks target vs actual dates and date revisions. A passed target date without explicit proof stays marked completion unconfirmed.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-3 text-xs">
          <label className="flex items-center space-x-1.5 text-slate-300">
            <span>As-of date:</span>
            <input
              type="date"
              value={asOfDate}
              onChange={(e) => setAsOfDate(e.target.value)}
              className="bg-slate-950 border border-slate-700 rounded-lg px-2.5 py-1 text-xs text-slate-200"
            />
          </label>
          <select
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            className="bg-slate-950 border border-slate-700 rounded-lg px-2.5 py-1 text-xs text-slate-200"
          >
            <option value="">All milestone states</option>
            <option value="planned">planned</option>
            <option value="in_progress">in_progress</option>
            <option value="at_risk">at_risk</option>
            <option value="blocked">blocked</option>
            <option value="completion_unconfirmed">completion_unconfirmed</option>
            <option value="completed">completed</option>
            <option value="unknown">unknown</option>
          </select>
        </div>
      </div>

      {error && (
        <div className="p-3 bg-red-950/50 border border-red-800 rounded-xl text-xs text-red-200">{error}</div>
      )}

      {!loading && milestones.length === 0 ? (
        <div className="bg-slate-900/70 border border-slate-800 rounded-2xl p-8 text-center space-y-2">
          <Calendar className="w-8 h-8 text-slate-600 mx-auto" />
          <h3 className="text-sm font-semibold text-slate-300">No Milestone Evidence Recorded</h3>
          <p className="text-xs text-slate-400">
            No explicit milestone target dates or deliverables were found matching the current filter.
          </p>
        </div>
      ) : (
        <div className="space-y-4">
          {milestones.map((m) => (
            <div key={m.id} className="bg-slate-900/80 border border-slate-800 rounded-2xl p-5 space-y-3">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div className="space-y-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <h3 className="text-sm font-bold text-white">{m.title}</h3>
                    <span className={`px-2 py-0.5 rounded border text-[10px] font-semibold uppercase ${badgeStyle(m.effective_status)}`}>
                      {m.effective_status}
                    </span>
                    {m.is_user_confirmed && (
                      <span className="px-2 py-0.5 rounded bg-sky-950/60 border border-sky-700/60 text-sky-300 text-[10px] font-semibold">
                        user confirmed
                      </span>
                    )}
                  </div>
                  <div className="flex flex-wrap items-center gap-4 text-xs text-slate-300">
                    <span className="flex items-center space-x-1">
                      <Calendar className="w-3.5 h-3.5 text-slate-400" />
                      <span>
                        Planned Target: <strong>{m.target_date_iso || m.target_date_raw || 'Unknown'}</strong>
                      </span>
                    </span>
                    {m.actual_date_iso && (
                      <span className="flex items-center space-x-1 text-emerald-300">
                        <CheckCircle2 className="w-3.5 h-3.5" />
                        <span>Actual Confirmed Date: <strong>{m.actual_date_iso}</strong></span>
                      </span>
                    )}
                  </div>
                  {m.expected_deliverables && (
                    <p className="text-xs text-slate-400">
                      Expected deliverables: <span className="text-slate-200">{m.expected_deliverables}</span>
                    </p>
                  )}
                </div>

                <div className="flex items-center space-x-2 text-xs">
                  {m.effective_status !== 'completed' && (
                    <button
                      onClick={() => handleCorrectStatus(m, 'completed')}
                      className="px-2.5 py-1 rounded-lg bg-emerald-950/60 hover:bg-emerald-900/70 border border-emerald-700/60 text-emerald-300 text-[11px] font-medium"
                    >
                      Confirm Completed
                    </button>
                  )}
                  {m.effective_status !== 'at_risk' && m.effective_status !== 'completed' && (
                    <button
                      onClick={() => handleCorrectStatus(m, 'at_risk')}
                      className="px-2.5 py-1 rounded-lg bg-amber-950/60 hover:bg-amber-900/70 border border-amber-700/60 text-amber-300 text-[11px] font-medium"
                    >
                      Flag At Risk
                    </button>
                  )}
                </div>
              </div>

              {m.status_note && (
                <div
                  className={`p-2.5 rounded-xl border text-xs flex items-center space-x-2 ${
                    m.target_date_passed && m.effective_status !== 'completed'
                      ? 'bg-amber-950/30 border-amber-800/60 text-amber-200'
                      : 'bg-slate-950 border-slate-800 text-slate-300'
                  }`}
                >
                  <AlertCircle className="w-4 h-4 flex-shrink-0" />
                  <span>{m.status_note}</span>
                </div>
              )}

              {/* Chronological Change History */}
              {m.history && m.history.length > 0 && (
                <div className="pt-2 border-t border-slate-800/80 space-y-2">
                  <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-400 flex items-center space-x-1">
                    <Clock className="w-3.5 h-3.5" />
                    <span>Schedule & Status Change History ({m.history.length})</span>
                  </div>
                  <div className="space-y-1.5">
                    {m.history.map((ev) => (
                      <div
                        key={ev.id}
                        className="flex flex-wrap items-center justify-between gap-2 text-xs bg-slate-950/70 border border-slate-800/70 rounded-xl px-3 py-2"
                      >
                        <div className="space-y-0.5">
                          <div className="flex items-center space-x-2">
                            <span className="font-mono text-[10px] px-1.5 py-0.5 rounded bg-slate-800 text-emerald-300">
                              {ev.event_type}
                            </span>
                            <span className="text-slate-300 font-medium">
                              {ev.target_date_iso || ev.target_date_raw || 'no date'}
                            </span>
                            {ev.actor && <span className="text-slate-500">by {ev.actor}</span>}
                            <span className="text-slate-500 font-mono text-[10px]">{ev.occurred_at.slice(0, 10)}</span>
                          </div>
                          {ev.note && <p className="text-[11px] text-slate-400">{ev.note}</p>}
                        </div>
                        {ev.citation && (
                          <button
                            onClick={() => setActiveCitation(ev.citation!)}
                            className="inline-flex items-center space-x-1 text-[11px] text-emerald-400 hover:text-emerald-300"
                          >
                            <Eye className="w-3 h-3" />
                            <span>Source</span>
                          </button>
                        )}
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </div>
          ))}
        </div>
      )}

      {activeCitation && (
        <EvidenceModal workspaceId={workspaceId} citation={activeCitation} onClose={() => setActiveCitation(null)} />
      )}
    </div>
  );
};

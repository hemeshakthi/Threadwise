import React, { useEffect, useState } from 'react';
import { api } from '../api/client';
import { WorkloadAnalysisResponse } from '../types';
import { AlertTriangle, HelpCircle, Info, UserCheck, Users } from 'lucide-react';

interface WorkloadPanelProps {
  workspaceId: string;
}

export const WorkloadPanel: React.FC<WorkloadPanelProps> = ({ workspaceId }) => {
  const [data, setData] = useState<WorkloadAnalysisResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [ownerFilter, setOwnerFilter] = useState('');
  const [statusFilter, setStatusFilter] = useState('');
  const [moduleFilter, setModuleFilter] = useState('');
  const [startDate, setStartDate] = useState('');
  const [endDate, setEndDate] = useState('');

  const loadWorkload = async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await api.getWorkload(workspaceId, {
        owner: ownerFilter || undefined,
        status: statusFilter || undefined,
        module: moduleFilter || undefined,
        start_date: startDate || undefined,
        end_date: endDate || undefined,
      });
      setData(res);
    } catch (err: any) {
      setError(err.message || 'Failed to load workload distribution');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadWorkload();
  }, [workspaceId, ownerFilter, statusFilter, moduleFilter, startDate, endDate]);

  return (
    <div data-testid="workload-panel" className="space-y-5">
      {/* Header + Methodology Disclosure */}
      <div className="bg-slate-900/80 border border-slate-800 rounded-2xl p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-base font-bold text-white flex items-center space-x-2">
              <Users className="w-5 h-5 text-emerald-400" />
              <span>Team Responsibility & Workload Distribution</span>
            </h2>
            <p className="text-xs text-slate-400 mt-0.5">
              Grounded strictly in explicit task assignment and status records.
            </p>
          </div>
          {data?.most_open_tasks_owner && (
            <div className="px-3 py-1.5 rounded-xl bg-emerald-950/40 border border-emerald-700/60 text-xs text-emerald-200 flex items-center space-x-2">
              <UserCheck className="w-4 h-4 text-emerald-400" />
              <span>
                Most explicitly assigned open tasks: <strong>{data.most_open_tasks_owner.owner_name}</strong> ({data.most_open_tasks_owner.open_tasks_count})
              </span>
            </div>
          )}
        </div>

        {/* Transparent Methodology Banner */}
        <div className="p-3 rounded-xl bg-sky-950/30 border border-sky-800/60 flex items-start space-x-2.5 text-xs text-sky-200">
          <Info className="w-4 h-4 text-sky-400 mt-0.5 flex-shrink-0" />
          <span>
            {data?.methodology_note ||
              'Counts reflect strictly explicit task ownership evidence. No productivity, message-count, reply-speed, or emoji reaction metrics are calculated; tasks without recorded estimates show "effort unknown".'}
          </span>
        </div>

        {/* Filters */}
        <div className="flex flex-wrap items-center gap-3 pt-1 text-xs">
          <select
            value={ownerFilter}
            onChange={(e) => setOwnerFilter(e.target.value)}
            className="bg-slate-950 border border-slate-700 rounded-lg px-2.5 py-1.5 text-slate-200"
          >
            <option value="">All owners</option>
            {data?.filters_available.owners.map((o) => (
              <option key={o} value={o}>{o}</option>
            ))}
          </select>

          <select
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            className="bg-slate-950 border border-slate-700 rounded-lg px-2.5 py-1.5 text-slate-200"
          >
            <option value="">All statuses</option>
            <option value="assigned">assigned</option>
            <option value="in_progress">in_progress</option>
            <option value="blocked">blocked</option>
            <option value="completed">completed</option>
            <option value="completion_unconfirmed">completion_unconfirmed</option>
            <option value="unassigned">unassigned</option>
            <option value="proposed">proposed</option>
          </select>

          <select
            value={moduleFilter}
            onChange={(e) => setModuleFilter(e.target.value)}
            className="bg-slate-950 border border-slate-700 rounded-lg px-2.5 py-1.5 text-slate-200"
          >
            <option value="">All modules</option>
            {data?.filters_available.modules.map((m) => (
              <option key={m} value={m}>{m}</option>
            ))}
          </select>

          <input
            type="date"
            value={startDate}
            onChange={(e) => setStartDate(e.target.value)}
            className="bg-slate-950 border border-slate-700 rounded-lg px-2.5 py-1 text-slate-200"
            title="From date"
          />
          <input
            type="date"
            value={endDate}
            onChange={(e) => setEndDate(e.target.value)}
            className="bg-slate-950 border border-slate-700 rounded-lg px-2.5 py-1 text-slate-200"
            title="To date"
          />
        </div>
      </div>

      {error && (
        <div className="p-3 bg-red-950/50 border border-red-800 rounded-xl text-xs text-red-200">{error}</div>
      )}

      {!loading && data && data.totals.total_tasks === 0 ? (
        <div className="bg-slate-900/70 border border-slate-800 rounded-2xl p-8 text-center space-y-2">
          <Users className="w-8 h-8 text-slate-600 mx-auto" />
          <h3 className="text-sm font-semibold text-slate-300">No Task Ownership Evidence Recorded</h3>
          <p className="text-xs text-slate-400">
            Ingest chat or task records (or broaden filters) to analyze team responsibilities.
          </p>
        </div>
      ) : data && (
        <>
          {/* Summary Totals */}
          <div className="grid grid-cols-2 sm:grid-cols-5 gap-3">
            <div className="bg-slate-900/80 border border-slate-800 rounded-xl p-3">
              <div className="text-[11px] text-slate-400">Total Tasks</div>
              <div className="text-xl font-bold text-white">{data.totals.total_tasks}</div>
            </div>
            <div className="bg-slate-900/80 border border-slate-800 rounded-xl p-3">
              <div className="text-[11px] text-slate-400">Assigned Open</div>
              <div className="text-xl font-bold text-sky-400">{data.totals.explicitly_assigned_open}</div>
            </div>
            <div className="bg-slate-900/80 border border-slate-800 rounded-xl p-3">
              <div className="text-[11px] text-slate-400">Unassigned</div>
              <div className="text-xl font-bold text-amber-400">{data.totals.unassigned}</div>
            </div>
            <div className="bg-slate-900/80 border border-slate-800 rounded-xl p-3">
              <div className="text-[11px] text-slate-400">Blocked / Upstream</div>
              <div className="text-xl font-bold text-red-400">{data.totals.blocked}</div>
            </div>
            <div className="bg-slate-900/80 border border-slate-800 rounded-xl p-3">
              <div className="text-[11px] text-slate-400">Conflicting</div>
              <div className="text-xl font-bold text-rose-400">{data.totals.conflicting}</div>
            </div>
          </div>

          {/* Owner Distribution Grid */}
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            {data.owners_distribution.map((ownerRow) => (
              <div
                key={ownerRow.owner_name}
                className={`bg-slate-900/80 border rounded-2xl p-4 space-y-3 ${
                  ownerRow.is_unassigned_bucket ? 'border-amber-700/60' : 'border-slate-800'
                }`}
              >
                <div className="flex items-center justify-between">
                  <div>
                    <h3 className="text-sm font-bold text-white">{ownerRow.owner_name}</h3>
                    <div className="flex flex-wrap items-center gap-2 text-[11px] text-slate-400 mt-0.5">
                      <span>Open: <strong className="text-sky-300">{ownerRow.open_tasks_count}</strong></span>
                      <span>Done: <strong className="text-emerald-300">{ownerRow.completed_count}</strong></span>
                      <span>Unconfirmed: <strong className="text-amber-300">{ownerRow.completion_unconfirmed_count}</strong></span>
                      <span>Blocked: <strong className="text-red-300">{ownerRow.blocked_count}</strong></span>
                    </div>
                  </div>
                  <span className="px-2 py-0.5 rounded bg-slate-950 border border-slate-700 text-[10px] text-slate-400">
                    {ownerRow.effort_summary}
                  </span>
                </div>

                <div className="space-y-1.5">
                  {ownerRow.tasks.map((t) => (
                    <div
                      key={t.id}
                      className="flex flex-wrap items-center justify-between gap-2 text-xs bg-slate-950/70 border border-slate-800/70 rounded-xl px-3 py-2"
                    >
                      <div className="flex items-center space-x-2">
                        <span className="text-slate-200 font-medium">{t.title}</span>
                        <span className="text-[10px] px-1.5 py-0.5 rounded bg-slate-800 text-slate-400">
                          {t.module_name}
                        </span>
                      </div>
                      <div className="flex items-center space-x-2 text-[10px]">
                        <span className="px-1.5 py-0.5 rounded bg-slate-800 text-slate-300">{t.current_status}</span>
                        <span className="text-slate-500">{t.effort_label}</span>
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            ))}
          </div>

          {/* Ambiguous / Conflicting & Unassigned Callout */}
          {(data.conflicting_tasks.length > 0 || data.unassigned_tasks.length > 0) && (
            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
              {data.unassigned_tasks.length > 0 && (
                <div className="bg-amber-950/20 border border-amber-800/50 rounded-2xl p-4 space-y-2">
                  <h3 className="text-xs font-bold text-amber-300 flex items-center space-x-1.5">
                    <HelpCircle className="w-4 h-4" />
                    <span>Open / Unassigned Work ({data.unassigned_tasks.length})</span>
                  </h3>
                  {data.unassigned_tasks.map((t) => (
                    <div key={t.id} className="text-xs text-amber-100/90 flex justify-between">
                      <span>• {t.title}</span>
                      <span className="text-[10px] text-amber-400">{t.effort_label}</span>
                    </div>
                  ))}
                </div>
              )}
              {data.conflicting_tasks.length > 0 && (
                <div className="bg-rose-950/20 border border-rose-800/50 rounded-2xl p-4 space-y-2">
                  <h3 className="text-xs font-bold text-rose-300 flex items-center space-x-1.5">
                    <AlertTriangle className="w-4 h-4" />
                    <span>Conflicting Ownership / Status ({data.conflicting_tasks.length})</span>
                  </h3>
                  {data.conflicting_tasks.map((t) => (
                    <div key={t.id} className="text-xs text-rose-100/90">
                      • <strong>{t.title}</strong>: {t.conflict_notes || 'Ambiguous claims across messages'}
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}
        </>
      )}
    </div>
  );
};

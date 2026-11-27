import React, { useEffect, useState } from 'react';
import {
  TaskProjection,
  TaskHistoryEntry,
  ResolvedCitation,
} from '../types';
import { api } from '../api/client';
import { EvidenceModal } from './EvidenceModal';
import { formatStatusLabel, isUnknownStatus, statusBadgeClass } from '../utils/statusDisplay';
import {
  CheckSquare,
  ChevronLeft,
  ChevronRight,
  Edit3,
  History,
  Loader2,
  Search,
  X,
} from 'lucide-react';

interface Props {
  workspaceId: string;
}

const STATUS_OPTIONS = [
  'proposed',
  'unassigned',
  'assigned',
  'in_progress',
  'blocked',
  'completion_unconfirmed',
  'completed',
  'cancelled',
  'unknown',
];

const PAGE_SIZE = 20;

export const TasksPanel: React.FC<Props> = ({ workspaceId }) => {
  const [tasks, setTasks] = useState<TaskProjection[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [search, setSearch] = useState('');
  const [statusFilter, setStatusFilter] = useState('');
  const [ownerFilter, setOwnerFilter] = useState('');
  const [offset, setOffset] = useState(0);

  const [selectedTask, setSelectedTask] = useState<TaskProjection | null>(null);
  const [history, setHistory] = useState<TaskHistoryEntry[]>([]);
  const [historyLoading, setHistoryLoading] = useState(false);

  const [editOwner, setEditOwner] = useState('');
  const [editStatus, setEditStatus] = useState('in_progress');
  const [editDeadline, setEditDeadline] = useState('');
  const [editReason, setEditReason] = useState('');
  const [saving, setSaving] = useState(false);
  const [saveMessage, setSaveMessage] = useState<string | null>(null);

  const [activeCitation, setActiveCitation] = useState<ResolvedCitation | null>(null);

  const loadTasks = async (nextOffset = offset) => {
    setLoading(true);
    setError(null);
    try {
      const list = await api.listTasks(workspaceId, {
        search: search || undefined,
        status: statusFilter || undefined,
        owner: ownerFilter || undefined,
        limit: PAGE_SIZE,
        offset: nextOffset,
      });
      setTasks(list);
    } catch (err: any) {
      setError(err.message || 'Failed to load tasks');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    setOffset(0);
    loadTasks(0);
  }, [workspaceId, statusFilter, ownerFilter]);

  const handleSearchSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    setOffset(0);
    loadTasks(0);
  };

  const openDetail = async (task: TaskProjection) => {
    setSelectedTask(task);
    setEditOwner(task.current_owner_name || '');
    setEditStatus(task.current_status || 'unknown');
    setEditDeadline(task.commitment_date || '');
    setEditReason('');
    setSaveMessage(null);
    setHistoryLoading(true);
    try {
      const res = await api.getTaskHistory(workspaceId, task.id);
      setSelectedTask(res.task);
      setHistory(res.history);
    } catch (err: any) {
      setError(err.message || 'Failed to load task history');
    } finally {
      setHistoryLoading(false);
    }
  };

  const handleSaveCorrection = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedTask) return;
    const evidenceId =
      selectedTask.evidence_ids[0] || (history[0]?.event.evidence_id ?? '');
    if (!evidenceId) {
      setSaveMessage('Cannot save correction without a linked evidence ID.');
      return;
    }
    setSaving(true);
    setSaveMessage(null);
    try {
      const updated = await api.correctTask(workspaceId, selectedTask.id, {
        owner_name: editOwner.trim() || null,
        status_value: editStatus,
        commitment_date: editDeadline.trim() || null,
        reason: editReason.trim() || 'User correction from Tasks view',
        evidence_id: evidenceId,
        actor: 'user',
      });
      setSaveMessage('Task updated and logged.');
      const res = await api.getTaskHistory(workspaceId, updated.id);
      setSelectedTask(res.task);
      setHistory(res.history);
      loadTasks(offset);
    } catch (err: any) {
      setSaveMessage(err.message || 'Failed to save correction');
    } finally {
      setSaving(false);
    }
  };

  const owners = Array.from(
    new Set(tasks.map((t) => t.current_owner_name).filter((o): o is string => Boolean(o)))
  ).sort();

  return (
    <div className="space-y-4" data-testid="tasks-panel">
      {/* Filter Bar */}
      <div className="bg-slate-800/80 border border-slate-700/60 rounded-xl p-4 flex flex-wrap items-center gap-3">
        <div className="flex items-center space-x-2 text-sm font-bold text-slate-100 mr-auto">
          <CheckSquare className="w-4 h-4 text-emerald-400" />
          <span>Project Tasks</span>
        </div>

        <form onSubmit={handleSearchSubmit} className="flex items-center space-x-1.5">
          <div className="relative">
            <Search className="w-3.5 h-3.5 text-slate-400 absolute left-2.5 top-2.5" />
            <input
              type="text"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search task or owner..."
              className="pl-8 pr-3 py-1.5 bg-slate-900 border border-slate-700 rounded-lg text-xs text-slate-100 placeholder-slate-500 focus:outline-none focus:border-emerald-500"
            />
          </div>
          <button
            type="submit"
            className="px-3 py-1.5 bg-slate-700 hover:bg-slate-600 text-xs text-slate-100 rounded-lg font-medium"
          >
            Search
          </button>
        </form>

        <select
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value)}
          aria-label="Filter by status"
          className="px-2.5 py-1.5 bg-slate-900 border border-slate-700 rounded-lg text-xs text-slate-200"
        >
          <option value="">All Statuses</option>
          {STATUS_OPTIONS.map((s) => (
            <option key={s} value={s}>
              {formatStatusLabel(s)}
            </option>
          ))}
        </select>

        <select
          value={ownerFilter}
          onChange={(e) => setOwnerFilter(e.target.value)}
          aria-label="Filter by owner"
          className="px-2.5 py-1.5 bg-slate-900 border border-slate-700 rounded-lg text-xs text-slate-200"
        >
          <option value="">All Owners</option>
          {owners.map((o) => (
            <option key={o} value={o}>
              {o}
            </option>
          ))}
        </select>
      </div>

      {error && (
        <div className="bg-red-950/40 border border-red-700/60 rounded-xl px-4 py-2.5 text-xs text-red-200">
          {error}
        </div>
      )}

      {/* Task List */}
      <div className="bg-slate-800/80 border border-slate-700/60 rounded-xl overflow-hidden">
        {loading ? (
          <div className="p-8 flex items-center justify-center space-x-2 text-xs text-slate-400">
            <Loader2 className="w-4 h-4 animate-spin text-emerald-400" />
            <span>Loading tasks...</span>
          </div>
        ) : tasks.length === 0 ? (
          <div className="p-8 text-center text-xs text-slate-400">
            No tasks match your current filters.
          </div>
        ) : (
          <div className="divide-y divide-slate-700/60">
            {tasks.map((task) => (
              <div
                key={task.id}
                onClick={() => openDetail(task)}
                className="p-4 hover:bg-slate-700/40 cursor-pointer flex flex-wrap items-center justify-between gap-3 transition"
              >
                <div className="space-y-1 min-w-0">
                  <div className="flex items-center space-x-2">
                    <span className="text-sm font-semibold text-slate-100">{task.title}</span>
                    {task.is_user_confirmed && (
                      <span className="text-[10px] px-1.5 py-0.5 rounded bg-emerald-900/60 text-emerald-300 border border-emerald-700/50">
                        User Confirmed
                      </span>
                    )}
                    {task.has_conflict && (
                      <span className="text-[10px] px-1.5 py-0.5 rounded bg-amber-900/60 text-amber-300 border border-amber-700/50">
                        Ambiguous
                      </span>
                    )}
                  </div>
                  <div className="text-xs text-slate-400 flex flex-wrap gap-3">
                    <span>
                      Owner:{' '}
                      <strong className="text-slate-200">
                        {task.current_owner_name || 'Unassigned'}
                      </strong>
                    </span>
                    {task.commitment_date && (
                      <span>
                        Due: <strong className="text-teal-300">{task.commitment_date}</strong>
                      </span>
                    )}
                    {task.blocker_summary && (
                      <span className="text-red-300">Blocker: {task.blocker_summary}</span>
                    )}
                  </div>
                </div>

                <div className="flex items-center space-x-3">
                  {isUnknownStatus(task.current_status) ? (
                    <span className="text-xs text-slate-400">Status unknown</span>
                  ) : (
                    <span
                      className={`text-[11px] px-2.5 py-0.5 rounded-full border font-semibold ${statusBadgeClass(
                        task.current_status
                      )}`}
                    >
                      {formatStatusLabel(task.current_status)}
                    </span>
                  )}
                  <span className="text-xs text-emerald-400 hover:underline">History & Edit</span>
                </div>
              </div>
            ))}
          </div>
        )}

        {/* Pagination */}
        <div className="px-4 py-2.5 bg-slate-900/60 border-t border-slate-700/60 flex items-center justify-between text-xs text-slate-400">
          <span>
            Showing {tasks.length === 0 ? 0 : offset + 1} - {offset + tasks.length}
          </span>
          <div className="flex items-center space-x-2">
            <button
              disabled={offset === 0}
              onClick={() => {
                const next = Math.max(0, offset - PAGE_SIZE);
                setOffset(next);
                loadTasks(next);
              }}
              className="p-1 rounded bg-slate-800 hover:bg-slate-700 disabled:opacity-40"
              aria-label="Previous tasks page"
            >
              <ChevronLeft className="w-4 h-4" />
            </button>
            <button
              disabled={tasks.length < PAGE_SIZE}
              onClick={() => {
                const next = offset + PAGE_SIZE;
                setOffset(next);
                loadTasks(next);
              }}
              className="p-1 rounded bg-slate-800 hover:bg-slate-700 disabled:opacity-40"
              aria-label="Next tasks page"
            >
              <ChevronRight className="w-4 h-4" />
            </button>
          </div>
        </div>
      </div>

      {/* Task Detail, History & Correction Modal */}
      {selectedTask && (
        <div className="fixed inset-0 z-40 flex items-center justify-center bg-black/75 backdrop-blur-sm p-4">
          <div className="bg-slate-900 border border-slate-700 rounded-2xl w-full max-w-2xl max-h-[85vh] flex flex-col overflow-hidden shadow-2xl">
            <div className="p-4 bg-slate-800 border-b border-slate-700 flex items-start justify-between">
              <div>
                <h3 className="font-bold text-slate-100 text-base">{selectedTask.title}</h3>
                <div className="text-xs text-slate-400 mt-0.5">
                  Owner: {selectedTask.current_owner_name || 'Unassigned'} •{' '}
                  {formatStatusLabel(selectedTask.current_status)}
                </div>
              </div>
              <button
                onClick={() => setSelectedTask(null)}
                className="text-slate-400 hover:text-slate-200 p-1"
                aria-label="Close task detail"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            <div className="flex-1 overflow-y-auto p-4 space-y-5">
              {/* History */}
              <div className="space-y-2">
                <div className="text-xs font-bold text-slate-300 uppercase tracking-wide flex items-center space-x-1.5">
                  <History className="w-3.5 h-3.5 text-emerald-400" />
                  <span>State History & Evidence</span>
                </div>
                {historyLoading ? (
                  <div className="text-xs text-slate-400 py-3">Loading event log...</div>
                ) : (
                  <div className="space-y-2">
                    {history.map((h) => (
                      <div
                        key={h.event.id}
                        className="bg-slate-800/80 border border-slate-700/70 rounded-lg p-3 text-xs space-y-1"
                      >
                        <div className="flex items-center justify-between">
                          <span className="font-semibold text-emerald-300 uppercase">
                            {h.event.event_type.replace(/_/g, ' ')}
                          </span>
                          <span className="text-slate-400">{h.event.occurred_at}</span>
                        </div>
                        <div className="text-slate-200">
                          {h.event.actor_name && <span>By {h.event.actor_name}: </span>}
                          {h.event.new_value || 'Updated'}
                        </div>
                        {h.citation && (
                          <div className="bg-slate-900/70 rounded p-2 text-[11px] text-slate-300 flex items-center justify-between gap-2">
                            <span className="truncate">"{h.citation.exact_excerpt}"</span>
                            <button
                              onClick={() => setActiveCitation(h.citation)}
                              className="text-emerald-400 hover:text-emerald-300 underline shrink-0"
                            >
                              View Line {h.citation.line_start}
                            </button>
                          </div>
                        )}
                      </div>
                    ))}
                  </div>
                )}
              </div>

              {/* User Correction Form */}
              <form
                onSubmit={handleSaveCorrection}
                className="bg-slate-800/60 border border-slate-700 rounded-xl p-4 space-y-3"
              >
                <div className="text-xs font-bold text-slate-200 flex items-center space-x-1.5">
                  <Edit3 className="w-3.5 h-3.5 text-sky-400" />
                  <span>Record Audited Correction</span>
                </div>
                <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5 text-xs">
                  <div>
                    <label className="block text-slate-400 mb-1">Owner</label>
                    <input
                      type="text"
                      value={editOwner}
                      onChange={(e) => setEditOwner(e.target.value)}
                      placeholder="Unassigned"
                      className="w-full px-2.5 py-1.5 bg-slate-900 border border-slate-700 rounded text-slate-100"
                    />
                  </div>
                  <div>
                    <label className="block text-slate-400 mb-1">Status</label>
                    <select
                      value={editStatus}
                      onChange={(e) => setEditStatus(e.target.value)}
                      className="w-full px-2.5 py-1.5 bg-slate-900 border border-slate-700 rounded text-slate-100"
                    >
                      {STATUS_OPTIONS.map((s) => (
                        <option key={s} value={s}>
                          {formatStatusLabel(s)}
                        </option>
                      ))}
                    </select>
                  </div>
                  <div>
                    <label className="block text-slate-400 mb-1">Commitment / Due</label>
                    <input
                      type="text"
                      value={editDeadline}
                      onChange={(e) => setEditDeadline(e.target.value)}
                      placeholder="e.g. 20 Nov"
                      className="w-full px-2.5 py-1.5 bg-slate-900 border border-slate-700 rounded text-slate-100"
                    />
                  </div>
                </div>
                <div className="text-xs">
                  <label className="block text-slate-400 mb-1">Reason for correction</label>
                  <input
                    type="text"
                    value={editReason}
                    onChange={(e) => setEditReason(e.target.value)}
                    placeholder="Clarified in standup / verified PR merged"
                    className="w-full px-2.5 py-1.5 bg-slate-900 border border-slate-700 rounded text-slate-100"
                  />
                </div>
                <div className="flex items-center justify-between">
                  <span className="text-xs text-emerald-300">{saveMessage || ''}</span>
                  <button
                    type="submit"
                    disabled={saving}
                    className="px-3.5 py-1.5 bg-emerald-600 hover:bg-emerald-500 disabled:opacity-50 text-white rounded-lg text-xs font-semibold"
                  >
                    {saving ? 'Saving...' : 'Save Correction'}
                  </button>
                </div>
              </form>
            </div>
          </div>
        </div>
      )}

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

import React, { useEffect, useState } from 'react';
import {
  DecisionProjection,
  DecisionHistoryEntry,
  ResolvedCitation,
} from '../types';
import { api } from '../api/client';
import { EvidenceModal } from './EvidenceModal';
import { formatStatusLabel, isUnknownStatus, statusBadgeClass } from '../utils/statusDisplay';
import {
  ChevronLeft,
  ChevronRight,
  Edit3,
  GitBranch,
  History,
  Loader2,
  Search,
  X,
} from 'lucide-react';

interface Props {
  workspaceId: string;
}

const DECISION_STATUSES = ['proposed', 'confirmed', 'superseded', 'reversed', 'unknown'];
const PAGE_SIZE = 20;

export const DecisionsPanel: React.FC<Props> = ({ workspaceId }) => {
  const [decisions, setDecisions] = useState<DecisionProjection[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [search, setSearch] = useState('');
  const [statusFilter, setStatusFilter] = useState('');
  const [topicFilter, setTopicFilter] = useState('');
  const [offset, setOffset] = useState(0);

  const [selected, setSelected] = useState<DecisionProjection | null>(null);
  const [history, setHistory] = useState<DecisionHistoryEntry[]>([]);
  const [historyLoading, setHistoryLoading] = useState(false);

  const [editText, setEditText] = useState('');
  const [editStatus, setEditStatus] = useState('confirmed');
  const [editReason, setEditReason] = useState('');
  const [saving, setSaving] = useState(false);
  const [saveMessage, setSaveMessage] = useState<string | null>(null);

  const [activeCitation, setActiveCitation] = useState<ResolvedCitation | null>(null);

  const loadDecisions = async (nextOffset = offset) => {
    setLoading(true);
    setError(null);
    try {
      const list = await api.listDecisions(workspaceId, {
        search: search || undefined,
        status: statusFilter || undefined,
        topic: topicFilter || undefined,
        limit: PAGE_SIZE,
        offset: nextOffset,
      });
      setDecisions(list);
    } catch (err: any) {
      setError(err.message || 'Failed to load decisions');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    setOffset(0);
    loadDecisions(0);
  }, [workspaceId, statusFilter, topicFilter]);

  const handleSearch = (e: React.FormEvent) => {
    e.preventDefault();
    setOffset(0);
    loadDecisions(0);
  };

  const openDetail = async (d: DecisionProjection) => {
    setSelected(d);
    setEditText(d.current_decision_text);
    setEditStatus(d.current_status || 'unknown');
    setEditReason('');
    setSaveMessage(null);
    setHistoryLoading(true);
    try {
      const res = await api.getDecisionHistory(workspaceId, d.id);
      setSelected(res.decision);
      setHistory(res.history);
    } catch (err: any) {
      setError(err.message || 'Failed to load decision history');
    } finally {
      setHistoryLoading(false);
    }
  };

  const handleSaveCorrection = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selected) return;
    const evidenceId =
      selected.evidence_ids[0] || (history[0]?.event.evidence_id ?? '');
    if (!evidenceId) {
      setSaveMessage('Cannot save correction without a linked evidence ID.');
      return;
    }
    setSaving(true);
    setSaveMessage(null);
    try {
      const updated = await api.correctDecision(workspaceId, selected.id, {
        decision_text: editText.trim() || selected.current_decision_text,
        status_value: editStatus,
        reason: editReason.trim() || 'User correction from Decisions view',
        evidence_id: evidenceId,
        actor: 'user',
      });
      setSaveMessage('Decision updated and logged.');
      const res = await api.getDecisionHistory(workspaceId, updated.id);
      setSelected(res.decision);
      setHistory(res.history);
      loadDecisions(offset);
    } catch (err: any) {
      setSaveMessage(err.message || 'Failed to save correction');
    } finally {
      setSaving(false);
    }
  };

  const topics = Array.from(new Set(decisions.map((d) => d.topic).filter(Boolean))).sort();

  return (
    <div className="space-y-4" data-testid="decisions-panel">
      <div className="bg-slate-800/80 border border-slate-700/60 rounded-xl p-4 flex flex-wrap items-center gap-3">
        <div className="flex items-center space-x-2 text-sm font-bold text-slate-100 mr-auto">
          <GitBranch className="w-4 h-4 text-emerald-400" />
          <span>Decision Log & History</span>
        </div>

        <form onSubmit={handleSearch} className="flex items-center space-x-1.5">
          <div className="relative">
            <Search className="w-3.5 h-3.5 text-slate-400 absolute left-2.5 top-2.5" />
            <input
              type="text"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search topic or text..."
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
          aria-label="Filter decisions by status"
          className="px-2.5 py-1.5 bg-slate-900 border border-slate-700 rounded-lg text-xs text-slate-200"
        >
          <option value="">All Statuses</option>
          {DECISION_STATUSES.map((s) => (
            <option key={s} value={s}>
              {formatStatusLabel(s)}
            </option>
          ))}
        </select>

        <select
          value={topicFilter}
          onChange={(e) => setTopicFilter(e.target.value)}
          aria-label="Filter decisions by topic"
          className="px-2.5 py-1.5 bg-slate-900 border border-slate-700 rounded-lg text-xs text-slate-200"
        >
          <option value="">All Topics</option>
          {topics.map((t) => (
            <option key={t} value={t}>
              {t}
            </option>
          ))}
        </select>
      </div>

      {error && (
        <div className="bg-red-950/40 border border-red-700/60 rounded-xl px-4 py-2.5 text-xs text-red-200">
          {error}
        </div>
      )}

      <div className="bg-slate-800/80 border border-slate-700/60 rounded-xl overflow-hidden">
        {loading ? (
          <div className="p-8 flex items-center justify-center space-x-2 text-xs text-slate-400">
            <Loader2 className="w-4 h-4 animate-spin text-emerald-400" />
            <span>Loading decisions...</span>
          </div>
        ) : decisions.length === 0 ? (
          <div className="p-8 text-center text-xs text-slate-400">
            No decisions match your current filters.
          </div>
        ) : (
          <div className="divide-y divide-slate-700/60">
            {decisions.map((d) => (
              <div
                key={d.id}
                onClick={() => openDetail(d)}
                className="p-4 hover:bg-slate-700/40 cursor-pointer flex flex-wrap items-center justify-between gap-3 transition"
              >
                <div className="space-y-1 min-w-0">
                  <div className="flex items-center space-x-2">
                    <span className="text-xs font-bold uppercase text-emerald-300">{d.topic}</span>
                    {d.is_user_confirmed && (
                      <span className="text-[10px] px-1.5 py-0.5 rounded bg-emerald-900/60 text-emerald-300 border border-emerald-700/50">
                        User Confirmed
                      </span>
                    )}
                  </div>
                  <p
                    className={`text-sm font-medium ${
                      d.current_status === 'superseded' || d.current_status === 'reversed'
                        ? 'text-slate-400 line-through'
                        : 'text-slate-100'
                    }`}
                  >
                    {d.current_decision_text}
                  </p>
                  <div className="text-xs text-slate-400">
                    {d.confirmed_by
                      ? `Confirmed by ${d.confirmed_by}`
                      : d.proposed_by
                      ? `Proposed by ${d.proposed_by}`
                      : 'Source-derived'}
                    {' • '}
                    {d.occurred_at}
                  </div>
                </div>

                <div className="flex items-center space-x-3">
                  {isUnknownStatus(d.current_status) ? (
                    <span className="text-xs text-slate-400">Status unknown</span>
                  ) : (
                    <span
                      className={`text-[11px] px-2.5 py-0.5 rounded-full border font-semibold ${statusBadgeClass(
                        d.current_status
                      )}`}
                    >
                      {formatStatusLabel(d.current_status)}
                    </span>
                  )}
                  <span className="text-xs text-emerald-400 hover:underline">History & Edit</span>
                </div>
              </div>
            ))}
          </div>
        )}

        <div className="px-4 py-2.5 bg-slate-900/60 border-t border-slate-700/60 flex items-center justify-between text-xs text-slate-400">
          <span>
            Showing {decisions.length === 0 ? 0 : offset + 1} - {offset + decisions.length}
          </span>
          <div className="flex items-center space-x-2">
            <button
              disabled={offset === 0}
              onClick={() => {
                const next = Math.max(0, offset - PAGE_SIZE);
                setOffset(next);
                loadDecisions(next);
              }}
              className="p-1 rounded bg-slate-800 hover:bg-slate-700 disabled:opacity-40"
              aria-label="Previous decisions page"
            >
              <ChevronLeft className="w-4 h-4" />
            </button>
            <button
              disabled={decisions.length < PAGE_SIZE}
              onClick={() => {
                const next = offset + PAGE_SIZE;
                setOffset(next);
                loadDecisions(next);
              }}
              className="p-1 rounded bg-slate-800 hover:bg-slate-700 disabled:opacity-40"
              aria-label="Next decisions page"
            >
              <ChevronRight className="w-4 h-4" />
            </button>
          </div>
        </div>
      </div>

      {selected && (
        <div className="fixed inset-0 z-40 flex items-center justify-center bg-black/75 backdrop-blur-sm p-4">
          <div className="bg-slate-900 border border-slate-700 rounded-2xl w-full max-w-2xl max-h-[85vh] flex flex-col overflow-hidden shadow-2xl">
            <div className="p-4 bg-slate-800 border-b border-slate-700 flex items-start justify-between">
              <div>
                <div className="text-xs font-bold uppercase text-emerald-300">{selected.topic}</div>
                <h3 className="font-bold text-slate-100 text-base mt-0.5">
                  {selected.current_decision_text}
                </h3>
              </div>
              <button
                onClick={() => setSelected(null)}
                className="text-slate-400 hover:text-slate-200 p-1"
                aria-label="Close decision detail"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            <div className="flex-1 overflow-y-auto p-4 space-y-5">
              <div className="space-y-2">
                <div className="text-xs font-bold text-slate-300 uppercase tracking-wide flex items-center space-x-1.5">
                  <History className="w-3.5 h-3.5 text-emerald-400" />
                  <span>Decision History & Reversals</span>
                </div>
                {historyLoading ? (
                  <div className="text-xs text-slate-400 py-3">Loading history...</div>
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

              <form
                onSubmit={handleSaveCorrection}
                className="bg-slate-800/60 border border-slate-700 rounded-xl p-4 space-y-3"
              >
                <div className="text-xs font-bold text-slate-200 flex items-center space-x-1.5">
                  <Edit3 className="w-3.5 h-3.5 text-sky-400" />
                  <span>Record Audited Correction</span>
                </div>
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5 text-xs">
                  <div>
                    <label className="block text-slate-400 mb-1">Decision Text</label>
                    <input
                      type="text"
                      value={editText}
                      onChange={(e) => setEditText(e.target.value)}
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
                      {DECISION_STATUSES.map((s) => (
                        <option key={s} value={s}>
                          {formatStatusLabel(s)}
                        </option>
                      ))}
                    </select>
                  </div>
                </div>
                <div className="text-xs">
                  <label className="block text-slate-400 mb-1">Reason for correction</label>
                  <input
                    type="text"
                    value={editReason}
                    onChange={(e) => setEditReason(e.target.value)}
                    placeholder="Confirmed decision outcome with team"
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

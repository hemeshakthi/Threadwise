import React, { useEffect, useState } from 'react';
import { Source, TimelineMessage } from '../types';
import { api } from '../api/client';
import {
  ChevronLeft,
  ChevronRight,
  Clock,
  Loader2,
  Search,
  User,
} from 'lucide-react';

interface Props {
  workspaceId: string;
  sources: Source[];
}

const PAGE_SIZE = 50;

export const TimelinePanel: React.FC<Props> = ({ workspaceId, sources }) => {
  const [items, setItems] = useState<TimelineMessage[]>([]);
  const [total, setTotal] = useState(0);
  const [participants, setParticipants] = useState<string[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [startDate, setStartDate] = useState('');
  const [endDate, setEndDate] = useState('');
  const [sender, setSender] = useState('');
  const [sourceId, setSourceId] = useState('');
  const [search, setSearch] = useState('');
  const [offset, setOffset] = useState(0);

  const loadTimeline = async (nextOffset = offset) => {
    setLoading(true);
    setError(null);
    try {
      const res = await api.getTimeline(workspaceId, {
        start_date: startDate || undefined,
        end_date: endDate || undefined,
        sender: sender || undefined,
        source_id: sourceId || undefined,
        search: search || undefined,
        limit: PAGE_SIZE,
        offset: nextOffset,
      });
      setItems(res.items);
      setTotal(res.total);
      setParticipants(res.participants);
    } catch (err: any) {
      setError(err.message || 'Failed to load chronological timeline');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    setOffset(0);
    loadTimeline(0);
  }, [workspaceId, startDate, endDate, sender, sourceId]);

  const handleSearchSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    setOffset(0);
    loadTimeline(0);
  };

  return (
    <div className="space-y-4" data-testid="timeline-panel">
      {/* Filters */}
      <div className="bg-slate-800/80 border border-slate-700/60 rounded-xl p-4 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center space-x-2 text-sm font-bold text-slate-100">
            <Clock className="w-4 h-4 text-emerald-400" />
            <span>Chronological Project Timeline ({total} events)</span>
          </div>

          <form onSubmit={handleSearchSubmit} className="flex items-center space-x-1.5">
            <div className="relative">
              <Search className="w-3.5 h-3.5 text-slate-400 absolute left-2.5 top-2.5" />
              <input
                type="text"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Filter text..."
                className="pl-8 pr-3 py-1.5 bg-slate-900 border border-slate-700 rounded-lg text-xs text-slate-100 placeholder-slate-500"
              />
            </div>
            <button
              type="submit"
              className="px-3 py-1.5 bg-slate-700 hover:bg-slate-600 text-xs text-slate-100 rounded-lg font-medium"
            >
              Apply
            </button>
          </form>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-2.5 text-xs">
          <div>
            <label className="block text-slate-400 mb-1">From date</label>
            <input
              type="date"
              value={startDate}
              onChange={(e) => setStartDate(e.target.value)}
              className="w-full px-2.5 py-1.5 bg-slate-900 border border-slate-700 rounded-lg text-slate-200"
            />
          </div>
          <div>
            <label className="block text-slate-400 mb-1">To date</label>
            <input
              type="date"
              value={endDate}
              onChange={(e) => setEndDate(e.target.value)}
              className="w-full px-2.5 py-1.5 bg-slate-900 border border-slate-700 rounded-lg text-slate-200"
            />
          </div>
          <div>
            <label className="block text-slate-400 mb-1">Sender / Participant</label>
            <select
              value={sender}
              onChange={(e) => setSender(e.target.value)}
              className="w-full px-2.5 py-1.5 bg-slate-900 border border-slate-700 rounded-lg text-slate-200"
            >
              <option value="">All Participants</option>
              {participants.map((p) => (
                <option key={p} value={p}>
                  {p}
                </option>
              ))}
            </select>
          </div>
          <div>
            <label className="block text-slate-400 mb-1">Source File</label>
            <select
              value={sourceId}
              onChange={(e) => setSourceId(e.target.value)}
              className="w-full px-2.5 py-1.5 bg-slate-900 border border-slate-700 rounded-lg text-slate-200"
            >
              <option value="">All Sources</option>
              {sources.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.filename}
                </option>
              ))}
            </select>
          </div>
        </div>
      </div>

      {error && (
        <div className="bg-red-950/40 border border-red-700/60 rounded-xl px-4 py-2.5 text-xs text-red-200">
          {error}
        </div>
      )}

      {/* Timeline feed */}
      <div className="bg-slate-800/80 border border-slate-700/60 rounded-xl overflow-hidden">
        {loading ? (
          <div className="p-8 flex items-center justify-center space-x-2 text-xs text-slate-400">
            <Loader2 className="w-4 h-4 animate-spin text-emerald-400" />
            <span>Loading timeline...</span>
          </div>
        ) : items.length === 0 ? (
          <div className="p-8 text-center text-xs text-slate-400">
            No timeline events found for the selected filters.
          </div>
        ) : (
          <div className="divide-y divide-slate-700/50">
            {items.map((msg) => (
              <div key={msg.id} className="p-3.5 space-y-1 hover:bg-slate-700/30 transition">
                <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] text-slate-400">
                  <div className="flex items-center space-x-2">
                    <span className="font-mono text-emerald-400">{msg.raw_timestamp}</span>
                    {msg.sender ? (
                      <span className="inline-flex items-center space-x-1 font-semibold text-slate-200">
                        <User className="w-3 h-3 text-sky-400" />
                        <span>{msg.sender}</span>
                      </span>
                    ) : (
                      <span className="text-slate-500 italic">System Event</span>
                    )}
                    {msg.is_media && (
                      <span className="px-1.5 py-0.5 rounded bg-slate-700 text-slate-300 text-[10px]">
                        Media omitted
                      </span>
                    )}
                    {msg.is_edited && (
                      <span className="px-1.5 py-0.5 rounded bg-slate-700 text-slate-300 text-[10px]">
                        Edited
                      </span>
                    )}
                  </div>
                  <span className="font-mono text-[10px] text-slate-500">
                    {msg.source_filename} L{msg.line_start}
                    {msg.line_end !== msg.line_start ? `-${msg.line_end}` : ''}
                  </span>
                </div>
                <p className="text-xs sm:text-sm text-slate-100 whitespace-pre-wrap">{msg.content}</p>
              </div>
            ))}
          </div>
        )}

        <div className="px-4 py-2.5 bg-slate-900/60 border-t border-slate-700/60 flex items-center justify-between text-xs text-slate-400">
          <span>
            Showing {total === 0 ? 0 : offset + 1} - {Math.min(offset + PAGE_SIZE, total)} of {total}
          </span>
          <div className="flex items-center space-x-2">
            <button
              disabled={offset === 0}
              onClick={() => {
                const next = Math.max(0, offset - PAGE_SIZE);
                setOffset(next);
                loadTimeline(next);
              }}
              className="p-1 rounded bg-slate-800 hover:bg-slate-700 disabled:opacity-40"
              aria-label="Previous timeline page"
            >
              <ChevronLeft className="w-4 h-4" />
            </button>
            <button
              disabled={offset + PAGE_SIZE >= total}
              onClick={() => {
                const next = offset + PAGE_SIZE;
                setOffset(next);
                loadTimeline(next);
              }}
              className="p-1 rounded bg-slate-800 hover:bg-slate-700 disabled:opacity-40"
              aria-label="Next timeline page"
            >
              <ChevronRight className="w-4 h-4" />
            </button>
          </div>
        </div>
      </div>
    </div>
  );
};

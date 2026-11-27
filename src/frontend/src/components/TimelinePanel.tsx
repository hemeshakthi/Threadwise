import React, { useEffect, useState } from 'react';
import {
  DateComparisonResponse,
  ReactionsSummaryResponse,
  Source,
  TimelineMessage,
  TimeTravelStateResponse,
  TranslateResponse,
} from '../types';
import { api } from '../api/client';
import { ThreadExplorer } from './ThreadExplorer';
import { formatStatusLabel } from '../utils/statusDisplay';
import {
  CalendarClock,
  ChevronLeft,
  ChevronRight,
  Clock,
  GitCompare,
  GitFork,
  Languages,
  Loader2,
  Search,
  Smile,
  User,
  X,
} from 'lucide-react';

interface Props {
  workspaceId: string;
  sources: Source[];
}

type TimelineMode = 'feed' | 'as_of' | 'compare' | 'threads';
const PAGE_SIZE = 50;

export const TimelinePanel: React.FC<Props> = ({ workspaceId, sources }) => {
  const [mode, setMode] = useState<TimelineMode>('feed');

  // Feed state
  const [items, setItems] = useState<TimelineMessage[]>([]);
  const [total, setTotal] = useState(0);
  const [participants, setParticipants] = useState<string[]>([]);
  const [reactions, setReactions] = useState<ReactionsSummaryResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [startDate, setStartDate] = useState('');
  const [endDate, setEndDate] = useState('');
  const [sender, setSender] = useState('');
  const [sourceId, setSourceId] = useState('');
  const [topic, setTopic] = useState('');
  const [eventType, setEventType] = useState('all');
  const [search, setSearch] = useState('');
  const [offset, setOffset] = useState(0);

  const [translations, setTranslations] = useState<Record<string, TranslateResponse>>({});
  const [threadModalMsgId, setThreadModalMsgId] = useState<string | null>(null);

  // Time Travel state
  const [asOfDate, setAsOfDate] = useState('2026-10-25');
  const [asOfState, setAsOfState] = useState<TimeTravelStateResponse | null>(null);
  const [asOfLoading, setAsOfLoading] = useState(false);

  // Compare Dates state
  const [dateA, setDateA] = useState('2026-10-20');
  const [dateB, setDateB] = useState('2026-11-12');
  const [compareRes, setCompareRes] = useState<DateComparisonResponse | null>(null);
  const [compareLoading, setCompareLoading] = useState(false);

  const loadTimeline = async (nextOffset = offset) => {
    setLoading(true);
    setError(null);
    try {
      const [res, rx] = await Promise.all([
        api.getTimeline(workspaceId, {
          start_date: startDate || undefined,
          end_date: endDate || undefined,
          sender: sender || undefined,
          source_id: sourceId || undefined,
          topic: topic || undefined,
          event_type: eventType !== 'all' ? eventType : undefined,
          search: search || undefined,
          limit: PAGE_SIZE,
          offset: nextOffset,
        }),
        api.getReactionsSummary(workspaceId),
      ]);
      setItems(res.items);
      setTotal(res.total);
      setParticipants(res.participants);
      setReactions(rx);
    } catch (err: any) {
      setError(err.message || 'Failed to load chronological timeline');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    setOffset(0);
    loadTimeline(0);
  }, [workspaceId, startDate, endDate, sender, sourceId, eventType]);

  const handleSearchSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    setOffset(0);
    loadTimeline(0);
  };

  const handleTranslate = async (msgId: string, text: string) => {
    try {
      const tr = await api.translateText(workspaceId, text, 'en');
      setTranslations((prev) => ({ ...prev, [msgId]: tr }));
    } catch (err: any) {
      setError(err.message || 'Translation failed');
    }
  };

  const runTimeTravel = async (e?: React.FormEvent) => {
    if (e) e.preventDefault();
    if (!asOfDate) return;
    setAsOfLoading(true);
    setError(null);
    try {
      const data = await api.getStateAsOf(workspaceId, asOfDate);
      setAsOfState(data);
    } catch (err: any) {
      setError(err.message || 'Time-travel reconstruction failed');
    } finally {
      setAsOfLoading(false);
    }
  };

  const runCompare = async (e?: React.FormEvent) => {
    if (e) e.preventDefault();
    if (!dateA || !dateB) return;
    setCompareLoading(true);
    setError(null);
    try {
      const data = await api.compareDates(workspaceId, dateA, dateB);
      setCompareRes(data);
    } catch (err: any) {
      setError(err.message || 'Date comparison failed');
    } finally {
      setCompareLoading(false);
    }
  };

  return (
    <div className="space-y-4" data-testid="timeline-panel">
      {/* Mode Switcher */}
      <div className="bg-slate-800/80 border border-slate-700/60 rounded-xl p-3 flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap gap-1.5 text-xs">
          <button
            onClick={() => setMode('feed')}
            className={`flex items-center space-x-1.5 px-3 py-1.5 rounded-lg font-medium transition ${
              mode === 'feed' ? 'bg-emerald-600 text-white' : 'bg-slate-900 text-slate-300 hover:bg-slate-700'
            }`}
          >
            <Clock className="w-3.5 h-3.5" />
            <span>Chronological Feed ({total} events)</span>
          </button>
          <button
            onClick={() => {
              setMode('as_of');
              if (!asOfState) runTimeTravel();
            }}
            className={`flex items-center space-x-1.5 px-3 py-1.5 rounded-lg font-medium transition ${
              mode === 'as_of' ? 'bg-emerald-600 text-white' : 'bg-slate-900 text-slate-300 hover:bg-slate-700'
            }`}
          >
            <CalendarClock className="w-3.5 h-3.5" />
            <span>Time Travel (State As Of)</span>
          </button>
          <button
            onClick={() => {
              setMode('compare');
              if (!compareRes) runCompare();
            }}
            className={`flex items-center space-x-1.5 px-3 py-1.5 rounded-lg font-medium transition ${
              mode === 'compare' ? 'bg-emerald-600 text-white' : 'bg-slate-900 text-slate-300 hover:bg-slate-700'
            }`}
          >
            <GitCompare className="w-3.5 h-3.5" />
            <span>Before / After Compare</span>
          </button>
          <button
            onClick={() => setMode('threads')}
            className={`flex items-center space-x-1.5 px-3 py-1.5 rounded-lg font-medium transition ${
              mode === 'threads' ? 'bg-emerald-600 text-white' : 'bg-slate-900 text-slate-300 hover:bg-slate-700'
            }`}
          >
            <GitFork className="w-3.5 h-3.5" />
            <span>Discussion Threads</span>
          </button>
        </div>

        {/* Reactions Export Status Pill */}
        {reactions && (
          <div className="text-[11px] flex items-center space-x-1.5 px-2.5 py-1 rounded-lg bg-slate-900/80 border border-slate-700 text-slate-300" data-testid="reactions-status">
            <Smile className="w-3.5 h-3.5 text-amber-400" />
            <span>{reactions.message}</span>
          </div>
        )}
      </div>

      {error && (
        <div className="bg-red-950/40 border border-red-700/60 rounded-xl px-4 py-2.5 text-xs text-red-200">
          {error}
        </div>
      )}

      {/* MODE 1: CHRONOLOGICAL FEED */}
      {mode === 'feed' && (
        <>
          <div className="bg-slate-800/80 border border-slate-700/60 rounded-xl p-4 space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="text-xs font-bold uppercase text-slate-300 tracking-wide">
                Filter Events & Languages
              </div>
              <form onSubmit={handleSearchSubmit} className="flex flex-wrap items-center gap-1.5">
                <input
                  type="text"
                  value={topic}
                  onChange={(e) => setTopic(e.target.value)}
                  placeholder="Topic (e.g. Razorpay, search)..."
                  className="px-2.5 py-1.5 bg-slate-900 border border-slate-700 rounded-lg text-xs text-slate-100 placeholder-slate-500"
                />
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

            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-2.5 text-xs">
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
              <div>
                <label className="block text-slate-400 mb-1">Event Type</label>
                <select
                  value={eventType}
                  onChange={(e) => setEventType(e.target.value)}
                  className="w-full px-2.5 py-1.5 bg-slate-900 border border-slate-700 rounded-lg text-slate-200"
                >
                  <option value="all">All Types</option>
                  <option value="text">Messages</option>
                  <option value="system">System Notices</option>
                  <option value="media_omitted">Media Omitted</option>
                  <option value="reaction">Reactions</option>
                </select>
              </div>
            </div>
          </div>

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
                {items.map((msg) => {
                  let meta: any = {};
                  try {
                    meta = msg.metadata_json ? JSON.parse(msg.metadata_json) : {};
                  } catch {
                    meta = {};
                  }
                  const tzUnknown = meta && meta.timezone_known === false;
                  return (
                    <div key={msg.id} className="p-3.5 space-y-1.5 hover:bg-slate-700/30 transition">
                      <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] text-slate-400">
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="font-mono text-emerald-400">{msg.raw_timestamp}</span>
                          {tzUnknown && (
                            <span className="px-1.5 py-0.5 rounded bg-slate-800 border border-slate-700 text-[10px] text-slate-400">
                              tz omitted
                            </span>
                          )}
                          {msg.sender ? (
                            <span className="inline-flex items-center space-x-1 font-semibold text-slate-200">
                              <User className="w-3 h-3 text-sky-400" />
                              <span>{msg.sender}</span>
                            </span>
                          ) : (
                            <span className="text-slate-500 italic">System Event</span>
                          )}
                          {msg.language && msg.language !== 'unknown' && (
                            <span className="px-1.5 py-0.5 rounded bg-slate-900 border border-slate-700 text-[10px] uppercase text-teal-300">
                              {msg.language}
                            </span>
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
                          {msg.reply_to && (
                            <span className="px-1.5 py-0.5 rounded bg-sky-950/60 border border-sky-700/50 text-sky-300 text-[10px]">
                              Reply ref: "{msg.reply_to.slice(0, 35)}"
                            </span>
                          )}
                        </div>
                        <div className="flex items-center space-x-2.5">
                          <button
                            onClick={() => handleTranslate(msg.id, msg.content)}
                            className="inline-flex items-center space-x-1 text-sky-400 hover:text-sky-300"
                          >
                            <Languages className="w-3 h-3" />
                            <span>Translate</span>
                          </button>
                          <button
                            onClick={() => setThreadModalMsgId(msg.id)}
                            className="inline-flex items-center space-x-1 text-emerald-400 hover:text-emerald-300"
                          >
                            <GitFork className="w-3 h-3" />
                            <span>Thread</span>
                          </button>
                          <span className="font-mono text-[10px] text-slate-500">
                            {msg.source_filename} L{msg.line_start}
                            {msg.line_end !== msg.line_start ? `-${msg.line_end}` : ''}
                          </span>
                        </div>
                      </div>
                      <p className="text-xs sm:text-sm text-slate-100 whitespace-pre-wrap">{msg.content}</p>
                      {translations[msg.id] && (
                        <div className="bg-sky-950/30 border border-sky-800/40 rounded-lg p-2 text-xs text-sky-200">
                          <span className="font-semibold uppercase text-[10px] mr-1.5 text-sky-300">
                            Translation ({translations[msg.id].target_language} • {translations[msg.id].method}, original preserved):
                          </span>
                          {translations[msg.id].translated_text}
                        </div>
                      )}
                    </div>
                  );
                })}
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
        </>
      )}

      {/* MODE 2: TIME TRAVEL (STATE AS OF DATE) */}
      {mode === 'as_of' && (
        <div className="bg-slate-800/80 border border-slate-700/60 rounded-xl p-5 space-y-4" data-testid="time-travel-panel">
          <form onSubmit={runTimeTravel} className="flex flex-wrap items-end gap-3 text-xs">
            <div>
              <label className="block text-slate-400 mb-1">Reconstruct State Strictly As Of Date / ISO Timestamp</label>
              <input
                type="text"
                value={asOfDate}
                onChange={(e) => setAsOfDate(e.target.value)}
                placeholder="YYYY-MM-DD or YYYY-MM-DDTHH:MM:SS"
                className="px-3 py-2 bg-slate-900 border border-slate-700 rounded-lg text-slate-100 min-w-[230px]"
              />
            </div>
            <button
              type="submit"
              disabled={asOfLoading}
              className="px-4 py-2 bg-emerald-600 hover:bg-emerald-500 text-white rounded-lg font-semibold"
            >
              {asOfLoading ? 'Replaying events...' : 'Reconstruct Historical State'}
            </button>
          </form>

          {asOfState && (
            <div className="space-y-4">
              <div className="text-xs text-teal-300">
                Replayed {asOfState.decision_events_replayed} decision event(s) and {asOfState.task_events_replayed} task event(s) up to{' '}
                <span className="font-mono">{asOfState.cutoff_iso}</span>.
              </div>

              <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                <div className="space-y-2">
                  <div className="text-xs font-bold uppercase text-slate-300">Decisions As Of {asOfState.as_of}</div>
                  {asOfState.decisions.length === 0 ? (
                    <p className="text-xs text-slate-500">No decisions existed yet.</p>
                  ) : (
                    asOfState.decisions.map((d) => (
                      <div key={d.decision_id} className="bg-slate-900/70 border border-slate-700 rounded-lg p-3 text-xs space-y-1">
                        <div className="flex items-center justify-between">
                          <span className="font-bold text-emerald-300 uppercase">{d.topic}</span>
                          <span className="px-2 py-0.5 rounded bg-slate-800 text-slate-200">{formatStatusLabel(d.status)}</span>
                        </div>
                        <p className="text-slate-100">{d.decision_text}</p>
                      </div>
                    ))
                  )}
                </div>

                <div className="space-y-2">
                  <div className="text-xs font-bold uppercase text-slate-300">Tasks As Of {asOfState.as_of}</div>
                  {asOfState.tasks.length === 0 ? (
                    <p className="text-xs text-slate-500">No tasks existed yet.</p>
                  ) : (
                    asOfState.tasks.map((t) => (
                      <div key={t.task_id} className="bg-slate-900/70 border border-slate-700 rounded-lg p-3 text-xs flex items-center justify-between gap-2">
                        <div>
                          <div className="font-semibold text-slate-100">{t.title}</div>
                          <div className="text-[11px] text-slate-400">Owner: {t.owner_name || 'Unassigned'}</div>
                        </div>
                        <span className="px-2 py-0.5 rounded bg-slate-800 text-slate-200">{formatStatusLabel(t.status)}</span>
                      </div>
                    ))
                  )}
                </div>
              </div>
            </div>
          )}
        </div>
      )}

      {/* MODE 3: BEFORE / AFTER DATE COMPARISON */}
      {mode === 'compare' && (
        <div className="bg-slate-800/80 border border-slate-700/60 rounded-xl p-5 space-y-4" data-testid="date-compare-panel">
          <form onSubmit={runCompare} className="flex flex-wrap items-end gap-3 text-xs">
            <div>
              <label className="block text-slate-400 mb-1">Before Date (A)</label>
              <input
                type="date"
                value={dateA}
                onChange={(e) => setDateA(e.target.value)}
                className="px-3 py-2 bg-slate-900 border border-slate-700 rounded-lg text-slate-100"
              />
            </div>
            <div>
              <label className="block text-slate-400 mb-1">After Date (B)</label>
              <input
                type="date"
                value={dateB}
                onChange={(e) => setDateB(e.target.value)}
                className="px-3 py-2 bg-slate-900 border border-slate-700 rounded-lg text-slate-100"
              />
            </div>
            <button
              type="submit"
              disabled={compareLoading}
              className="px-4 py-2 bg-teal-600 hover:bg-teal-500 text-white rounded-lg font-semibold"
            >
              {compareLoading ? 'Comparing...' : 'Compare Dates'}
            </button>
          </form>

          {compareRes && (
            <div className="space-y-4 text-xs">
              <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                <div className="bg-slate-900/70 border border-slate-700 rounded-lg p-3.5 space-y-2">
                  <div className="font-bold text-slate-200 uppercase">Task Shifts ({compareRes.date_a} &rarr; {compareRes.date_b})</div>
                  {compareRes.tasks_changed.length === 0 && compareRes.tasks_added.length === 0 ? (
                    <p className="text-slate-500">No task changes between these dates.</p>
                  ) : (
                    <>
                      {compareRes.tasks_added.map((t) => (
                        <div key={t.task_id} className="text-emerald-300">+ Added: {t.title} ({t.owner_name || 'Unassigned'}, {t.status})</div>
                      ))}
                      {compareRes.tasks_changed.map((tc) => (
                        <div key={tc.task_id} className="text-sky-300">~ {tc.title}: {tc.changes.join(' | ')}</div>
                      ))}
                    </>
                  )}
                </div>

                <div className="bg-slate-900/70 border border-slate-700 rounded-lg p-3.5 space-y-2">
                  <div className="font-bold text-slate-200 uppercase">Decision Shifts ({compareRes.date_a} &rarr; {compareRes.date_b})</div>
                  {compareRes.decisions_changed.length === 0 && compareRes.decisions_added.length === 0 ? (
                    <p className="text-slate-500">No decision changes between these dates.</p>
                  ) : (
                    <>
                      {compareRes.decisions_added.map((d) => (
                        <div key={d.decision_id} className="text-emerald-300">+ [{d.topic}] {d.decision_text}</div>
                      ))}
                      {compareRes.decisions_changed.map((dc) => (
                        <div key={dc.decision_id} className="text-amber-300">
                          ~ [{dc.topic}] {dc.before_status} &rarr; {dc.after_status}: {dc.after_text}
                        </div>
                      ))}
                    </>
                  )}
                </div>
              </div>

              <div className="bg-slate-900/70 border border-slate-700 rounded-lg p-3.5 space-y-1.5">
                <div className="font-bold text-slate-300 uppercase">Chronological Events ({compareRes.chronological_events.length})</div>
                {compareRes.chronological_events.map((ev, i) => (
                  <div key={i} className="text-slate-300">
                    <span className="font-mono text-emerald-400 mr-2">{ev.occurred_at}</span>
                    <span className="uppercase text-[10px] text-slate-400 mr-1.5">[{ev.kind}]</span>
                    {ev.label}: {ev.new_value}
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      )}

      {/* MODE 4: DISCUSSION THREADS EXPLORER */}
      {mode === 'threads' && (
        <div className="bg-slate-800/80 border border-slate-700/60 rounded-xl p-5">
          <ThreadExplorer workspaceId={workspaceId} />
        </div>
      )}

      {/* Message-scoped Discussion Thread Modal */}
      {threadModalMsgId && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 backdrop-blur-sm p-4">
          <div className="bg-slate-900 border border-slate-700 rounded-2xl w-full max-w-2xl max-h-[85vh] flex flex-col overflow-hidden">
            <div className="p-4 bg-slate-800 border-b border-slate-700 flex items-center justify-between">
              <h3 className="font-bold text-slate-100 text-sm">Threads Containing Selected Message</h3>
              <button onClick={() => setThreadModalMsgId(null)} className="text-slate-400 hover:text-white">
                <X className="w-4 h-4" />
              </button>
            </div>
            <div className="flex-1 overflow-y-auto p-4">
              <ThreadExplorer workspaceId={workspaceId} messageId={threadModalMsgId} />
            </div>
          </div>
        </div>
      )}
    </div>
  );
};

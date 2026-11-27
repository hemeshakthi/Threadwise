import React, { useState, useEffect, useRef } from 'react';
import {
  ActionDefinition,
  AskResponse,
  ResolvedCitation,
  SessionSummary,
  Source,
  TranslateResponse,
  TurnWithAnswer,
} from '../types';
import { api } from '../api/client';
import { EvidenceModal } from './EvidenceModal';
import { ThreadExplorer } from './ThreadExplorer';
import {
  Send,
  Sparkles,
  Plus,
  Trash2,
  FileText,
  CheckCircle2,
  AlertTriangle,
  HelpCircle,
  ThumbsUp,
  ThumbsDown,
  AlertCircle,
  Clock,
  Filter,
  Loader2,
  MessageSquare,
  Languages,
  GitFork,
  X,
} from 'lucide-react';

interface Props {
  workspaceId: string;
  sources: Source[];
  onDraftReply?: (target: { targetType: 'message' | 'thread' | 'answer' | 'custom'; targetId?: string; targetText?: string }) => void;
  onNavigateTab?: (tab: string) => void;
}

export const AssistantPanel: React.FC<Props> = ({ workspaceId, sources, onDraftReply, onNavigateTab }) => {
  const [sessions, setSessions] = useState<SessionSummary[]>([]);
  const [activeSessionId, setActiveSessionId] = useState<string | null>(null);
  const [turns, setTurns] = useState<TurnWithAnswer[]>([]);
  const [question, setQuestion] = useState('');
  const [selectedSourceId, setSelectedSourceId] = useState<string>('all');
  const [languagePref, setLanguagePref] = useState<'auto' | 'en' | 'hinglish'>('auto');
  const [asOfDate, setAsOfDate] = useState<string>('');
  const [asking, setAsking] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [selectedCitation, setSelectedCitation] = useState<ResolvedCitation | null>(null);
  const [threadMsgFilter, setThreadMsgFilter] = useState<string | undefined>(undefined);
  const [showThreadModal, setShowThreadModal] = useState(false);
  const [answerTranslations, setAnswerTranslations] = useState<Record<string, TranslateResponse>>({});
  const [feedbackMap, setFeedbackMap] = useState<Record<string, string>>({});
  const [pendingFeedback, setPendingFeedback] = useState<{ answerId: string; type: 'wrong_answer' | 'wrong_citation' } | null>(null);
  const [feedbackNote, setFeedbackNote] = useState('');
  const [quickActions, setQuickActions] = useState<ActionDefinition[]>([]);
  const chatEndRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    setActiveSessionId(null);
    setTurns([]);
    loadSessions();
    api.listActions(workspaceId).then((r) => setQuickActions(r.items)).catch(() => {});
  }, [workspaceId]);

  useEffect(() => {
    if (activeSessionId) {
      loadSessionDetail(activeSessionId);
    } else {
      setTurns([]);
    }
  }, [activeSessionId]);

  const loadSessions = async () => {
    try {
      const list = await api.listSessions(workspaceId);
      setSessions(list);
      if (list.length > 0 && !activeSessionId) {
        setActiveSessionId(list[0].id);
      }
    } catch (err: any) {
      setError(err.message || 'Failed to load sessions');
    }
  };

  const loadSessionDetail = async (sid: string) => {
    try {
      const detail = await api.getSession(workspaceId, sid);
      setTurns(detail.turns);
    } catch (err: any) {
      setError(err.message || 'Failed to load conversation');
    }
  };

  const handleNewChat = () => {
    setActiveSessionId(null);
    setTurns([]);
    setError(null);
  };

  const handleClearSession = async () => {
    if (!activeSessionId) return;
    try {
      await api.deleteSession(workspaceId, activeSessionId);
      const remaining = sessions.filter((s) => s.id !== activeSessionId);
      setSessions(remaining);
      setActiveSessionId(remaining.length > 0 ? remaining[0].id : null);
      setTurns([]);
    } catch (err: any) {
      setError(err.message || 'Failed to clear session');
    }
  };

  const submitQuestion = async (q: string, clearInput = false) => {
    const clean = q.trim();
    if (!clean || asking) return;
    setError(null);
    setAsking(true);
    try {
      const res = await api.askQuestion(workspaceId, {
        question: clean,
        session_id: activeSessionId,
        source_ids: selectedSourceId === 'all' ? null : [selectedSourceId],
        language_preference: languagePref,
        as_of_date: asOfDate ? `${asOfDate}T23:59:59` : null,
      });

      if (clearInput) setQuestion('');
      if (!activeSessionId) {
        setActiveSessionId(res.session_id);
        await loadSessions();
      }
      setTurns((prev) => [
        ...prev,
        {
          turn_id: res.turn_id,
          question: res.question,
          answer: res,
          created_at: res.created_at,
        },
      ]);
      requestAnimationFrame(() => chatEndRef.current?.scrollIntoView({ behavior: 'smooth' }));
    } catch (err: any) {
      setError(err.message || 'Failed to get answer');
    } finally {
      setAsking(false);
    }
  };

  const handleAsk = async (e: React.FormEvent) => {
    e.preventDefault();
    await submitQuestion(question, true);
  };

  const handleQuickAction = async (act: ActionDefinition) => {
    const cmd = act.commands[0] || act.label;
    await submitQuestion(cmd, false);
  };

  const handleFeedback = async (
    answerId: string,
    type: 'helpful' | 'wrong_answer' | 'wrong_citation',
    explicitReason?: string | null
  ) => {
    if (type !== 'helpful' && explicitReason === undefined) {
      setPendingFeedback({ answerId, type });
      setFeedbackNote('');
      return;
    }
    try {
      await api.submitFeedback(workspaceId, answerId, {
        feedback_type: type,
        reason: explicitReason || null,
      });
      setFeedbackMap((prev) => ({ ...prev, [answerId]: type }));
      setPendingFeedback(null);
      setFeedbackNote('');
    } catch (err: any) {
      setError(err.message || 'Failed to submit feedback');
    }
  };

  const getStatusBadge = (status: AskResponse['result_status']) => {
    if (status === 'SUPPORTED') {
      return (
        <span className="inline-flex items-center space-x-1 text-[10px] font-bold uppercase tracking-wider bg-emerald-950/70 border border-emerald-600/60 text-emerald-300 px-2 py-0.5 rounded-full">
          <CheckCircle2 className="w-3 h-3" />
          <span>Supported</span>
        </span>
      );
    }
    if (status === 'PARTIAL') {
      return (
        <span className="inline-flex items-center space-x-1 text-[10px] font-bold uppercase tracking-wider bg-amber-950/70 border border-amber-600/60 text-amber-300 px-2 py-0.5 rounded-full">
          <AlertTriangle className="w-3 h-3" />
          <span>Partial</span>
        </span>
      );
    }
    return (
      <span className="inline-flex items-center space-x-1 text-[10px] font-bold uppercase tracking-wider bg-rose-950/70 border border-rose-600/60 text-rose-300 px-2 py-0.5 rounded-full">
        <HelpCircle className="w-3 h-3" />
        <span>Not Found</span>
      </span>
    );
  };

  return (
    <div className="grid grid-cols-1 lg:grid-cols-4 gap-5">
      {/* Left Sidebar: Sessions & Scope Controls */}
      <div className="lg:col-span-1 space-y-4">
        <div className="bg-slate-800/80 border border-slate-700/60 rounded-xl p-4 space-y-3">
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold text-emerald-400 uppercase tracking-wider flex items-center space-x-1.5">
              <MessageSquare className="w-3.5 h-3.5" />
              <span>Conversations</span>
            </span>
            <button
              onClick={handleNewChat}
              className="flex items-center space-x-1 text-[11px] bg-emerald-600 hover:bg-emerald-500 text-white px-2 py-1 rounded-lg font-medium"
            >
              <Plus className="w-3 h-3" />
              <span>New</span>
            </button>
          </div>

          <div className="space-y-1.5 max-h-48 overflow-y-auto">
            {sessions.length === 0 ? (
              <p className="text-[11px] text-slate-400">No saved conversations yet.</p>
            ) : (
              sessions.map((s) => (
                <button
                  key={s.id}
                  onClick={() => setActiveSessionId(s.id)}
                  className={`w-full text-left px-2.5 py-2 rounded-lg text-xs transition truncate ${
                    activeSessionId === s.id
                      ? 'bg-emerald-950/60 border border-emerald-500/60 text-emerald-200 font-medium'
                      : 'bg-slate-900/50 border border-slate-800 text-slate-300 hover:bg-slate-900'
                  }`}
                >
                  {s.title || 'Untitled Conversation'}
                </button>
              ))
            )}
          </div>

          {activeSessionId && (
            <button
              onClick={handleClearSession}
              className="w-full flex items-center justify-center space-x-1.5 text-[11px] text-slate-400 hover:text-red-400 py-1.5 border border-slate-700/60 rounded-lg transition"
            >
              <Trash2 className="w-3 h-3" />
              <span>Clear Conversation</span>
            </button>
          )}
        </div>

        {/* Scope & Preferences */}
        <div className="bg-slate-800/80 border border-slate-700/60 rounded-xl p-4 space-y-3">
          <div className="text-xs font-semibold text-emerald-400 uppercase tracking-wider flex items-center space-x-1.5">
            <Filter className="w-3.5 h-3.5" />
            <span>Query Scope (Project Only)</span>
          </div>

          <div>
            <label className="block text-[11px] text-slate-400 mb-1">Source Scope</label>
            <select
              value={selectedSourceId}
              onChange={(e) => setSelectedSourceId(e.target.value)}
              className="w-full bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1.5 text-xs text-slate-200 focus:outline-none focus:border-emerald-500"
              aria-label="Source Scope"
            >
              <option value="all">All Project Sources ({sources.length})</option>
              {sources.map((src) => (
                <option key={src.id} value={src.id}>
                  {src.filename}
                </option>
              ))}
            </select>
          </div>

          <div>
            <label className="block text-[11px] text-slate-400 mb-1">Answer Language</label>
            <select
              value={languagePref}
              onChange={(e) => setLanguagePref(e.target.value as 'auto' | 'en' | 'hinglish')}
              className="w-full bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1.5 text-xs text-slate-200 focus:outline-none focus:border-emerald-500"
              aria-label="Answer Language"
            >
              <option value="auto">Auto (Match Question)</option>
              <option value="en">English</option>
              <option value="hinglish">Hinglish</option>
            </select>
          </div>

          <div>
            <label className="block text-[11px] text-slate-400 mb-1">
              Historical Snapshot (Optional)
            </label>
            <input
              type="date"
              value={asOfDate}
              onChange={(e) => setAsOfDate(e.target.value)}
              className="w-full bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1.5 text-xs text-slate-200 focus:outline-none focus:border-emerald-500"
              aria-label="As of date"
            />
            {asOfDate && (
              <button
                onClick={() => setAsOfDate('')}
                className="text-[10px] text-emerald-400 hover:underline mt-1"
              >
                Reset to latest timeline
              </button>
            )}
          </div>
        </div>
      </div>

      {/* Main Chat Container */}
      <div className="lg:col-span-3 bg-slate-900/90 border border-slate-800 rounded-2xl flex flex-col h-[680px] shadow-xl overflow-hidden">
        {/* Conversation Feed */}
        <div className="flex-1 overflow-y-auto p-5 space-y-5">
          {turns.length === 0 ? (
            <div className="h-full flex flex-col items-center justify-center text-center px-6 space-y-3">
              <div className="w-12 h-12 rounded-2xl bg-emerald-950/60 border border-emerald-500/30 flex items-center justify-center text-emerald-400">
                <Sparkles className="w-6 h-6" />
              </div>
              <h3 className="text-base font-bold text-slate-100">Universal Project Assistant</h3>
              <p className="text-xs text-slate-400 max-w-md">
                Ask anything about tasks, owners, decisions, reversals, deadlines, or documents in English or Hinglish.
                Every claim is backed by verifiable citations.
              </p>
              {sources.length === 0 && (
                <p className="text-xs text-amber-400 bg-amber-950/30 border border-amber-800/50 px-3 py-1.5 rounded-lg">
                  Upload a WhatsApp chat or project document first to enable grounded answers.
                </p>
              )}
            </div>
          ) : (
            turns.map((turn) => (
              <div key={turn.turn_id} className="space-y-3">
                {/* User Bubble */}
                <div className="flex justify-end">
                  <div className="bg-emerald-700/80 text-white px-4 py-2.5 rounded-2xl rounded-tr-sm max-w-[80%] text-sm shadow">
                    {turn.question}
                  </div>
                </div>

                {/* Assistant Bubble */}
                {turn.answer && (
                  <div
                    className="bg-slate-800/80 border border-slate-700/70 rounded-2xl rounded-tl-sm p-4 space-y-3 max-w-[92%] shadow"
                    data-testid="assistant-answer"
                  >
                    <div className="flex items-center justify-between flex-wrap gap-2">
                      <div className="flex items-center space-x-2">
                        {getStatusBadge(turn.answer.result_status)}
                        <span className="text-[10px] text-slate-400 font-mono">
                          {turn.answer.language.toUpperCase()}
                        </span>
                        {turn.answer.confidence > 0 && (
                          <span className="text-[10px] text-slate-400">
                            {Math.round(turn.answer.confidence * 100)}% grounded match
                          </span>
                        )}
                      </div>
                      <div className="flex items-center space-x-2.5">
                        <button
                          onClick={async () => {
                            try {
                              const tr = await api.translateText(
                                workspaceId,
                                turn.answer!.answer_text,
                                turn.answer!.language === 'hinglish' ? 'en' : 'hinglish'
                              );
                              setAnswerTranslations((prev) => ({
                                ...prev,
                                [turn.answer!.answer_id]: tr,
                              }));
                            } catch (err: any) {
                              setError(err.message || 'Translation failed');
                            }
                          }}
                          className="inline-flex items-center space-x-1 text-[10px] text-sky-400 hover:text-sky-300"
                        >
                          <Languages className="w-3 h-3" />
                          <span>Translate</span>
                        </button>
                        <button
                          onClick={() => {
                            const firstMsgCit = turn.answer!.citations.find((c) => c.message_id);
                            setThreadMsgFilter(firstMsgCit?.message_id || undefined);
                            setShowThreadModal(true);
                          }}
                          className="inline-flex items-center space-x-1 text-[10px] text-emerald-400 hover:text-emerald-300"
                        >
                          <GitFork className="w-3 h-3" />
                          <span>Threads</span>
                        </button>
                        {onDraftReply && (
                          <button
                            onClick={() =>
                              onDraftReply({
                                targetType: 'answer',
                                targetId: turn.answer!.answer_id,
                                targetText: turn.answer!.answer_text.slice(0, 180),
                              })
                            }
                            className="inline-flex items-center space-x-1 text-[10px] text-amber-300 hover:text-amber-200"
                          >
                            <span>Draft Reply</span>
                          </button>
                        )}
                        <span className="text-[10px] text-slate-500">
                          {turn.answer.citations.length} {turn.answer.citations.length === 1 ? 'citation' : 'citations'}
                        </span>
                      </div>
                    </div>

                    <p className="text-sm text-slate-100 whitespace-pre-wrap leading-relaxed">
                      {turn.answer.answer_text}
                    </p>

                    {answerTranslations[turn.answer.answer_id] && (
                      <div className="bg-sky-950/30 border border-sky-800/40 rounded-lg p-2.5 text-xs text-sky-200 whitespace-pre-wrap">
                        <div className="text-[10px] font-semibold uppercase text-sky-300 mb-1">
                          Translated ({answerTranslations[turn.answer.answer_id].target_language} • Original preserved above)
                        </div>
                        {answerTranslations[turn.answer.answer_id].translated_text}
                      </div>
                    )}

                    {/* Citations */}
                    {turn.answer.citations.length > 0 && (
                      <div className="pt-2 border-t border-slate-700/60 space-y-2">
                        <div className="text-[10px] font-semibold uppercase tracking-wider text-emerald-400">
                          Evidence Citations (Click to inspect source)
                        </div>
                        <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                          {turn.answer.citations.map((cit) => (
                            <button
                              key={cit.evidence_id}
                              onClick={() => setSelectedCitation(cit)}
                              data-testid="citation-card"
                              className="text-left p-2.5 rounded-xl bg-slate-900/70 border border-slate-700/80 hover:border-emerald-500/70 hover:bg-slate-900 transition group"
                            >
                              <div className="flex items-center justify-between text-[10px] text-slate-400 mb-1">
                                <span className="font-semibold text-emerald-300 flex items-center space-x-1">
                                  <FileText className="w-3 h-3" />
                                  <span>{cit.sender || cit.source_filename}</span>
                                </span>
                                <span className="font-mono text-slate-400">
                                  {cit.line_start ? `L${cit.line_start}` : cit.heading || 'Doc'}
                                </span>
                              </div>
                              <p className="text-xs text-slate-200 line-clamp-2">"{cit.exact_excerpt}"</p>
                              <div className="flex items-center space-x-1 text-[10px] text-slate-500 mt-1">
                                <Clock className="w-2.5 h-2.5" />
                                <span>{cit.raw_timestamp || cit.source_filename}</span>
                              </div>
                            </button>
                          ))}
                        </div>
                      </div>
                    )}

                    {/* Separate Related Context for NOT_FOUND */}
                    {turn.answer.related_context.length > 0 && (
                      <div className="pt-2 border-t border-slate-700/60 space-y-1.5">
                        <div className="text-[10px] font-semibold uppercase tracking-wider text-slate-400">
                          Related Context (Separate — Not an answer to your question)
                        </div>
                        {turn.answer.related_context.map((rc) => (
                          <button
                            key={rc.evidence_id}
                            onClick={() => setSelectedCitation(rc)}
                            className="w-full text-left p-2 rounded-lg bg-slate-900/50 border border-slate-800 hover:border-slate-600 text-[11px] text-slate-300"
                          >
                            <span className="font-semibold text-slate-400 mr-1.5">
                              [{rc.raw_timestamp || rc.source_filename} | {rc.sender || 'Doc'} | L{rc.line_start}]:
                            </span>
                            <span>{rc.exact_excerpt}</span>
                          </button>
                        ))}
                      </div>
                    )}

                    {/* Available Next Actions */}
                    {turn.answer.next_actions && turn.answer.next_actions.length > 0 && onNavigateTab && (
                      <div className="flex flex-wrap items-center gap-1.5 pt-1">
                        <span className="text-[10px] text-slate-500 mr-1">Next actions:</span>
                        {turn.answer.next_actions.map((na) => (
                          <button
                            key={na.id}
                            onClick={() => onNavigateTab(na.target_tab)}
                            className="px-2 py-0.5 rounded-md bg-slate-900 hover:bg-slate-700 border border-slate-700 text-[10px] text-emerald-300 focus-visible:ring-2 focus-visible:ring-emerald-400"
                          >
                            {na.label} &rarr;
                          </button>
                        ))}
                      </div>
                    )}

                    {/* Inline Feedback Reason Modal/Form (replaces browser prompt) */}
                    {pendingFeedback?.answerId === turn.answer.answer_id && (
                      <div className="p-2.5 rounded-xl bg-slate-900 border border-slate-700 flex flex-wrap items-center gap-2 text-xs">
                        <input
                          type="text"
                          value={feedbackNote}
                          onChange={(e) => setFeedbackNote(e.target.value)}
                          placeholder="Optional note on what was incorrect (sources stay untouched)..."
                          className="flex-1 bg-slate-950 border border-slate-700 rounded-lg px-2.5 py-1 text-xs text-white"
                        />
                        <button
                          onClick={() => handleFeedback(pendingFeedback.answerId, pendingFeedback.type, feedbackNote)}
                          className="px-2.5 py-1 rounded-lg bg-emerald-600 text-white font-semibold"
                        >
                          Submit
                        </button>
                        <button
                          onClick={() => setPendingFeedback(null)}
                          className="px-2.5 py-1 rounded-lg bg-slate-800 text-slate-300"
                        >
                          Cancel
                        </button>
                      </div>
                    )}

                    {/* Feedback Actions */}
                    <div className="pt-2 border-t border-slate-700/40 flex items-center justify-between text-[11px]">
                      <span className="text-slate-500">Was this grounded answer accurate?</span>
                      <div className="flex items-center space-x-2">
                        {feedbackMap[turn.answer.answer_id] ? (
                          <span className="text-emerald-400 font-medium">
                            Feedback recorded ({feedbackMap[turn.answer.answer_id].replace('_', ' ')})
                          </span>
                        ) : (
                          <>
                            <button
                              onClick={() => handleFeedback(turn.answer!.answer_id, 'helpful')}
                              className="flex items-center space-x-1 px-2 py-1 rounded bg-slate-900/70 hover:bg-emerald-950/60 text-slate-300 hover:text-emerald-300 border border-slate-700 transition"
                            >
                              <ThumbsUp className="w-3 h-3" />
                              <span>Helpful</span>
                            </button>
                            <button
                              onClick={() => handleFeedback(turn.answer!.answer_id, 'wrong_answer')}
                              className="flex items-center space-x-1 px-2 py-1 rounded bg-slate-900/70 hover:bg-rose-950/60 text-slate-300 hover:text-rose-300 border border-slate-700 transition"
                            >
                              <ThumbsDown className="w-3 h-3" />
                              <span>This answer is wrong</span>
                            </button>
                            <button
                              onClick={() => handleFeedback(turn.answer!.answer_id, 'wrong_citation')}
                              className="flex items-center space-x-1 px-2 py-1 rounded bg-slate-900/70 hover:bg-amber-950/60 text-slate-300 hover:text-amber-300 border border-slate-700 transition"
                            >
                              <AlertCircle className="w-3 h-3" />
                              <span>Citation is wrong</span>
                            </button>
                          </>
                        )}
                      </div>
                    </div>
                  </div>
                )}
              </div>
            ))
          )}
          <div ref={chatEndRef} />
        </div>

        {/* Error banner */}
        {error && (
          <div className="mx-4 mb-2 p-2.5 bg-red-950/50 border border-red-800/70 rounded-lg text-xs text-red-200 flex items-center justify-between">
            <span>{error}</span>
            <button onClick={() => setError(null)} className="text-red-400 hover:text-red-200 ml-2">
              ✕
            </button>
          </div>
        )}

        {/* Central Action Registry Quick Actions */}
        {quickActions.length > 0 && (
          <div data-testid="quick-actions-bar" className="px-4 py-2 bg-slate-900/80 border-t border-slate-800 flex flex-wrap gap-1.5">
            {quickActions.map((act) => (
              <button
                key={act.id}
                type="button"
                disabled={asking}
                onClick={() => handleQuickAction(act)}
                title={act.description}
                className="px-2.5 py-1 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-[11px] text-slate-200 hover:text-emerald-300 transition focus-visible:ring-2 focus-visible:ring-emerald-400 disabled:opacity-50"
              >
                {act.label}
              </button>
            ))}
          </div>
        )}

        {/* Universal Question Input Box */}
        <form onSubmit={handleAsk} className="p-4 bg-slate-900 border-t border-slate-800 flex items-center space-x-3">
          <input
            type="text"
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            placeholder="Ask in English or Hinglish (e.g. What is the latest payment decision?)..."
            className="flex-1 bg-slate-800 border border-slate-700 rounded-xl px-4 py-2.5 text-sm text-slate-100 placeholder-slate-500 focus:outline-none focus:border-emerald-500"
            data-testid="assistant-input"
          />
          <button
            type="submit"
            disabled={asking || !question.trim()}
            data-testid="assistant-submit"
            className="bg-emerald-600 hover:bg-emerald-500 disabled:opacity-50 text-white px-4 py-2.5 rounded-xl text-sm font-semibold flex items-center space-x-1.5 transition shadow"
          >
            {asking ? <Loader2 className="w-4 h-4 animate-spin" /> : <Send className="w-4 h-4" />}
            <span>Ask</span>
          </button>
        </form>
      </div>

      {/* Evidence Source Modal */}
      {selectedCitation && (
        <EvidenceModal
          workspaceId={workspaceId}
          citation={selectedCitation}
          onClose={() => setSelectedCitation(null)}
        />
      )}

      {/* Reconstructed Discussion Threads Modal */}
      {showThreadModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 backdrop-blur-sm p-4">
          <div className="bg-slate-900 border border-slate-700 rounded-2xl w-full max-w-2xl max-h-[85vh] flex flex-col overflow-hidden">
            <div className="p-4 bg-slate-800 border-b border-slate-700 flex items-center justify-between">
              <h3 className="font-bold text-slate-100 text-sm">Discussion Thread Explorer</h3>
              <button onClick={() => setShowThreadModal(false)} className="text-slate-400 hover:text-white">
                <X className="w-4 h-4" />
              </button>
            </div>
            <div className="flex-1 overflow-y-auto p-4">
              <ThreadExplorer workspaceId={workspaceId} messageId={threadMsgFilter} />
            </div>
          </div>
        </div>
      )}
    </div>
  );
};

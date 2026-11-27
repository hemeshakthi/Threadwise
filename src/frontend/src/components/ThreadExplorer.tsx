import React, { useEffect, useState } from 'react';
import { DiscussionThread, TranslateResponse } from '../types';
import { api } from '../api/client';
import {
  Ban,
  CheckCircle2,
  GitFork,
  Languages,
  Loader2,
  RefreshCw,
  Unlink,
  Users,
} from 'lucide-react';

interface Props {
  workspaceId: string;
  messageId?: string;
}

export const ThreadExplorer: React.FC<Props> = ({ workspaceId, messageId }) => {
  const [threads, setThreads] = useState<DiscussionThread[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [rebuilding, setRebuilding] = useState(false);
  const [translations, setTranslations] = useState<Record<string, TranslateResponse>>({});

  const loadThreads = async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await api.listThreads(workspaceId, messageId);
      setThreads(res.items);
    } catch (err: any) {
      setError(err.message || 'Failed to load discussion threads');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadThreads();
  }, [workspaceId, messageId]);

  const handleRebuild = async () => {
    setRebuilding(true);
    setError(null);
    try {
      const res = await api.reconstructThreads(workspaceId);
      setThreads(
        messageId
          ? res.items.filter((t) => t.messages.some((m) => m.message_id === messageId))
          : res.items
      );
    } catch (err: any) {
      setError(err.message || 'Thread reconstruction failed');
    } finally {
      setRebuilding(false);
    }
  };

  const handleAction = async (
    threadId: string,
    action: 'ignore' | 'confirm' | 'unlink_message',
    targetMsgId?: string
  ) => {
    try {
      await api.correctThread(workspaceId, threadId, {
        action,
        message_id: targetMsgId,
        reason: `Thread ${action} via UI`,
      });
      await loadThreads();
    } catch (err: any) {
      setError(err.message || 'Correction failed');
    }
  };

  const handleTranslate = async (msgId: string, content: string) => {
    try {
      const tr = await api.translateText(workspaceId, content, 'en');
      setTranslations((prev) => ({ ...prev, [msgId]: tr }));
    } catch (err: any) {
      setError(err.message || 'Translation failed');
    }
  };

  const relationshipBadge = (rel: DiscussionThread['relationship_type'], conf: number) => {
    if (rel === 'explicit_reply') {
      return (
        <span className="px-2 py-0.5 rounded-full text-[10px] font-semibold bg-emerald-950/70 text-emerald-300 border border-emerald-700/60">
          Explicit Reply ({Math.round(conf * 100)}%)
        </span>
      );
    }
    if (rel === 'quoted_reference') {
      return (
        <span className="px-2 py-0.5 rounded-full text-[10px] font-semibold bg-sky-950/70 text-sky-300 border border-sky-700/60">
          Quoted Reference ({Math.round(conf * 100)}%)
        </span>
      );
    }
    return (
      <span className="px-2 py-0.5 rounded-full text-[10px] font-semibold bg-amber-950/70 text-amber-300 border border-amber-700/60">
        Inferred Topic Cluster — Not a WhatsApp Reply ({Math.round(conf * 100)}%)
      </span>
    );
  };

  if (loading) {
    return (
      <div className="p-6 flex items-center justify-center space-x-2 text-xs text-slate-400">
        <Loader2 className="w-4 h-4 animate-spin text-emerald-400" />
        <span>Reconstructing discussion threads...</span>
      </div>
    );
  }

  return (
    <div className="space-y-4" data-testid="thread-explorer">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center space-x-2 text-sm font-bold text-slate-100">
          <GitFork className="w-4 h-4 text-emerald-400" />
          <span>Discussion Thread Explorer ({threads.length})</span>
        </div>
        {!messageId && (
          <button
            onClick={handleRebuild}
            disabled={rebuilding}
            className="flex items-center space-x-1.5 px-3 py-1.5 bg-slate-700 hover:bg-slate-600 text-xs text-slate-100 rounded-lg"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${rebuilding ? 'animate-spin' : ''}`} />
            <span>Reconstruct Threads</span>
          </button>
        )}
      </div>

      {error && (
        <div className="bg-red-950/40 border border-red-700/60 rounded-lg px-3 py-2 text-xs text-red-200">
          {error}
        </div>
      )}

      {threads.length === 0 ? (
        <div className="bg-slate-900/60 border border-slate-700/60 rounded-xl p-6 text-center text-xs text-slate-400">
          No reconstructed discussion threads matched for this selection.
        </div>
      ) : (
        <div className="space-y-4">
          {threads.map((th) => (
            <div
              key={th.id}
              className="bg-slate-800/80 border border-slate-700/70 rounded-xl p-4 space-y-3"
            >
              <div className="flex flex-wrap items-start justify-between gap-2">
                <div className="space-y-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="text-sm font-bold text-slate-100">{th.title}</span>
                    {relationshipBadge(th.relationship_type, th.confidence)}
                    {th.user_status === 'confirmed' && (
                      <span className="px-2 py-0.5 rounded-full text-[10px] bg-emerald-900/60 text-emerald-200">
                        User Confirmed
                      </span>
                    )}
                  </div>
                  <div className="text-[11px] text-slate-400 flex flex-wrap items-center gap-3">
                    <span className="inline-flex items-center space-x-1">
                      <Users className="w-3 h-3" />
                      <span>{th.participants.join(', ') || 'Unknown'}</span>
                    </span>
                    <span>
                      Span: {th.start_at || 'N/A'} &rarr; {th.end_at || 'N/A'}
                    </span>
                  </div>
                  <p className="text-[11px] text-teal-300/90">Grouping evidence: {th.evidence_reason}</p>
                </div>

                <div className="flex items-center space-x-1.5 text-[11px]">
                  {th.user_status !== 'confirmed' && (
                    <button
                      onClick={() => handleAction(th.id, 'confirm')}
                      className="flex items-center space-x-1 px-2.5 py-1 bg-emerald-700/60 hover:bg-emerald-600 text-white rounded-lg"
                    >
                      <CheckCircle2 className="w-3 h-3" />
                      <span>Confirm</span>
                    </button>
                  )}
                  <button
                    onClick={() => handleAction(th.id, 'ignore')}
                    className="flex items-center space-x-1 px-2.5 py-1 bg-slate-700 hover:bg-red-900/70 text-slate-200 rounded-lg"
                  >
                    <Ban className="w-3 h-3" />
                    <span>Ignore Grouping</span>
                  </button>
                </div>
              </div>

              <div className="space-y-2 border-t border-slate-700/60 pt-3">
                {th.messages.map((m) => (
                  <div
                    key={m.message_id}
                    className="bg-slate-900/70 border border-slate-700/60 rounded-lg p-2.5 text-xs space-y-1"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] text-slate-400">
                      <div className="flex items-center space-x-2">
                        <span className="font-mono text-emerald-400">{m.raw_timestamp}</span>
                        <span className="font-semibold text-slate-200">{m.sender || 'System'}</span>
                        <span className="text-[10px] font-mono text-slate-500">L{m.line_start}</span>
                      </div>
                      <div className="flex items-center space-x-2">
                        <button
                          onClick={() => handleTranslate(m.message_id, m.content)}
                          className="inline-flex items-center space-x-1 text-sky-400 hover:text-sky-300"
                        >
                          <Languages className="w-3 h-3" />
                          <span>Translate</span>
                        </button>
                        <button
                          onClick={() => handleAction(th.id, 'unlink_message', m.message_id)}
                          className="inline-flex items-center space-x-1 text-slate-400 hover:text-red-300"
                        >
                          <Unlink className="w-3 h-3" />
                          <span>Unlink</span>
                        </button>
                      </div>
                    </div>
                    <p className="text-slate-100 whitespace-pre-wrap">{m.content}</p>
                    {translations[m.message_id] && (
                      <div className="bg-sky-950/30 border border-sky-800/40 rounded p-2 text-[11px] text-sky-200">
                        <span className="font-semibold uppercase text-[10px] mr-1.5">
                          Translated ({translations[m.message_id].target_language}, {translations[m.message_id].method}):
                        </span>
                        {translations[m.message_id].translated_text}
                      </div>
                    )}
                  </div>
                ))}
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
};

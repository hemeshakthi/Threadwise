import React, { useState } from 'react';
import { Source, ChatMessage } from '../types';
import { api } from '../api/client';
import {
  FileText,
  Trash2,
  Eye,
  CheckCircle2,
  AlertTriangle,
  XCircle,
  Clock,
  MessageSquare,
  ShieldAlert,
  Image,
} from 'lucide-react';

interface Props {
  workspaceId: string;
  sources: Source[];
  onDeleteSource: (sourceId: string) => Promise<void>;
}

export const SourceList: React.FC<Props> = ({ workspaceId, sources, onDeleteSource }) => {
  const [inspectingSource, setInspectingSource] = useState<Source | null>(null);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [totalMessages, setTotalMessages] = useState(0);
  const [loadingMessages, setLoadingMessages] = useState(false);
  const [inspectError, setInspectError] = useState<string | null>(null);
  const [confirmDeleteId, setConfirmDeleteId] = useState<string | null>(null);
  const [retryingId, setRetryingId] = useState<string | null>(null);
  const [actionMsg, setActionMsg] = useState<string | null>(null);

  const handleRetryExtract = async (src: Source) => {
    setRetryingId(src.id);
    setActionMsg(null);
    try {
      await api.triggerExtract(workspaceId);
      setActionMsg(`Re-indexed intelligence for "${src.filename}".`);
    } catch (err: any) {
      setInspectError(err.message || 'Retry failed');
    } finally {
      setRetryingId(null);
    }
  };

  const handleInspect = async (src: Source) => {
    setInspectingSource(src);
    setLoadingMessages(true);
    setInspectError(null);
    try {
      const data = await api.getSourceMessages(workspaceId, src.id, 150, 0);
      setMessages(data.messages);
      setTotalMessages(data.total);
    } catch (err: any) {
      setInspectError(err.message || 'Failed to load messages');
    } finally {
      setLoadingMessages(false);
    }
  };

  const getStatusBadge = (status: Source['status'], warnings: number) => {
    if (status === 'completed') {
      return (
        <span className="inline-flex items-center space-x-1 text-[11px] font-medium text-emerald-400 bg-emerald-950/40 border border-emerald-800/60 px-2 py-0.5 rounded-full">
          <CheckCircle2 className="w-3 h-3" />
          <span>Indexed</span>
        </span>
      );
    }
    if (status === 'partially_processed') {
      return (
        <span className="inline-flex items-center space-x-1 text-[11px] font-medium text-amber-400 bg-amber-950/40 border border-amber-800/60 px-2 py-0.5 rounded-full">
          <AlertTriangle className="w-3 h-3" />
          <span>{warnings} warnings</span>
        </span>
      );
    }
    return (
      <span className="inline-flex items-center space-x-1 text-[11px] font-medium text-red-400 bg-red-950/40 border border-red-800/60 px-2 py-0.5 rounded-full">
        <XCircle className="w-3 h-3" />
        <span>Failed</span>
      </span>
    );
  };

  return (
    <div className="bg-slate-800/80 backdrop-blur border border-slate-700/60 rounded-xl p-5 shadow-lg">
      <div className="flex items-center justify-between mb-4">
        <div className="flex items-center space-x-2 text-emerald-400 font-semibold text-sm">
          <FileText className="w-4 h-4" />
          <span>INGESTED SOURCES ({sources.length})</span>
        </div>
        {actionMsg && <span className="text-xs text-emerald-300">{actionMsg}</span>}
      </div>

      {sources.length === 0 ? (
        <div className="text-center py-8 text-slate-400 text-xs">
          No sources ingested in this workspace yet. Upload a WhatsApp export or project document above.
        </div>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs text-slate-300">
            <thead className="bg-slate-900/60 text-slate-400 uppercase text-[10px] tracking-wider border-b border-slate-700/60">
              <tr>
                <th className="py-2.5 px-3">Filename</th>
                <th className="py-2.5 px-3">Type</th>
                <th className="py-2.5 px-3">Size</th>
                <th className="py-2.5 px-3">Records</th>
                <th className="py-2.5 px-3">Status</th>
                <th className="py-2.5 px-3 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-700/40">
              {sources.map((s) => (
                <tr key={s.id} className="hover:bg-slate-700/20 transition">
                  <td className="py-3 px-3 font-medium text-slate-200 flex items-center space-x-2">
                    <FileText className="w-3.5 h-3.5 text-emerald-400 flex-shrink-0" />
                    <span className="truncate max-w-[200px]" title={s.filename}>
                      {s.filename}
                    </span>
                  </td>
                  <td className="py-3 px-3 uppercase text-[10px] font-mono text-slate-400">
                    {s.file_type}
                  </td>
                  <td className="py-3 px-3 text-slate-400">
                    {(s.file_size / 1024).toFixed(1)} KB
                  </td>
                  <td className="py-3 px-3 font-semibold text-slate-200">
                    {s.record_count} {s.file_type === 'whatsapp' ? 'msgs' : 'blocks'}
                  </td>
                  <td className="py-3 px-3">{getStatusBadge(s.status, s.warning_count)}</td>
                  <td className="py-3 px-3 text-right space-x-1.5">
                    <button
                      onClick={() => handleRetryExtract(s)}
                      disabled={retryingId === s.id}
                      className="px-2 py-1 text-[11px] text-sky-300 hover:bg-slate-700/50 rounded transition focus-visible:ring-2 focus-visible:ring-emerald-400"
                      title="Re-run extraction on source"
                    >
                      {retryingId === s.id ? 'Running...' : 'Re-extract'}
                    </button>
                    {s.file_type === 'whatsapp' && (
                      <button
                        onClick={() => handleInspect(s)}
                        className="p-1.5 text-slate-400 hover:text-emerald-400 hover:bg-slate-700/40 rounded transition focus-visible:ring-2 focus-visible:ring-emerald-400"
                        title="Inspect parsed messages"
                      >
                        <Eye className="w-3.5 h-3.5" />
                      </button>
                    )}
                    {confirmDeleteId === s.id ? (
                      <>
                        <button
                          onClick={() => { setConfirmDeleteId(null); onDeleteSource(s.id); }}
                          className="px-2 py-1 rounded bg-red-700 hover:bg-red-600 text-white text-[11px] font-semibold"
                        >
                          Confirm
                        </button>
                        <button
                          onClick={() => setConfirmDeleteId(null)}
                          className="px-2 py-1 rounded bg-slate-700 text-slate-200 text-[11px]"
                        >
                          Cancel
                        </button>
                      </>
                    ) : (
                      <button
                        onClick={() => setConfirmDeleteId(s.id)}
                        className="p-1.5 text-slate-400 hover:text-red-400 hover:bg-slate-700/40 rounded transition focus-visible:ring-2 focus-visible:ring-red-400"
                        title="Delete source"
                      >
                        <Trash2 className="w-3.5 h-3.5" />
                      </button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {/* Inspect Modal */}
      {inspectingSource && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 backdrop-blur-sm p-4">
          <div className="bg-slate-900 border border-slate-700 rounded-2xl w-full max-w-3xl h-[80vh] flex flex-col shadow-2xl overflow-hidden">
            <div className="p-4 bg-slate-800 border-b border-slate-700 flex items-center justify-between">
              <div>
                <h3 className="font-bold text-slate-100 text-sm flex items-center space-x-2">
                  <MessageSquare className="w-4 h-4 text-emerald-400" />
                  <span>Parsed Messages: {inspectingSource.filename}</span>
                </h3>
                <p className="text-[11px] text-slate-400">
                  Showing {messages.length} of {totalMessages} messages with line coordinates and evidence tags
                </p>
              </div>
              <button
                onClick={() => setInspectingSource(null)}
                className="text-slate-400 hover:text-slate-200 text-sm font-semibold p-1"
              >
                ✕
              </button>
            </div>

            <div className="flex-1 overflow-y-auto p-4 space-y-2.5">
              {loadingMessages ? (
                <div className="text-center py-12 text-slate-400 text-xs">Loading messages...</div>
              ) : inspectError ? (
                <div className="p-4 bg-red-950/40 border border-red-800/60 rounded-lg text-xs text-red-300 text-center">
                  {inspectError}
                </div>
              ) : (
                messages.map((m) => (
                  <div
                    key={m.id}
                    className="p-2.5 rounded-lg bg-slate-800/60 border border-slate-700/60 text-xs"
                  >
                    <div className="flex items-center justify-between text-[10px] text-slate-400 mb-1">
                      <div className="flex items-center space-x-2">
                        <span className="font-mono text-emerald-400 font-semibold">
                          L{m.line_start}{m.line_start !== m.line_end ? `-${m.line_end}` : ''}
                        </span>
                        <span>•</span>
                        <span className="flex items-center space-x-1">
                          <Clock className="w-3 h-3" />
                          <span>{m.raw_timestamp}</span>
                        </span>
                      </div>
                      <div className="flex items-center space-x-1">
                        {m.is_system && (
                          <span className="bg-slate-700 text-slate-300 px-1.5 py-0.5 rounded text-[9px] uppercase">
                            System
                          </span>
                        )}
                        {m.is_media && (
                          <span className="bg-blue-950/80 border border-blue-700 text-blue-300 px-1.5 py-0.5 rounded text-[9px] flex items-center space-x-1">
                            <Image className="w-2.5 h-2.5" />
                            <span>Media Omitted</span>
                          </span>
                        )}
                        {m.is_deleted && (
                          <span className="bg-red-950/80 border border-red-700 text-red-300 px-1.5 py-0.5 rounded text-[9px] flex items-center space-x-1">
                            <ShieldAlert className="w-2.5 h-2.5" />
                            <span>Deleted</span>
                          </span>
                        )}
                        {m.is_edited && (
                          <span className="bg-amber-950/80 border border-amber-700 text-amber-300 px-1.5 py-0.5 rounded text-[9px]">
                            Edited
                          </span>
                        )}
                      </div>
                    </div>
                    {m.sender && (
                      <div className="font-semibold text-emerald-300 text-[11px] mb-0.5">
                        {m.sender}:
                      </div>
                    )}
                    <p className="text-slate-200 whitespace-pre-wrap font-sans text-xs">
                      {m.content}
                    </p>
                  </div>
                ))
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  );
};

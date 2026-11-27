import React, { useEffect, useState } from 'react';
import { ResolvedCitation, ChatMessage, DocumentBlockItem } from '../types';
import { api } from '../api/client';
import { X, FileText, Clock, User, MapPin, Loader2 } from 'lucide-react';

interface Props {
  workspaceId: string;
  citation: ResolvedCitation;
  onClose: () => void;
}

export const EvidenceModal: React.FC<Props> = ({ workspaceId, citation, onClose }) => {
  const [contextMessages, setContextMessages] = useState<ChatMessage[]>([]);
  const [contextBlocks, setContextBlocks] = useState<DocumentBlockItem[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    setContextMessages([]);
    setContextBlocks([]);
    if (citation.target_type === 'message' && citation.line_start) {
      setLoading(true);
      const offset = Math.max(0, citation.line_start - 15);
      api
        .getSourceMessages(workspaceId, citation.source_id, 25, offset)
        .then((res) => setContextMessages(res.messages))
        .catch((err: any) => setError(err.message || 'Failed to load context'))
        .finally(() => setLoading(false));
    } else if (citation.target_type === 'document_block') {
      setLoading(true);
      api
        .getSourceBlocks(workspaceId, citation.source_id, 50, 0)
        .then((res) => setContextBlocks(res.blocks))
        .catch((err: any) => setError(err.message || 'Failed to load document blocks'))
        .finally(() => setLoading(false));
    }
  }, [workspaceId, citation]);

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 backdrop-blur-sm p-4"
      data-testid="evidence-modal"
    >
      <div className="bg-slate-900 border border-slate-700 rounded-2xl w-full max-w-2xl max-h-[82vh] flex flex-col shadow-2xl overflow-hidden">
        {/* Header */}
        <div className="p-4 bg-slate-800 border-b border-slate-700 flex items-start justify-between">
          <div>
            <div className="flex items-center space-x-2 text-emerald-400 text-xs font-semibold uppercase tracking-wide">
              <FileText className="w-4 h-4" />
              <span>Verified Source Evidence</span>
            </div>
            <h3 className="font-bold text-slate-100 text-sm mt-1">
              {citation.source_filename} (v{citation.source_version})
            </h3>
            <div className="flex flex-wrap items-center gap-3 mt-1.5 text-[11px] text-slate-400">
              {citation.sender && (
                <span className="flex items-center space-x-1 text-emerald-300 font-medium">
                  <User className="w-3 h-3" />
                  <span>{citation.sender}</span>
                </span>
              )}
              {citation.raw_timestamp && (
                <span className="flex items-center space-x-1">
                  <Clock className="w-3 h-3" />
                  <span>{citation.raw_timestamp}</span>
                </span>
              )}
              {citation.line_start && (
                <span className="flex items-center space-x-1 font-mono text-slate-300">
                  <MapPin className="w-3 h-3 text-emerald-400" />
                  <span>
                    Line {citation.line_start}
                    {citation.line_end && citation.line_end !== citation.line_start
                      ? `-${citation.line_end}`
                      : ''}
                  </span>
                </span>
              )}
              {citation.heading && (
                <span className="font-mono text-teal-300">Section: {citation.heading}</span>
              )}
            </div>
          </div>
          <button
            onClick={onClose}
            className="text-slate-400 hover:text-slate-200 p-1 rounded-lg"
            aria-label="Close evidence viewer"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        {/* Exact Excerpt Box */}
        <div className="p-4 bg-emerald-950/30 border-b border-emerald-800/40">
          <div className="text-[10px] font-semibold uppercase tracking-wider text-emerald-400 mb-1">
            Cited Excerpt
          </div>
          <p className="text-sm text-slate-100 whitespace-pre-wrap font-medium">
            "{citation.exact_excerpt}"
          </p>
        </div>

        {/* Surrounding Source Context */}
        <div className="flex-1 overflow-y-auto p-4 space-y-2">
          <div className="text-[10px] font-semibold uppercase tracking-wider text-slate-400 mb-2">
            Surrounding Conversation Context
          </div>
          {loading ? (
            <div className="flex items-center justify-center py-8 text-xs text-slate-400 space-x-2">
              <Loader2 className="w-4 h-4 animate-spin text-emerald-400" />
              <span>Loading original source context...</span>
            </div>
          ) : error ? (
            <div className="text-xs text-red-400 py-4">{error}</div>
          ) : contextMessages.length > 0 ? (
            contextMessages.map((m) => {
              const isTarget = m.id === citation.message_id;
              return (
                <div
                  key={m.id}
                  className={`p-2.5 rounded-lg border text-xs transition ${
                    isTarget
                      ? 'bg-emerald-950/60 border-emerald-500 ring-1 ring-emerald-500/40'
                      : 'bg-slate-800/50 border-slate-700/50 opacity-80'
                  }`}
                >
                  <div className="flex items-center justify-between text-[10px] text-slate-400 mb-0.5">
                    <span className="font-mono text-emerald-400">
                      L{m.line_start}
                      {m.line_end !== m.line_start ? `-${m.line_end}` : ''}
                    </span>
                    <span>{m.raw_timestamp}</span>
                  </div>
                  {m.sender && (
                    <span className="font-semibold text-emerald-300 mr-1.5">{m.sender}:</span>
                  )}
                  <span className="text-slate-200 whitespace-pre-wrap">{m.content}</span>
                </div>
              );
            })
          ) : contextBlocks.length > 0 ? (
            contextBlocks.map((b) => {
              const isTarget = b.id === citation.block_id;
              return (
                <div
                  key={b.id}
                  className={`p-2.5 rounded-lg border text-xs transition ${
                    isTarget
                      ? 'bg-emerald-950/60 border-emerald-500 ring-1 ring-emerald-500/40'
                      : 'bg-slate-800/50 border-slate-700/50 opacity-85'
                  }`}
                >
                  <div className="flex flex-wrap items-center justify-between text-[10px] text-teal-300 mb-1">
                    <span className="font-mono">
                      {b.page_number ? `Page ${b.page_number} ` : ''}
                      {b.slide_number ? `Slide ${b.slide_number} ` : ''}
                      {b.sheet_name ? `Sheet ${b.sheet_name} ` : ''}
                      {b.cell_range ? `${b.cell_range} ` : ''}
                      {b.heading ? `• ${b.heading}` : ''}
                    </span>
                    <span className="text-slate-400 uppercase">{b.block_type}</span>
                  </div>
                  <p className="text-slate-200 whitespace-pre-wrap">{b.content}</p>
                </div>
              );
            })
          ) : (
            <div className="text-xs text-slate-400">
              Document block coordinate: {citation.page_number ? `Page ${citation.page_number}` : ''}
              {citation.slide_number ? `Slide ${citation.slide_number}` : ''}
              {citation.sheet_name ? `Sheet ${citation.sheet_name} ${citation.cell_range || ''}` : ''}
              {!citation.page_number && !citation.slide_number && !citation.sheet_name ? citation.heading || 'Primary block' : ''}
            </div>
          )}
        </div>
      </div>
    </div>
  );
};

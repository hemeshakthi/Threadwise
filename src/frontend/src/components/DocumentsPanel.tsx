import React, { useEffect, useState } from 'react';
import {
  Source,
  IngestionReport,
  SourceVersion,
  DocumentBlockItem,
  DocumentSearchHit,
  VersionComparisonResponse,
  ResolvedCitation,
} from '../types';
import { api } from '../api/client';
import { SourceUploader } from './SourceUploader';
import { EvidenceModal } from './EvidenceModal';
import {
  AlertTriangle,
  CheckCircle2,
  Eye,
  FileDiff,
  FileText,
  History,
  Loader2,
  RefreshCw,
  Search,
  ShieldCheck,
  X,
} from 'lucide-react';

interface Props {
  workspaceId: string;
  sources: Source[];
  onSourcesChanged: () => void;
  onUploaded: (report: IngestionReport) => void;
}

export const DocumentsPanel: React.FC<Props> = ({
  workspaceId,
  sources,
  onSourcesChanged,
  onUploaded,
}) => {
  const [searchQuery, setSearchQuery] = useState('');
  const [searchType, setSearchType] = useState('');
  const [searchHits, setSearchHits] = useState<DocumentSearchHit[] | null>(null);
  const [searching, setSearching] = useState(false);

  const [previewSource, setPreviewSource] = useState<Source | null>(null);
  const [previewBlocks, setPreviewBlocks] = useState<DocumentBlockItem[]>([]);
  const [previewLoading, setPreviewLoading] = useState(false);

  const [versionsSource, setVersionsSource] = useState<Source | null>(null);
  const [versions, setVersions] = useState<SourceVersion[]>([]);
  const [versionsLoading, setVersionsLoading] = useState(false);

  const [compareSourceA, setCompareSourceA] = useState('');
  const [compareSourceB, setCompareSourceB] = useState('');
  const [compareResult, setCompareResult] = useState<VersionComparisonResponse | null>(null);
  const [comparing, setComparing] = useState(false);

  const [busySourceId, setBusySourceId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [activeCitation, setActiveCitation] = useState<ResolvedCitation | null>(null);

  const docs = sources.filter((s) => s.file_type !== 'whatsapp');

  useEffect(() => {
    if (sources.length > 0 && !compareSourceA) {
      const firstDoc = docs[0] || sources[0];
      setCompareSourceA(firstDoc.id);
      setCompareSourceB((docs[1] || firstDoc).id);
    }
  }, [sources.length]);

  const handleSearch = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!searchQuery.trim()) {
      setSearchHits(null);
      return;
    }
    setSearching(true);
    setError(null);
    try {
      const res = await api.searchDocuments(workspaceId, searchQuery.trim(), searchType || undefined);
      setSearchHits(res.results);
    } catch (err: any) {
      setError(err.message || 'Document search failed');
    } finally {
      setSearching(false);
    }
  };

  const openPreview = async (src: Source, versionId?: string) => {
    setPreviewSource(src);
    setPreviewLoading(true);
    setError(null);
    try {
      const res = await api.getSourceBlocks(workspaceId, src.id, 150, 0, versionId);
      setPreviewBlocks(res.blocks);
    } catch (err: any) {
      setError(err.message || 'Failed to load document preview');
    } finally {
      setPreviewLoading(false);
    }
  };

  const openVersions = async (src: Source) => {
    setVersionsSource(src);
    setVersionsLoading(true);
    setError(null);
    try {
      const list = await api.listSourceVersions(workspaceId, src.id);
      setVersions(list);
    } catch (err: any) {
      setError(err.message || 'Failed to fetch version history');
    } finally {
      setVersionsLoading(false);
    }
  };

  const handleRetry = async (src: Source) => {
    setBusySourceId(src.id);
    setError(null);
    setNotice(null);
    try {
      const rep = await api.retrySource(workspaceId, src.id);
      setNotice(`Retried ${src.filename}: ${rep.status} (${rep.interpretation_status || 'interpreted'})`);
      onSourcesChanged();
    } catch (err: any) {
      setError(err.message || `Retry failed for ${src.filename}`);
    } finally {
      setBusySourceId(null);
    }
  };

  const handleConfirmVersion = async (sourceId: string, versionId: string) => {
    setError(null);
    setNotice(null);
    try {
      const updated = await api.confirmSourceVersion(workspaceId, sourceId, versionId);
      setNotice(`Confirmed authoritative version for ${updated.filename}.`);
      const list = await api.listSourceVersions(workspaceId, sourceId);
      setVersions(list);
      onSourcesChanged();
    } catch (err: any) {
      setError(err.message || 'Failed to confirm version');
    }
  };

  const handleCompare = async () => {
    if (!compareSourceA) return;
    setComparing(true);
    setError(null);
    try {
      const res = await api.compareVersions(workspaceId, {
        source_a_id: compareSourceA,
        source_b_id: compareSourceB && compareSourceB !== compareSourceA ? compareSourceB : undefined,
      });
      setCompareResult(res);
    } catch (err: any) {
      setError(err.message || 'Comparison failed');
    } finally {
      setComparing(false);
    }
  };

  const statusPill = (s: Source) => {
    if (s.interpretation_status === 'not_yet_interpreted') {
      return (
        <span className="px-2 py-0.5 rounded-full text-[10px] font-semibold bg-amber-950/60 text-amber-300 border border-amber-700/60">
          OCR unavailable (not yet interpreted)
        </span>
      );
    }
    if (s.interpretation_status === 'transcription_unavailable') {
      return (
        <span className="px-2 py-0.5 rounded-full text-[10px] font-semibold bg-amber-950/60 text-amber-300 border border-amber-700/60">
          Transcription unavailable
        </span>
      );
    }
    if (s.status === 'failed') {
      return (
        <span className="px-2 py-0.5 rounded-full text-[10px] font-semibold bg-red-950/60 text-red-300 border border-red-700/60">
          Failed
        </span>
      );
    }
    return (
      <span className="px-2 py-0.5 rounded-full text-[10px] font-semibold bg-emerald-950/60 text-emerald-300 border border-emerald-700/60">
        {s.status}
      </span>
    );
  };

  return (
    <div className="space-y-6" data-testid="documents-panel">
      <SourceUploader workspaceId={workspaceId} onUploaded={onUploaded} />

      {error && (
        <div className="bg-red-950/40 border border-red-700/60 rounded-xl px-4 py-2.5 text-xs text-red-200 flex items-center justify-between">
          <span>{error}</span>
          <button onClick={() => setError(null)} className="underline">Dismiss</button>
        </div>
      )}

      {notice && (
        <div className="bg-emerald-950/40 border border-emerald-700/60 rounded-xl px-4 py-2.5 text-xs text-emerald-200 flex items-center justify-between">
          <span>{notice}</span>
          <button onClick={() => setNotice(null)} className="underline">Dismiss</button>
        </div>
      )}

      {/* Document Search */}
      <div className="bg-slate-800/80 border border-slate-700/60 rounded-xl p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 className="text-sm font-bold text-slate-100 flex items-center space-x-2">
            <Search className="w-4 h-4 text-emerald-400" />
            <span>Search Interpreted Documents (File, Page, Slide, Sheet/Cell Provenance)</span>
          </h3>
        </div>

        <form onSubmit={handleSearch} className="flex flex-wrap gap-2">
          <input
            type="text"
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            placeholder="Search across PDF, DOCX, PPTX, XLSX, CSV, Markdown, JSON..."
            className="flex-1 min-w-[220px] px-3 py-2 bg-slate-900 border border-slate-700 rounded-lg text-xs text-slate-100 placeholder-slate-500"
          />
          <select
            value={searchType}
            onChange={(e) => setSearchType(e.target.value)}
            aria-label="Filter document search by type"
            className="px-2.5 py-2 bg-slate-900 border border-slate-700 rounded-lg text-xs text-slate-200"
          >
            <option value="">All Formats</option>
            <option value="pdf">PDF</option>
            <option value="docx">DOCX</option>
            <option value="pptx">PPTX</option>
            <option value="xlsx">XLSX</option>
            <option value="csv">CSV</option>
            <option value="markdown">Markdown</option>
            <option value="json">JSON</option>
            <option value="text">TXT</option>
          </select>
          <button
            type="submit"
            disabled={searching}
            className="px-4 py-2 bg-emerald-600 hover:bg-emerald-500 text-white rounded-lg text-xs font-semibold"
          >
            {searching ? 'Searching...' : 'Search Docs'}
          </button>
        </form>

        {searchHits !== null && (
          <div className="space-y-2 pt-1" data-testid="doc-search-results">
            {searchHits.length === 0 ? (
              <p className="text-xs text-slate-400">
                No matching interpreted document blocks found. Uninterpreted images/audio are excluded cleanly.
              </p>
            ) : (
              searchHits.map((hit) => (
                <div
                  key={hit.block_id}
                  className="bg-slate-900/70 border border-slate-700/70 rounded-lg p-3 flex items-start justify-between gap-3"
                >
                  <div className="space-y-1 min-w-0">
                    <div className="text-xs font-semibold text-emerald-300">
                      {hit.filename} (v{hit.version_number}) • <span className="text-teal-300">{hit.location}</span>
                    </div>
                    <p className="text-xs text-slate-200 whitespace-pre-wrap">{hit.content}</p>
                  </div>
                  {hit.citation && (
                    <button
                      onClick={() => setActiveCitation(hit.citation)}
                      className="text-[11px] text-emerald-400 hover:text-emerald-300 underline shrink-0"
                    >
                      Verify Source
                    </button>
                  )}
                </div>
              ))
            )}
          </div>
        )}
      </div>

      {/* Uploaded Documents & Multimodal Status */}
      <div className="bg-slate-800/80 border border-slate-700/60 rounded-xl p-5 space-y-3">
        <h3 className="text-sm font-bold text-slate-100 flex items-center space-x-2">
          <FileText className="w-4 h-4 text-sky-400" />
          <span>Documents & Media Files ({docs.length})</span>
        </h3>

        {docs.length === 0 ? (
          <p className="text-xs text-slate-400 py-4 text-center">
            No documents or media files uploaded yet. Upload PDF, DOCX, PPTX, XLSX, CSV, Markdown, JSON, Image, or Audio files above.
          </p>
        ) : (
          <div className="divide-y divide-slate-700/60">
            {docs.map((doc) => (
              <div key={doc.id} className="py-3 flex flex-wrap items-center justify-between gap-3">
                <div className="space-y-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="text-sm font-semibold text-slate-100">{doc.filename}</span>
                    <span className="text-[10px] font-mono bg-slate-900 px-1.5 py-0.5 rounded text-slate-300 border border-slate-700">
                      {doc.file_type.toUpperCase()} • v{doc.version}
                    </span>
                    {statusPill(doc)}
                    {doc.version_order_ambiguous && (
                      <span className="inline-flex items-center space-x-1 px-2 py-0.5 rounded-full text-[10px] bg-amber-900/60 text-amber-200 border border-amber-600/60">
                        <AlertTriangle className="w-3 h-3" />
                        <span>Ambiguous Version Order</span>
                      </span>
                    )}
                  </div>
                  <div className="text-[11px] text-slate-400 flex flex-wrap gap-3">
                    <span>Hash: <span className="font-mono">{doc.content_hash.slice(0, 12)}</span></span>
                    <span>Blocks: {doc.record_count}</span>
                    <span>{doc.warning_count} warnings</span>
                  </div>
                </div>

                <div className="flex flex-wrap items-center gap-2 text-xs">
                  <button
                    onClick={() => openPreview(doc)}
                    className="flex items-center space-x-1 px-2.5 py-1.5 bg-slate-700 hover:bg-slate-600 text-slate-100 rounded-lg"
                  >
                    <Eye className="w-3.5 h-3.5" />
                    <span>Preview</span>
                  </button>
                  <button
                    onClick={() => openVersions(doc)}
                    className="flex items-center space-x-1 px-2.5 py-1.5 bg-slate-700 hover:bg-slate-600 text-slate-100 rounded-lg"
                  >
                    <History className="w-3.5 h-3.5" />
                    <span>Versions</span>
                  </button>
                  <button
                    onClick={() => handleRetry(doc)}
                    disabled={busySourceId === doc.id}
                    className="flex items-center space-x-1 px-2.5 py-1.5 bg-slate-700 hover:bg-slate-600 disabled:opacity-50 text-slate-100 rounded-lg"
                  >
                    <RefreshCw className={`w-3.5 h-3.5 ${busySourceId === doc.id ? 'animate-spin' : ''}`} />
                    <span>Retry</span>
                  </button>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Version Comparison */}
      {sources.length >= 1 && (
        <div className="bg-slate-800/80 border border-slate-700/60 rounded-xl p-5 space-y-4">
          <h3 className="text-sm font-bold text-slate-100 flex items-center space-x-2">
            <FileDiff className="w-4 h-4 text-teal-400" />
            <span>Compare Versions or Documents (Textual Diff vs Inferred Semantic Shifts)</span>
          </h3>

          <div className="flex flex-wrap items-end gap-3 text-xs">
            <div>
              <label className="block text-slate-400 mb-1">Base Source (or multi-version source)</label>
              <select
                value={compareSourceA}
                onChange={(e) => setCompareSourceA(e.target.value)}
                aria-label="Compare base source"
                className="px-3 py-2 bg-slate-900 border border-slate-700 rounded-lg text-slate-100"
              >
                {sources.map((s) => (
                  <option key={s.id} value={s.id}>
                    {s.filename} (v{s.version})
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label className="block text-slate-400 mb-1">Target Source (optional if comparing versions of Base)</label>
              <select
                value={compareSourceB}
                onChange={(e) => setCompareSourceB(e.target.value)}
                aria-label="Compare target source"
                className="px-3 py-2 bg-slate-900 border border-slate-700 rounded-lg text-slate-100"
              >
                <option value="">Same Source (Compare latest vs previous)</option>
                {sources.map((s) => (
                  <option key={s.id} value={s.id}>
                    {s.filename} (v{s.version})
                  </option>
                ))}
              </select>
            </div>
            <button
              onClick={handleCompare}
              disabled={comparing || !compareSourceA}
              className="px-4 py-2 bg-teal-600 hover:bg-teal-500 disabled:opacity-50 text-white rounded-lg font-semibold"
            >
              {comparing ? 'Comparing...' : 'Compare'}
            </button>
          </div>

          {compareResult && (
            <div className="bg-slate-900/70 border border-slate-700 rounded-xl p-4 space-y-3" data-testid="compare-results">
              {compareResult.ambiguous_version_warning && (
                <div className="bg-amber-950/40 border border-amber-700/60 rounded-lg p-2.5 text-xs text-amber-200">
                  {compareResult.ambiguous_version_warning}
                </div>
              )}

              <div className="flex flex-wrap gap-3 text-xs">
                <span className="px-2.5 py-1 rounded bg-slate-800 text-slate-200">
                  {compareResult.source_a.filename} v{compareResult.source_a.version_number} vs{' '}
                  {compareResult.source_b.filename} v{compareResult.source_b.version_number}
                </span>
                <span className="px-2.5 py-1 rounded bg-emerald-950/60 text-emerald-300">
                  +{compareResult.summary.added_count} Added
                </span>
                <span className="px-2.5 py-1 rounded bg-red-950/60 text-red-300">
                  -{compareResult.summary.removed_count} Removed
                </span>
                <span className="px-2.5 py-1 rounded bg-sky-950/60 text-sky-300">
                  {compareResult.summary.textual_change_count} Textual Changes
                </span>
                <span className="px-2.5 py-1 rounded bg-amber-950/60 text-amber-300">
                  {compareResult.summary.semantic_inferred_change_count} Inferred Semantic Changes
                </span>
              </div>

              {compareResult.changed.map((ch, idx) => (
                <div key={idx} className="border border-slate-700 rounded-lg p-3 space-y-1.5 text-xs">
                  <div className="flex items-center justify-between">
                    <span className="font-mono text-teal-300">{ch.location_a}</span>
                    <span
                      className={`px-2 py-0.5 rounded-full text-[10px] font-semibold ${
                        ch.change_kind === 'semantic_inferred'
                          ? 'bg-amber-900/70 text-amber-200'
                          : 'bg-sky-900/70 text-sky-200'
                      }`}
                    >
                      {ch.change_kind === 'semantic_inferred' ? 'Inferred Semantic Change' : 'Textual Diff'}
                    </span>
                  </div>
                  {ch.semantic_signals.length > 0 && (
                    <div className="text-[11px] text-amber-300">
                      {ch.semantic_signals.join(' • ')}
                    </div>
                  )}
                  <pre className="bg-slate-950 p-2 rounded text-[11px] text-slate-300 overflow-x-auto">
                    {ch.diff_lines.join('\n') || `- ${ch.old_content}\n+ ${ch.new_content}`}
                  </pre>
                </div>
              ))}

              {compareResult.added.map((ad, idx) => (
                <div key={`add-${idx}`} className="border border-emerald-800/50 bg-emerald-950/20 rounded-lg p-3 text-xs">
                  <div className="font-semibold text-emerald-300">ADDED • {ad.location}</div>
                  <p className="text-slate-200 mt-1 whitespace-pre-wrap">{ad.new_content}</p>
                </div>
              ))}

              {compareResult.removed.map((rm, idx) => (
                <div key={`rm-${idx}`} className="border border-red-800/50 bg-red-950/20 rounded-lg p-3 text-xs">
                  <div className="font-semibold text-red-300">REMOVED • {rm.location}</div>
                  <p className="text-slate-300 mt-1 line-through whitespace-pre-wrap">{rm.old_content}</p>
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {/* Preview Modal */}
      {previewSource && (
        <div className="fixed inset-0 z-40 flex items-center justify-center bg-black/75 backdrop-blur-sm p-4">
          <div className="bg-slate-900 border border-slate-700 rounded-2xl w-full max-w-2xl max-h-[85vh] flex flex-col overflow-hidden">
            <div className="p-4 bg-slate-800 border-b border-slate-700 flex items-center justify-between">
              <div>
                <h3 className="font-bold text-slate-100 text-sm">
                  Extracted Content Preview: {previewSource.filename}
                </h3>
                <p className="text-xs text-slate-400">
                  Status: {previewSource.status} • {previewSource.interpretation_status || 'interpreted'}
                </p>
              </div>
              <button onClick={() => setPreviewSource(null)} className="text-slate-400 hover:text-white">
                <X className="w-4 h-4" />
              </button>
            </div>
            <div className="flex-1 overflow-y-auto p-4 space-y-2.5 text-xs">
              {previewLoading ? (
                <div className="flex items-center justify-center py-8 space-x-2 text-slate-400">
                  <Loader2 className="w-4 h-4 animate-spin text-emerald-400" />
                  <span>Loading blocks...</span>
                </div>
              ) : previewBlocks.length === 0 ? (
                <div className="bg-amber-950/30 border border-amber-700/50 rounded-lg p-4 text-amber-200">
                  {previewSource.interpretation_status === 'not_yet_interpreted'
                    ? 'Image stored safely, but no OCR/vision engine is configured. Marked as not yet interpreted; contents are not searchable.'
                    : previewSource.interpretation_status === 'transcription_unavailable'
                    ? 'Media file stored safely, but no transcription engine is configured. Marked as transcription unavailable; contents are not searchable.'
                    : 'No extracted blocks stored for this source.'}
                </div>
              ) : (
                previewBlocks.map((b) => (
                  <div key={b.id} className="bg-slate-800/70 border border-slate-700 rounded-lg p-3 space-y-1">
                    <div className="flex flex-wrap items-center justify-between text-[11px] text-teal-300 font-mono">
                      <span>
                        {b.page_number ? `Page ${b.page_number} ` : ''}
                        {b.slide_number ? `Slide ${b.slide_number} ` : ''}
                        {b.sheet_name ? `Sheet ${b.sheet_name} ` : ''}
                        {b.cell_range || ''} {b.heading ? `• ${b.heading}` : ''}
                      </span>
                      <span className="text-slate-400">{b.block_type}</span>
                    </div>
                    <p className="text-slate-200 whitespace-pre-wrap">{b.content}</p>
                  </div>
                ))
              )}
            </div>
          </div>
        </div>
      )}

      {/* Versions Modal */}
      {versionsSource && (
        <div className="fixed inset-0 z-40 flex items-center justify-center bg-black/75 backdrop-blur-sm p-4">
          <div className="bg-slate-900 border border-slate-700 rounded-2xl w-full max-w-xl max-h-[82vh] flex flex-col overflow-hidden">
            <div className="p-4 bg-slate-800 border-b border-slate-700 flex items-center justify-between">
              <h3 className="font-bold text-slate-100 text-sm">
                Version History: {versionsSource.filename}
              </h3>
              <button onClick={() => setVersionsSource(null)} className="text-slate-400 hover:text-white">
                <X className="w-4 h-4" />
              </button>
            </div>
            <div className="flex-1 overflow-y-auto p-4 space-y-2.5 text-xs">
              {versionsLoading ? (
                <div className="text-slate-400 py-4 text-center">Loading versions...</div>
              ) : (
                versions.map((v) => (
                  <div key={v.id} className="bg-slate-800/70 border border-slate-700 rounded-lg p-3 flex items-center justify-between gap-3">
                    <div className="space-y-1">
                      <div className="flex items-center space-x-2">
                        <span className="font-bold text-slate-100">v{v.version_number}</span>
                        {v.is_authoritative ? (
                          <span className="inline-flex items-center space-x-1 px-2 py-0.5 rounded-full bg-emerald-950 text-emerald-300 border border-emerald-700 text-[10px]">
                            <CheckCircle2 className="w-3 h-3" />
                            <span>Authoritative</span>
                          </span>
                        ) : (
                          <span className="px-2 py-0.5 rounded-full bg-slate-700 text-slate-300 text-[10px]">
                            Non-active
                          </span>
                        )}
                        {v.version_order_ambiguous && (
                          <span className="px-2 py-0.5 rounded-full bg-amber-900/70 text-amber-200 text-[10px]">
                            Ambiguous order
                          </span>
                        )}
                      </div>
                      <div className="text-[11px] text-slate-400 font-mono">
                        {v.content_hash.slice(0, 12)} • parser v{v.parser_version} • {v.recorded_at}
                      </div>
                    </div>
                    {!v.is_authoritative && (
                      <button
                        onClick={() => handleConfirmVersion(versionsSource.id, v.id)}
                        className="flex items-center space-x-1 px-2.5 py-1.5 bg-emerald-600 hover:bg-emerald-500 text-white rounded-lg text-[11px] font-semibold shrink-0"
                      >
                        <ShieldCheck className="w-3.5 h-3.5" />
                        <span>Confirm Authoritative</span>
                      </button>
                    )}
                  </div>
                ))
              )}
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

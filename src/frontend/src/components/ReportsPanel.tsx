import React, { useEffect, useState } from 'react';
import { api } from '../api/client';
import { GeneratedReportItem, ResolvedCitation } from '../types';
import { EvidenceModal } from './EvidenceModal';
import {
  AlertTriangle,
  Archive,
  Download,
  Eye,
  FileSpreadsheet,
  FileText,
  RefreshCw,
  Save,
  Trash2,
} from 'lucide-react';

interface ReportsPanelProps {
  workspaceId: string;
}

const REPORT_TYPES = [
  { id: 'daily_weekly_pulse', label: 'Daily / Weekly Project Pulse' },
  { id: 'date_range_summary', label: 'Selected Date-Range Summary' },
  { id: 'meeting_recap', label: 'Meeting Recap & Action Items' },
  { id: 'project_handover', label: 'Project Handover Briefing' },
  { id: 'decision_history', label: 'Decision History & Changes' },
  { id: 'task_ownership', label: 'Task Ownership & Open Work' },
  { id: 'milestone_dependency', label: 'Milestones & Dependencies' },
  { id: 'technical_architecture', label: 'Technical Architecture Brief' },
  { id: 'onboarding_brief', label: 'New Member Onboarding Brief' },
];

export const ReportsPanel: React.FC<ReportsPanelProps> = ({ workspaceId }) => {
  const [reports, setReports] = useState<GeneratedReportItem[]>([]);
  const [selected, setSelected] = useState<GeneratedReportItem | null>(null);
  const [editedMd, setEditedMd] = useState('');
  const [reportType, setReportType] = useState('project_handover');
  const [startDate, setStartDate] = useState('');
  const [endDate, setEndDate] = useState('');
  const [role, setRole] = useState('General Contributor');
  const [generating, setGenerating] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [activeCitation, setActiveCitation] = useState<ResolvedCitation | null>(null);

  const loadReports = async (selectId?: string) => {
    setError(null);
    try {
      const list = await api.listReports(workspaceId);
      setReports(list);
      const target = selectId ? list.find((r) => r.id === selectId) : list[0];
      if (target) {
        setSelected(target);
        setEditedMd(target.edited_markdown);
      } else {
        setSelected(null);
        setEditedMd('');
      }
    } catch (err: any) {
      setError(err.message || 'Failed to load reports');
    }
  };

  useEffect(() => {
    loadReports();
  }, [workspaceId]);

  const handleGenerate = async () => {
    setGenerating(true);
    setError(null);
    setNotice(null);
    try {
      const created = await api.generateReport(workspaceId, {
        report_type: reportType,
        start_date: startDate || undefined,
        end_date: endDate || undefined,
        role: role || 'General Contributor',
      });
      await loadReports(created.id);
      setNotice(`Generated '${created.title}' (${created.job ? `${created.job.progress_pct}%` : 'completed'}).`);
    } catch (err: any) {
      setError(err.message || 'Report generation failed');
    } finally {
      setGenerating(false);
    }
  };

  const handleSave = async () => {
    if (!selected) return;
    setError(null);
    try {
      const upd = await api.updateReport(workspaceId, selected.id, editedMd);
      await loadReports(upd.id);
      setNotice(`Saved v${upd.version}.`);
    } catch (err: any) {
      setError(err.message || 'Failed to save edits');
    }
  };

  const handleRegenerate = async () => {
    if (!selected) return;
    setError(null);
    try {
      const reg = await api.regenerateReport(workspaceId, selected.id);
      await loadReports(reg.id);
      setNotice(`Regenerated fresh v${reg.version} from latest sources.`);
    } catch (err: any) {
      setError(err.message || 'Regeneration failed');
    }
  };

  const handleArchive = async () => {
    if (!selected) return;
    try {
      await api.archiveReport(workspaceId, selected.id);
      setNotice('Report archived (source data preserved).');
      await loadReports();
    } catch (err: any) {
      setError(err.message || 'Archive failed');
    }
  };

  const handleDelete = async () => {
    if (!selected) return;
    try {
      await api.deleteReport(workspaceId, selected.id);
      setNotice('Report deleted. Project sources and evidence were preserved.');
      await loadReports();
    } catch (err: any) {
      setError(err.message || 'Delete failed');
    }
  };

  return (
    <div data-testid="reports-panel" className="space-y-5">
      {/* Generator Bar */}
      <div className="bg-slate-900/80 border border-slate-800 rounded-2xl p-5 space-y-4">
        <div>
          <h2 className="text-base font-bold text-white flex items-center space-x-2">
            <FileText className="w-5 h-5 text-emerald-400" />
            <span>Briefings, Handover Reports &amp; Backend Exports</span>
          </h2>
          <p className="text-xs text-slate-400 mt-0.5">
            Evidence-grounded project reports separating confirmed facts, unresolved work, conflicts, and labeled suggestions. Zero auto-delivery.
          </p>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-5 gap-3 text-xs">
          <select
            value={reportType}
            onChange={(e) => setReportType(e.target.value)}
            aria-label="Report type"
            className="bg-slate-950 border border-slate-700 rounded-lg px-2.5 py-2 text-white md:col-span-2"
          >
            {REPORT_TYPES.map((rt) => (
              <option key={rt.id} value={rt.id}>{rt.label}</option>
            ))}
          </select>
          <input type="date" value={startDate} onChange={(e) => setStartDate(e.target.value)} title="Start date" className="bg-slate-950 border border-slate-700 rounded-lg px-2.5 py-2 text-slate-200" />
          <input type="date" value={endDate} onChange={(e) => setEndDate(e.target.value)} title="End date / cutoff" className="bg-slate-950 border border-slate-700 rounded-lg px-2.5 py-2 text-slate-200" />
          <button
            onClick={handleGenerate}
            disabled={generating}
            className="py-2 px-4 rounded-lg bg-emerald-600 hover:bg-emerald-500 text-white font-semibold disabled:opacity-50"
          >
            {generating ? 'Generating...' : 'Generate Report'}
          </button>
        </div>

        {reportType === 'onboarding_brief' && (
          <input
            value={role}
            onChange={(e) => setRole(e.target.value)}
            placeholder="Target role (e.g. Backend Engineer)"
            className="bg-slate-950 border border-slate-700 rounded-lg px-3 py-1.5 text-xs text-white w-full md:w-72"
          />
        )}
      </div>

      {error && <div className="p-3 rounded-xl bg-red-950/50 border border-red-800 text-xs text-red-200">{error}</div>}
      {notice && <div className="p-3 rounded-xl bg-emerald-950/40 border border-emerald-700/60 text-xs text-emerald-200">{notice}</div>}

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-5">
        {/* Saved Reports List */}
        <div className="bg-slate-900/80 border border-slate-800 rounded-2xl p-4 space-y-2.5 h-fit">
          <div className="text-xs font-bold uppercase tracking-wider text-slate-400">
            Saved Reports ({reports.length})
          </div>
          {reports.length === 0 ? (
            <p className="text-xs text-slate-500">No reports generated yet.</p>
          ) : (
            <div className="space-y-2 max-h-96 overflow-y-auto">
              {reports.map((r) => (
                <button
                  key={r.id}
                  onClick={() => { setSelected(r); setEditedMd(r.edited_markdown); }}
                  className={`w-full text-left p-3 rounded-xl border text-xs transition space-y-1 ${
                    selected?.id === r.id ? 'bg-emerald-950/30 border-emerald-500' : 'bg-slate-950 border-slate-800 hover:border-slate-700'
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-semibold text-white truncate">{r.title}</span>
                    <span className="text-[10px] font-mono text-slate-400">v{r.version}</span>
                  </div>
                  <div className="flex items-center justify-between text-[10px] text-slate-400">
                    <span>{r.report_type}</span>
                    {r.is_stale && <span className="text-amber-300 font-semibold">Stale</span>}
                  </div>
                </button>
              ))}
            </div>
          )}
        </div>

        {/* Report Preview, Editor, Stale Warning & Real Backend Downloads */}
        <div className="lg:col-span-2 bg-slate-900/80 border border-slate-800 rounded-2xl p-5 space-y-4">
          {selected ? (
            <>
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div>
                  <h3 className="text-sm font-bold text-white">{selected.title}</h3>
                  <div className="text-[11px] text-slate-400 mt-0.5">
                    v{selected.version} • Generated {selected.created_at.slice(0, 19)} • Evidence links: {selected.evidence_ids.length}
                  </div>
                </div>
                <div className="flex flex-wrap gap-1.5 text-xs">
                  <button onClick={handleSave} className="px-2.5 py-1 rounded-lg bg-sky-950/70 border border-sky-700/60 text-sky-200 inline-flex items-center space-x-1"><Save className="w-3 h-3" /><span>Save Edit</span></button>
                  <button onClick={handleRegenerate} className="px-2.5 py-1 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-200 inline-flex items-center space-x-1"><RefreshCw className="w-3 h-3" /><span>Regenerate</span></button>
                  <a href={api.getReportExportUrl(workspaceId, selected.id, 'md')} className="px-2.5 py-1 rounded-lg bg-emerald-800/80 hover:bg-emerald-700 text-white inline-flex items-center space-x-1"><Download className="w-3 h-3" /><span>MD</span></a>
                  <a href={api.getReportExportUrl(workspaceId, selected.id, 'pdf')} className="px-2.5 py-1 rounded-lg bg-indigo-800/80 hover:bg-indigo-700 text-white inline-flex items-center space-x-1"><Download className="w-3 h-3" /><span>PDF</span></a>
                  <a href={api.getReportExportUrl(workspaceId, selected.id, 'csv')} className="px-2.5 py-1 rounded-lg bg-teal-800/80 hover:bg-teal-700 text-white inline-flex items-center space-x-1"><FileSpreadsheet className="w-3 h-3" /><span>CSV</span></a>
                  <button onClick={handleArchive} className="px-2.5 py-1 rounded-lg bg-slate-800 hover:bg-slate-700 text-amber-300 inline-flex items-center space-x-1"><Archive className="w-3 h-3" /><span>Archive</span></button>
                  <button onClick={handleDelete} className="px-2.5 py-1 rounded-lg bg-red-950/60 border border-red-800/60 text-red-300 inline-flex items-center space-x-1"><Trash2 className="w-3 h-3" /><span>Delete</span></button>
                </div>
              </div>

              {selected.is_stale && (
                <div className="p-2.5 rounded-xl bg-amber-950/40 border border-amber-700/60 text-xs text-amber-200 flex items-center space-x-2">
                  <AlertTriangle className="w-4 h-4 shrink-0" />
                  <span>{selected.stale_warning}</span>
                </div>
              )}

              <textarea
                rows={12}
                value={editedMd}
                onChange={(e) => setEditedMd(e.target.value)}
                className="w-full bg-slate-950 border border-slate-700 rounded-xl p-3 font-mono text-xs text-slate-200"
              />

              {selected.citations.length > 0 && (
                <div className="space-y-1.5 pt-2 border-t border-slate-800">
                  <div className="text-[11px] font-semibold uppercase text-slate-400">
                    Traceable Source References ({selected.citations.length})
                  </div>
                  <div className="flex flex-wrap gap-2">
                    {selected.citations.slice(0, 8).map((c) => (
                      <button
                        key={c.evidence_id}
                        onClick={() => setActiveCitation(c)}
                        className="inline-flex items-center space-x-1 px-2 py-1 rounded-lg bg-slate-950 border border-slate-800 hover:border-emerald-500 text-[11px] text-emerald-300"
                      >
                        <Eye className="w-3 h-3" />
                        <span>{c.sender || c.source_filename}</span>
                      </button>
                    ))}
                  </div>
                </div>
              )}
            </>
          ) : (
            <div className="p-10 text-center text-xs text-slate-400">
              Select a report type above and click <strong>Generate Report</strong> to preview, edit, or export Markdown / PDF / CSV.
            </div>
          )}
        </div>
      </div>

      {activeCitation && <EvidenceModal workspaceId={workspaceId} citation={activeCitation} onClose={() => setActiveCitation(null)} />}
    </div>
  );
};

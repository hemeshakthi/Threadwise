import React from 'react';
import { IngestionReport } from '../types';
import { CheckCircle2, AlertTriangle, Users, Calendar, FileText, X } from 'lucide-react';

interface Props {
  report: IngestionReport;
  onClose: () => void;
}

export const ImportReportModal: React.FC<Props> = ({ report, onClose }) => {
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 backdrop-blur-sm p-4">
      <div className="bg-slate-900 border border-slate-700 rounded-2xl w-full max-w-lg shadow-2xl p-6">
        <div className="flex items-start justify-between mb-4">
          <div className="flex items-center space-x-2.5">
            {report.status === 'completed' ? (
              <div className="w-10 h-10 rounded-full bg-emerald-950/80 border border-emerald-500/40 flex items-center justify-center text-emerald-400">
                <CheckCircle2 className="w-5 h-5" />
              </div>
            ) : (
              <div className="w-10 h-10 rounded-full bg-amber-950/80 border border-amber-500/40 flex items-center justify-center text-amber-400">
                <AlertTriangle className="w-5 h-5" />
              </div>
            )}
            <div>
              <h3 className="font-bold text-slate-100 text-base">
                {report.is_duplicate ? 'Duplicate Source Detected' : 'Source Ingested Successfully'}
              </h3>
              <p className="text-xs text-slate-400 truncate max-w-xs">{report.filename}</p>
            </div>
          </div>
          <button
            onClick={onClose}
            className="text-slate-400 hover:text-slate-200 p-1 rounded-lg"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        <div className="grid grid-cols-2 gap-3 mb-4">
          <div className="bg-slate-800/80 border border-slate-700/60 p-3 rounded-xl">
            <span className="text-[10px] uppercase font-semibold text-slate-400 flex items-center space-x-1">
              <FileText className="w-3 h-3 text-emerald-400" />
              <span>Parsed Records</span>
            </span>
            <div className="text-xl font-bold text-slate-100 mt-1">
              {report.file_type === 'whatsapp' ? report.total_messages : report.total_blocks}
              <span className="text-xs font-normal text-slate-400 ml-1">
                {report.file_type === 'whatsapp' ? 'messages' : 'blocks'}
              </span>
            </div>
          </div>

          <div className="bg-slate-800/80 border border-slate-700/60 p-3 rounded-xl">
            <span className="text-[10px] uppercase font-semibold text-slate-400 flex items-center space-x-1">
              <Users className="w-3 h-3 text-emerald-400" />
              <span>Participants</span>
            </span>
            <div className="text-xl font-bold text-slate-100 mt-1">
              {report.participants.length}
              <span className="text-xs font-normal text-slate-400 ml-1">detected</span>
            </div>
          </div>
        </div>

        {report.participants.length > 0 && (
          <div className="mb-4">
            <span className="text-[11px] font-medium text-slate-400 block mb-1.5">
              Identified Team Members:
            </span>
            <div className="flex flex-wrap gap-1.5">
              {report.participants.map((p) => (
                <span
                  key={p}
                  className="bg-emerald-950/60 border border-emerald-800/60 text-emerald-300 text-xs px-2.5 py-0.5 rounded-full font-medium"
                >
                  {p}
                </span>
              ))}
            </div>
          </div>
        )}

        {report.date_range_start && report.date_range_end && (
          <div className="mb-4 bg-slate-800/50 border border-slate-700/60 p-2.5 rounded-lg flex items-center space-x-2 text-xs text-slate-300">
            <Calendar className="w-4 h-4 text-emerald-400 flex-shrink-0" />
            <span>
              Timeline: {report.date_range_start.split('T')[0]} to {report.date_range_end.split('T')[0]}
            </span>
          </div>
        )}

        {report.warnings.length > 0 && (
          <div className="mb-4 bg-amber-950/30 border border-amber-800/50 p-3 rounded-xl text-xs text-amber-300 space-y-1">
            <span className="font-semibold block text-[11px] uppercase tracking-wide">
              Parser Warnings ({report.warnings.length}):
            </span>
            {report.warnings.slice(0, 3).map((w, i) => (
              <p key={i} className="text-[11px] text-amber-400/90">• {w}</p>
            ))}
          </div>
        )}

        <div className="flex justify-end pt-2">
          <button
            onClick={onClose}
            className="bg-emerald-600 hover:bg-emerald-500 text-white font-semibold text-xs px-4 py-2 rounded-lg shadow-sm transition"
          >
            Continue to Workspace
          </button>
        </div>
      </div>
    </div>
  );
};

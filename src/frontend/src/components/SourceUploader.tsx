import React, { useState, useRef } from 'react';
import { UploadCloud, FileText, AlertCircle, Loader2 } from 'lucide-react';
import { api } from '../api/client';
import { IngestionReport } from '../types';

interface Props {
  workspaceId: string;
  onUploaded: (report: IngestionReport) => void;
}

export const SourceUploader: React.FC<Props> = ({ workspaceId, onUploaded }) => {
  const [isDragging, setIsDragging] = useState(false);
  const [isUploading, setIsUploading] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);

  const supportedExtensions = [
    '.txt', '.zip', '.pdf', '.docx', '.pptx', '.xlsx', '.csv', '.md', '.markdown',
    '.json', '.png', '.jpg', '.jpeg', '.webp',
    '.mp3', '.wav', '.m4a', '.ogg', '.mp4', '.webm',
  ];

  const handleFile = async (file: File) => {
    setErrorMessage(null);

    if (file.size === 0) {
      setErrorMessage('File is empty (0 bytes) and cannot be indexed.');
      return;
    }

    // Validate size (50MB)
    if (file.size > 50 * 1024 * 1024) {
      setErrorMessage(`File exceeds 50MB limit (${(file.size / (1024 * 1024)).toFixed(1)}MB).`);
      return;
    }

    const ext = '.' + file.name.split('.').pop()?.toLowerCase();
    if (!supportedExtensions.includes(ext)) {
      setErrorMessage(`Unsupported format "${ext}". Supported: ${supportedExtensions.join(', ')}`);
      return;
    }

    setIsUploading(true);
    try {
      const report = await api.uploadSource(workspaceId, file);
      onUploaded(report);
    } catch (err: any) {
      setErrorMessage(err.message || 'Upload failed');
    } finally {
      setIsUploading(false);
    }
  };

  const onDrop = (e: React.DragEvent) => {
    e.preventDefault();
    setIsDragging(false);
    if (e.dataTransfer.files && e.dataTransfer.files.length > 0) {
      handleFile(e.dataTransfer.files[0]);
    }
  };

  return (
    <div className="bg-slate-800/80 backdrop-blur border border-slate-700/60 rounded-xl p-5 shadow-lg">
      <div className="flex items-center space-x-2 text-emerald-400 font-semibold text-sm mb-3">
        <UploadCloud className="w-4 h-4" />
        <span>UNIVERSAL SOURCE INGESTION</span>
      </div>

      <div
        onDragOver={(e) => { e.preventDefault(); setIsDragging(true); }}
        onDragLeave={() => setIsDragging(false)}
        onDrop={onDrop}
        onClick={() => fileInputRef.current?.click()}
        className={`border-2 border-dashed rounded-xl p-6 text-center cursor-pointer transition ${
          isDragging
            ? 'border-emerald-500 bg-emerald-950/20'
            : 'border-slate-700 hover:border-slate-500 bg-slate-900/40 hover:bg-slate-900/70'
        }`}
      >
        <input
          type="file"
          ref={fileInputRef}
          onChange={(e) => {
            if (e.target.files && e.target.files.length > 0) {
              const f = e.target.files[0];
              e.target.value = '';
              handleFile(f);
            }
          }}
          className="hidden"
          accept={supportedExtensions.join(',')}
        />

        <div className="flex flex-col items-center justify-center space-y-2">
          {isUploading ? (
            <>
              <Loader2 className="w-8 h-8 text-emerald-400 animate-spin" />
              <p className="text-sm font-medium text-slate-200">
                Parsing and indexing source...
              </p>
              <p className="text-xs text-slate-400">
                Extracting messages, line references, and timestamps
              </p>
            </>
          ) : (
            <>
              <div className="w-12 h-12 rounded-full bg-emerald-950/60 border border-emerald-500/30 flex items-center justify-center text-emerald-400 mb-1">
                <FileText className="w-6 h-6" />
              </div>
              <p className="text-sm font-semibold text-slate-200">
                Click to upload or drag & drop project files
              </p>
              <p className="text-xs text-slate-400 max-w-md">
                WhatsApp exports (.txt/.zip), PDF, DOCX, PPTX, XLSX, CSV, Markdown, JSON, Images (PNG/JPG/WebP), Audio/Video
              </p>
              <div className="flex flex-wrap justify-center gap-1.5 mt-2">
                <span className="text-[10px] bg-slate-800 border border-slate-700 px-2 py-0.5 rounded text-emerald-400 font-mono">
                  WhatsApp TXT/ZIP
                </span>
                <span className="text-[10px] bg-slate-800 border border-slate-700 px-2 py-0.5 rounded text-slate-300 font-mono">
                  PDF / DOCX / PPTX
                </span>
                <span className="text-[10px] bg-slate-800 border border-slate-700 px-2 py-0.5 rounded text-slate-300 font-mono">
                  XLSX / CSV / JSON
                </span>
                <span className="text-[10px] bg-slate-800 border border-slate-700 px-2 py-0.5 rounded text-slate-300 font-mono">
                  MD / Images / Media
                </span>
              </div>
            </>
          )}
        </div>
      </div>

      {errorMessage && (
        <div className="mt-3 p-3 bg-red-950/40 border border-red-800/60 rounded-lg flex items-center space-x-2 text-xs text-red-300">
          <AlertCircle className="w-4 h-4 text-red-400 flex-shrink-0" />
          <span>{errorMessage}</span>
        </div>
      )}
    </div>
  );
};

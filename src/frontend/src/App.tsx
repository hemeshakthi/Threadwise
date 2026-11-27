import React, { useState, useEffect } from 'react';
import { Workspace, Source, IngestionReport } from './types';
import { api } from './api/client';
import { WorkspaceSelector } from './components/WorkspaceSelector';
import { SourceUploader } from './components/SourceUploader';
import { SourceList } from './components/SourceList';
import { ImportReportModal } from './components/ImportReportModal';
import {
  Brain,
  FolderKanban,
  Activity,
  Layers,
} from 'lucide-react';

export const App: React.FC = () => {
  const [workspaces, setWorkspaces] = useState<Workspace[]>([]);
  const [activeWorkspace, setActiveWorkspace] = useState<Workspace | null>(null);
  const [sources, setSources] = useState<Source[]>([]);
  const [activeTab, setActiveTab] = useState<'ingestion' | 'overview'>('ingestion');
  const [latestReport, setLatestReport] = useState<IngestionReport | null>(null);

  // Load workspaces on mount
  useEffect(() => {
    loadWorkspaces();
  }, []);

  // Load sources when active workspace changes
  useEffect(() => {
    if (activeWorkspace) {
      loadSources(activeWorkspace.id);
    } else {
      setSources([]);
    }
  }, [activeWorkspace]);

  const loadWorkspaces = async () => {
    try {
      const list = await api.listWorkspaces();
      setWorkspaces(list);
      if (list.length > 0 && !activeWorkspace) {
        setActiveWorkspace(list[0]);
      }
    } catch (err) {
      console.error(err);
    }
  };

  const loadSources = async (wsId: string) => {
    try {
      const srcList = await api.listSources(wsId);
      setSources(srcList);
    } catch (err) {
      console.error(err);
    }
  };

  const handleCreateWorkspace = async (name: string, description: string) => {
    const created = await api.createWorkspace(name, description);
    setWorkspaces((prev) => [created, ...prev]);
    setActiveWorkspace(created);
  };

  const handleDeleteWorkspace = async (id: string) => {
    await api.deleteWorkspace(id);
    const updated = workspaces.filter((w) => w.id !== id);
    setWorkspaces(updated);
    setActiveWorkspace(updated.length > 0 ? updated[0] : null);
  };

  const handleUploaded = async (report: IngestionReport) => {
    setLatestReport(report);
    if (activeWorkspace) {
      await loadSources(activeWorkspace.id);
      await loadWorkspaces();
    }
  };

  const handleDeleteSource = async (sourceId: string) => {
    if (!activeWorkspace) return;
    await api.deleteSource(activeWorkspace.id, sourceId);
    await loadSources(activeWorkspace.id);
    await loadWorkspaces();
  };

  return (
    <div className="min-h-screen bg-slate-950 text-slate-100 flex flex-col font-sans">
      {/* Header */}
      <header className="bg-slate-900/90 border-b border-slate-800/80 sticky top-0 z-40 backdrop-blur">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 h-16 flex items-center justify-between">
          <div className="flex items-center space-x-3">
            <div className="w-10 h-10 rounded-xl bg-gradient-to-tr from-emerald-600 to-teal-500 flex items-center justify-center text-white shadow-lg shadow-emerald-500/20">
              <Brain className="w-6 h-6" />
            </div>
            <div>
              <h1 className="font-bold text-base tracking-tight text-white flex items-center space-x-2">
                <span>Project Memory</span>
                <span className="text-[10px] bg-emerald-950/80 border border-emerald-500/40 text-emerald-400 font-mono px-1.5 py-0.5 rounded">
                  v1.0
                </span>
              </h1>
              <p className="text-[11px] text-slate-400">Team Project Intelligence & Evidence Platform</p>
            </div>
          </div>

          <div className="flex items-center space-x-3">
            <div className="hidden sm:flex items-center space-x-2 bg-slate-800/70 border border-slate-700/60 px-3 py-1.5 rounded-lg text-xs text-slate-300">
              <span className="w-2 h-2 rounded-full bg-emerald-400 animate-pulse"></span>
              <span>FastAPI & SQLite Engine: <strong>Online</strong></span>
            </div>
          </div>
        </div>
      </header>

      {/* Main Container */}
      <main className="flex-1 max-w-7xl w-full mx-auto px-4 sm:px-6 lg:px-8 py-6 space-y-6">
        {/* Workspace Manager */}
        <WorkspaceSelector
          workspaces={workspaces}
          activeWorkspace={activeWorkspace}
          onSelect={(ws) => setActiveWorkspace(ws)}
          onCreate={handleCreateWorkspace}
          onDelete={handleDeleteWorkspace}
        />

        {activeWorkspace ? (
          <>
            {/* Workspace Navigation Bar */}
            <div className="flex border-b border-slate-800 space-x-2">
              <button
                onClick={() => setActiveTab('ingestion')}
                className={`flex items-center space-x-2 px-4 py-2.5 text-xs font-semibold border-b-2 transition ${
                  activeTab === 'ingestion'
                    ? 'border-emerald-500 text-emerald-400 bg-emerald-950/20'
                    : 'border-transparent text-slate-400 hover:text-slate-200'
                }`}
              >
                <Layers className="w-4 h-4" />
                <span>Source Ingestion & Messages</span>
              </button>

              <button
                onClick={() => setActiveTab('overview')}
                className={`flex items-center space-x-2 px-4 py-2.5 text-xs font-semibold border-b-2 transition ${
                  activeTab === 'overview'
                    ? 'border-emerald-500 text-emerald-400 bg-emerald-950/20'
                    : 'border-transparent text-slate-400 hover:text-slate-200'
                }`}
              >
                <Activity className="w-4 h-4" />
                <span>Workspace Summary</span>
              </button>
            </div>

            {/* Ingestion Tab */}
            {activeTab === 'ingestion' && (
              <div className="space-y-6">
                <SourceUploader
                  workspaceId={activeWorkspace.id}
                  onUploaded={handleUploaded}
                />

                <SourceList
                  workspaceId={activeWorkspace.id}
                  sources={sources}
                  onDeleteSource={handleDeleteSource}
                />
              </div>
            )}

            {/* Overview Tab */}
            {activeTab === 'overview' && (
              <div className="bg-slate-800/80 border border-slate-700/60 rounded-xl p-6 shadow-lg space-y-4">
                <h3 className="font-bold text-base text-slate-100 flex items-center space-x-2">
                  <Activity className="w-4 h-4 text-emerald-400" />
                  <span>Workspace Overview: {activeWorkspace.name}</span>
                </h3>
                <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
                  <div className="bg-slate-900/60 border border-slate-700/60 p-4 rounded-xl">
                    <span className="text-xs text-slate-400 uppercase font-semibold">Total Sources</span>
                    <div className="text-2xl font-bold text-slate-100 mt-1">{sources.length}</div>
                  </div>
                  <div className="bg-slate-900/60 border border-slate-700/60 p-4 rounded-xl">
                    <span className="text-xs text-slate-400 uppercase font-semibold">Indexed Messages</span>
                    <div className="text-2xl font-bold text-emerald-400 mt-1">
                      {sources
                        .filter((s) => s.file_type === 'whatsapp')
                        .reduce((acc, curr) => acc + curr.record_count, 0)}
                    </div>
                  </div>
                  <div className="bg-slate-900/60 border border-slate-700/60 p-4 rounded-xl">
                    <span className="text-xs text-slate-400 uppercase font-semibold">Document Blocks</span>
                    <div className="text-2xl font-bold text-teal-400 mt-1">
                      {sources
                        .filter((s) => s.file_type !== 'whatsapp')
                        .reduce((acc, curr) => acc + curr.record_count, 0)}
                    </div>
                  </div>
                </div>
              </div>
            )}
          </>
        ) : (
          <div className="bg-slate-900/80 border border-slate-800 rounded-2xl p-12 text-center space-y-3">
            <FolderKanban className="w-12 h-12 text-slate-600 mx-auto" />
            <h3 className="text-base font-semibold text-slate-300">No Active Workspace</h3>
            <p className="text-xs text-slate-500 max-w-sm mx-auto">
              Create a new workspace above to begin ingesting team chats and project files.
            </p>
          </div>
        )}
      </main>

      {/* Completion Report Modal */}
      {latestReport && (
        <ImportReportModal
          report={latestReport}
          onClose={() => setLatestReport(null)}
        />
      )}
    </div>
  );
};

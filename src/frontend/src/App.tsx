import React, { useState, useEffect } from 'react';
import { Workspace, Source, IngestionReport } from './types';
import { api } from './api/client';
import { WorkspaceSelector } from './components/WorkspaceSelector';
import { SourceUploader } from './components/SourceUploader';
import { SourceList } from './components/SourceList';
import { ImportReportModal } from './components/ImportReportModal';
import { AssistantPanel } from './components/AssistantPanel';
import { OverviewPanel } from './components/OverviewPanel';
import { TasksPanel } from './components/TasksPanel';
import { DecisionsPanel } from './components/DecisionsPanel';
import { TimelinePanel } from './components/TimelinePanel';
import { DocumentsPanel } from './components/DocumentsPanel';
import { ArchitecturePanel } from './components/ArchitecturePanel';
import { DependenciesPanel } from './components/DependenciesPanel';
import { MilestonesPanel } from './components/MilestonesPanel';
import { WorkloadPanel } from './components/WorkloadPanel';
import { WorkflowsPanel } from './components/WorkflowsPanel';
import { ReportsPanel } from './components/ReportsPanel';
import { FeatureStatusPanel } from './components/FeatureStatusPanel';
import {
  Brain,
  FolderKanban,
  Activity,
  Layers,
  AlertCircle,
  Sparkles,
  CheckSquare,
  GitBranch,
  Clock,
  FileText,
  Network,
  GitFork,
  Flag,
  Users,
  Wand2,
  BookOpen,
  Server,
} from 'lucide-react';

type AppTab = 'assistant' | 'overview' | 'tasks' | 'decisions' | 'dependencies' | 'milestones' | 'workload' | 'workflows' | 'reports' | 'timeline' | 'documents' | 'architecture' | 'ingestion' | 'diagnostics';

export const App: React.FC = () => {
  const [workspaces, setWorkspaces] = useState<Workspace[]>([]);
  const [activeWorkspace, setActiveWorkspace] = useState<Workspace | null>(null);
  const [sources, setSources] = useState<Source[]>([]);
  const [activeTab, setActiveTab] = useState<AppTab>('assistant');
  const [replyPrefill, setReplyPrefill] = useState<{ targetType: 'message' | 'thread' | 'answer' | 'custom'; targetId?: string; targetText?: string } | null>(null);
  const [latestReport, setLatestReport] = useState<IngestionReport | null>(null);
  const [appError, setAppError] = useState<string | null>(null);
  const [backendStatus, setBackendStatus] = useState<'checking' | 'online' | 'offline'>('checking');

  // Check health and load workspaces on mount
  useEffect(() => {
    api.getHealth()
      .then((h) => setBackendStatus(h.status === 'ok' ? 'online' : 'offline'))
      .catch(() => setBackendStatus('offline'));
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
    } catch (err: any) {
      setAppError(err.message || 'Failed to load workspaces');
    }
  };

  const loadSources = async (wsId: string) => {
    try {
      const srcList = await api.listSources(wsId);
      setSources(srcList);
    } catch (err: any) {
      setAppError(err.message || 'Failed to load workspace sources');
    }
  };

  const handleCreateWorkspace = async (name: string, description: string) => {
    setAppError(null);
    try {
      const created = await api.createWorkspace(name, description);
      setWorkspaces((prev) => [created, ...prev]);
      setActiveWorkspace(created);
    } catch (err: any) {
      setAppError(err.message || 'Failed to create workspace');
      throw err;
    }
  };

  const handleDeleteWorkspace = async (id: string) => {
    setAppError(null);
    try {
      await api.deleteWorkspace(id);
      const updated = workspaces.filter((w) => w.id !== id);
      setWorkspaces(updated);
      setActiveWorkspace(updated.length > 0 ? updated[0] : null);
    } catch (err: any) {
      setAppError(err.message || 'Failed to delete workspace');
    }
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
    setAppError(null);
    try {
      await api.deleteSource(activeWorkspace.id, sourceId);
      await loadSources(activeWorkspace.id);
      await loadWorkspaces();
    } catch (err: any) {
      setAppError(err.message || 'Failed to delete source');
    }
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
            <button
              onClick={() => setActiveTab('diagnostics')}
              className={`flex items-center space-x-1.5 px-3 py-1.5 rounded-lg text-xs border transition focus-visible:ring-2 focus-visible:ring-emerald-400 ${
                activeTab === 'diagnostics'
                  ? 'bg-emerald-950/60 border-emerald-500 text-emerald-300'
                  : 'bg-slate-800/70 border-slate-700/60 text-slate-300 hover:text-white'
              }`}
            >
              <Server className="w-3.5 h-3.5" />
              <span>Diagnostics</span>
            </button>
            <div className="hidden sm:flex items-center space-x-2 bg-slate-800/70 border border-slate-700/60 px-3 py-1.5 rounded-lg text-xs text-slate-300">
              <span
                className={`w-2 h-2 rounded-full ${
                  backendStatus === 'online'
                    ? 'bg-emerald-400 animate-pulse'
                    : backendStatus === 'offline'
                    ? 'bg-red-500'
                    : 'bg-amber-400'
                }`}
              ></span>
              <span>
                Engine:{' '}
                <strong>
                  {backendStatus === 'online'
                    ? 'Online'
                    : backendStatus === 'offline'
                    ? 'Offline'
                    : 'Checking...'}
                </strong>
              </span>
            </div>
          </div>
        </div>
      </header>

      {/* Main Container */}
      <main className="flex-1 max-w-7xl w-full mx-auto px-4 sm:px-6 lg:px-8 py-6 space-y-6">
        {appError && (
          <div className="p-3 bg-red-950/50 border border-red-800/70 rounded-xl flex items-center justify-between text-xs text-red-200">
            <div className="flex items-center space-x-2">
              <AlertCircle className="w-4 h-4 text-red-400 flex-shrink-0" />
              <span>{appError}</span>
            </div>
            <button onClick={() => setAppError(null)} className="text-red-400 hover:text-red-200 font-semibold px-2">
              Dismiss
            </button>
          </div>
        )}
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
            <nav role="tablist" aria-label="Workspace sections" className="flex flex-wrap border-b border-slate-800 gap-1">
              <button
                onClick={() => setActiveTab('assistant')}
                className={`flex items-center space-x-2 px-4 py-2.5 text-xs font-semibold border-b-2 transition ${
                  activeTab === 'assistant'
                    ? 'border-emerald-500 text-emerald-400 bg-emerald-950/20'
                    : 'border-transparent text-slate-400 hover:text-slate-200'
                }`}
              >
                <Sparkles className="w-4 h-4" />
                <span>AI Assistant</span>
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
                <span>Project Overview</span>
              </button>

              <button
                onClick={() => setActiveTab('tasks')}
                className={`flex items-center space-x-2 px-4 py-2.5 text-xs font-semibold border-b-2 transition ${
                  activeTab === 'tasks'
                    ? 'border-emerald-500 text-emerald-400 bg-emerald-950/20'
                    : 'border-transparent text-slate-400 hover:text-slate-200'
                }`}
              >
                <CheckSquare className="w-4 h-4" />
                <span>Tasks</span>
              </button>

              <button
                onClick={() => setActiveTab('decisions')}
                className={`flex items-center space-x-2 px-4 py-2.5 text-xs font-semibold border-b-2 transition ${
                  activeTab === 'decisions'
                    ? 'border-emerald-500 text-emerald-400 bg-emerald-950/20'
                    : 'border-transparent text-slate-400 hover:text-slate-200'
                }`}
              >
                <GitBranch className="w-4 h-4" />
                <span>Decisions</span>
              </button>

              <button
                onClick={() => setActiveTab('timeline')}
                className={`flex items-center space-x-2 px-4 py-2.5 text-xs font-semibold border-b-2 transition ${
                  activeTab === 'timeline'
                    ? 'border-emerald-500 text-emerald-400 bg-emerald-950/20'
                    : 'border-transparent text-slate-400 hover:text-slate-200'
                }`}
              >
                <Clock className="w-4 h-4" />
                <span>Timeline</span>
              </button>

              <button
                onClick={() => setActiveTab('documents')}
                className={`flex items-center space-x-2 px-4 py-2.5 text-xs font-semibold border-b-2 transition ${
                  activeTab === 'documents'
                    ? 'border-emerald-500 text-emerald-400 bg-emerald-950/20'
                    : 'border-transparent text-slate-400 hover:text-slate-200'
                }`}
              >
                <FileText className="w-4 h-4" />
                <span>Documents & Versions</span>
              </button>

              <button
                onClick={() => setActiveTab('architecture')}
                className={`flex items-center space-x-2 px-4 py-2.5 text-xs font-semibold border-b-2 transition ${
                  activeTab === 'architecture'
                    ? 'border-emerald-500 text-emerald-400 bg-emerald-950/20'
                    : 'border-transparent text-slate-400 hover:text-slate-200'
                }`}
              >
                <Network className="w-4 h-4" />
                <span>Architecture & Graph</span>
              </button>

              <button
                onClick={() => setActiveTab('dependencies')}
                className={`flex items-center space-x-2 px-4 py-2.5 text-xs font-semibold border-b-2 transition ${
                  activeTab === 'dependencies'
                    ? 'border-emerald-500 text-emerald-400 bg-emerald-950/20'
                    : 'border-transparent text-slate-400 hover:text-slate-200'
                }`}
              >
                <GitFork className="w-4 h-4" />
                <span>Dependencies</span>
              </button>

              <button
                onClick={() => setActiveTab('milestones')}
                className={`flex items-center space-x-2 px-4 py-2.5 text-xs font-semibold border-b-2 transition ${
                  activeTab === 'milestones'
                    ? 'border-emerald-500 text-emerald-400 bg-emerald-950/20'
                    : 'border-transparent text-slate-400 hover:text-slate-200'
                }`}
              >
                <Flag className="w-4 h-4" />
                <span>Milestones</span>
              </button>

              <button
                onClick={() => setActiveTab('workload')}
                className={`flex items-center space-x-2 px-4 py-2.5 text-xs font-semibold border-b-2 transition ${
                  activeTab === 'workload'
                    ? 'border-emerald-500 text-emerald-400 bg-emerald-950/20'
                    : 'border-transparent text-slate-400 hover:text-slate-200'
                }`}
              >
                <Users className="w-4 h-4" />
                <span>Team Workload</span>
              </button>

              <button
                onClick={() => setActiveTab('workflows')}
                className={`flex items-center space-x-2 px-4 py-2.5 text-xs font-semibold border-b-2 transition ${
                  activeTab === 'workflows'
                    ? 'border-emerald-500 text-emerald-400 bg-emerald-950/20'
                    : 'border-transparent text-slate-400 hover:text-slate-200'
                }`}
              >
                <Wand2 className="w-4 h-4" />
                <span>Workflows &amp; Drafts</span>
              </button>

              <button
                onClick={() => setActiveTab('reports')}
                className={`flex items-center space-x-2 px-4 py-2.5 text-xs font-semibold border-b-2 transition ${
                  activeTab === 'reports'
                    ? 'border-emerald-500 text-emerald-400 bg-emerald-950/20'
                    : 'border-transparent text-slate-400 hover:text-slate-200'
                }`}
              >
                <BookOpen className="w-4 h-4" />
                <span>Briefings &amp; Reports</span>
              </button>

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
            </nav>

            {/* AI Assistant Tab */}
            {activeTab === 'assistant' && (
              <AssistantPanel
                workspaceId={activeWorkspace.id}
                sources={sources}
                onDraftReply={(target) => {
                  setReplyPrefill(target);
                  setActiveTab('workflows');
                }}
                onNavigateTab={(tab) => setActiveTab(tab as AppTab)}
              />
            )}

            {/* Overview Tab */}
            {activeTab === 'overview' && (
              <OverviewPanel
                workspaceId={activeWorkspace.id}
                workspaceName={activeWorkspace.name}
                sources={sources}
                onNavigateTab={(tab) => setActiveTab(tab)}
              />
            )}

            {/* Tasks Tab */}
            {activeTab === 'tasks' && <TasksPanel workspaceId={activeWorkspace.id} />}

            {/* Decisions Tab */}
            {activeTab === 'decisions' && <DecisionsPanel workspaceId={activeWorkspace.id} />}

            {/* Timeline Tab */}
            {activeTab === 'timeline' && (
              <TimelinePanel workspaceId={activeWorkspace.id} sources={sources} />
            )}

            {/* Documents & Versions Tab */}
            {activeTab === 'documents' && (
              <DocumentsPanel
                workspaceId={activeWorkspace.id}
                sources={sources}
                onSourcesChanged={() => loadSources(activeWorkspace.id)}
                onUploaded={handleUploaded}
              />
            )}

            {/* Architecture & Graph Tab */}
            {activeTab === 'architecture' && (
              <ArchitecturePanel workspaceId={activeWorkspace.id} />
            )}

            {/* Dependencies Tab */}
            {activeTab === 'dependencies' && (
              <DependenciesPanel workspaceId={activeWorkspace.id} />
            )}

            {/* Milestones Tab */}
            {activeTab === 'milestones' && (
              <MilestonesPanel workspaceId={activeWorkspace.id} />
            )}

            {/* Team Workload Tab */}
            {activeTab === 'workload' && (
              <WorkloadPanel workspaceId={activeWorkspace.id} />
            )}

            {/* Workflows & Drafts Tab */}
            {activeTab === 'workflows' && (
              <WorkflowsPanel workspaceId={activeWorkspace.id} initialReplyTarget={replyPrefill} />
            )}

            {/* Briefings & Reports Tab */}
            {activeTab === 'reports' && (
              <ReportsPanel workspaceId={activeWorkspace.id} />
            )}

            {/* Admin / Developer Feature Diagnostics Tab */}
            {activeTab === 'diagnostics' && <FeatureStatusPanel />}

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

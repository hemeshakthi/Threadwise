import React, { useEffect, useMemo, useState } from 'react';
import { api } from '../api/client';
import { DependenciesOverviewResponse, DependencyEdgeItem, ResolvedCitation } from '../types';
import { EvidenceModal } from './EvidenceModal';
import {
  AlertTriangle,
  ArrowLeftRight,
  ArrowRight,
  CheckCircle2,
  Eye,
  GitFork,
  List,
  RefreshCw,
  Trash2,
} from 'lucide-react';

interface DependenciesPanelProps {
  workspaceId: string;
}

export const DependenciesPanel: React.FC<DependenciesPanelProps> = ({ workspaceId }) => {
  const [data, setData] = useState<DependenciesOverviewResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [extracting, setExtracting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [viewMode, setViewMode] = useState<'list' | 'graph'>('list');
  const [includeInferred, setIncludeInferred] = useState(true);
  const [includeRemoved, setIncludeRemoved] = useState(false);
  const [depTypeFilter, setDepTypeFilter] = useState('');
  const [selectedTaskId, setSelectedTaskId] = useState<string | null>(null);
  const [activeCitation, setActiveCitation] = useState<ResolvedCitation | null>(null);

  const loadDeps = async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await api.getDependencies(workspaceId, {
        dependency_type: depTypeFilter || undefined,
        include_inferred: includeInferred,
        include_removed: includeRemoved,
      });
      setData(res);
      if (!selectedTaskId && res.chains) {
        const firstKey = Object.keys(res.chains)[0];
        if (firstKey) setSelectedTaskId(firstKey);
      }
    } catch (err: any) {
      setError(err.message || 'Failed to load dependency graph');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadDeps();
  }, [workspaceId, includeInferred, includeRemoved, depTypeFilter]);

  const handleExtract = async () => {
    setExtracting(true);
    setError(null);
    try {
      const res = await api.extractDependencies(workspaceId);
      setData(res);
    } catch (err: any) {
      setError(err.message || 'Failed to extract dependencies');
    } finally {
      setExtracting(false);
    }
  };

  const handleReview = async (
    edge: DependencyEdgeItem,
    action: 'confirm' | 'correct' | 'remove' | 'restore',
    swapDirection: boolean = false
  ) => {
    setError(null);
    try {
      await api.reviewDependency(workspaceId, edge.id, {
        action,
        swap_direction: swapDirection,
        reason: `User ${action}${swapDirection ? ' (reversed direction)' : ''} from Dependencies Explorer`,
      });
      await loadDeps();
    } catch (err: any) {
      setError(err.message || 'Failed to update dependency');
    }
  };

  // Compute deterministic SVG DAG node positions when viewMode === 'graph'
  const graphLayout = useMemo(() => {
    if (!data || data.edges.length === 0) return { nodes: [], edges: [] };
    const involvedIds = Array.from(
      new Set(data.edges.flatMap((e) => [e.from_task_id, e.to_task_id]))
    );
    const taskMap = new Map(data.tasks.map((t) => [t.id, t]));
    const inDegree = new Map<string, number>(involvedIds.map((id) => [id, 0]));
    data.edges.forEach((e) => {
      if (!e.is_removed) inDegree.set(e.to_task_id, (inDegree.get(e.to_task_id) || 0) + 1);
    });

    // Assign layers cleanly by topological depth (cycle-safe fallback)
    const layer = new Map<string, number>();
    involvedIds.forEach((id) => layer.set(id, (inDegree.get(id) || 0) === 0 ? 0 : 1));
    for (let pass = 0; pass < 4; pass++) {
      data.edges.forEach((e) => {
        if (e.is_removed) return;
        const lf = layer.get(e.from_task_id) || 0;
        const lt = layer.get(e.to_task_id) || 0;
        if (lt <= lf && lt < 3) layer.set(e.to_task_id, lf + 1);
      });
    }

    const byLayer = new Map<number, string[]>();
    involvedIds.forEach((id) => {
      const l = layer.get(id) || 0;
      const arr = byLayer.get(l) || [];
      arr.push(id);
      byLayer.set(l, arr);
    });

    const nodes = Array.from(byLayer.entries()).flatMap(([l, ids]) =>
      ids.map((id, idx) => ({
        id,
        title: taskMap.get(id)?.title || id,
        status: taskMap.get(id)?.current_status || 'unknown',
        x: 60 + l * 250,
        y: 50 + idx * 95,
      }))
    );
    const posMap = new Map(nodes.map((n) => [n.id, n]));
    return {
      nodes,
      edges: data.edges
        .filter((e) => !e.is_removed && posMap.has(e.from_task_id) && posMap.has(e.to_task_id))
        .map((e) => ({ edge: e, from: posMap.get(e.from_task_id)!, to: posMap.get(e.to_task_id)! })),
      height: Math.max(240, ...nodes.map((n) => n.y + 80)),
      width: Math.max(680, ...nodes.map((n) => n.x + 210)),
    };
  }, [data]);

  const selectedChain = selectedTaskId && data?.chains ? data.chains[selectedTaskId] : null;

  return (
    <div data-testid="dependencies-panel" className="space-y-5">
      {/* Header & Controls */}
      <div className="bg-slate-900/80 border border-slate-800 rounded-2xl p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-base font-bold text-white flex items-center space-x-2">
              <GitFork className="w-5 h-5 text-emerald-400" />
              <span>Task Dependency Mapping</span>
            </h2>
            <p className="text-xs text-slate-400 mt-0.5">
              Directed task blockers and prerequisites with explicit vs inferred provenance, cycle review, and chains.
            </p>
          </div>
          <div className="flex items-center space-x-2">
            <div className="inline-flex rounded-xl border border-slate-700 bg-slate-950 p-0.5 text-xs">
              <button
                onClick={() => setViewMode('list')}
                className={`flex items-center space-x-1 px-2.5 py-1 rounded-lg font-medium ${
                  viewMode === 'list' ? 'bg-emerald-600 text-white' : 'text-slate-400 hover:text-white'
                }`}
              >
                <List className="w-3.5 h-3.5" />
                <span>List View</span>
              </button>
              <button
                onClick={() => setViewMode('graph')}
                className={`flex items-center space-x-1 px-2.5 py-1 rounded-lg font-medium ${
                  viewMode === 'graph' ? 'bg-emerald-600 text-white' : 'text-slate-400 hover:text-white'
                }`}
              >
                <GitFork className="w-3.5 h-3.5" />
                <span>Graph View</span>
              </button>
            </div>
            <button
              onClick={handleExtract}
              disabled={extracting}
              className="flex items-center space-x-1.5 px-3 py-1.5 rounded-xl bg-emerald-600 hover:bg-emerald-500 text-white text-xs font-semibold disabled:opacity-50"
            >
              <RefreshCw className={`w-3.5 h-3.5 ${extracting ? 'animate-spin' : ''}`} />
              <span>{extracting ? 'Extracting...' : 'Refresh Dependencies'}</span>
            </button>
          </div>
        </div>

        {/* Summary Counters + Filters */}
        {data && (
          <div className="flex flex-wrap items-center justify-between gap-3 pt-2 border-t border-slate-800/80 text-xs">
            <div className="flex flex-wrap gap-2">
              <span className="px-2.5 py-1 rounded-lg bg-slate-950 border border-slate-800 text-slate-300">
                Active Edges: <strong className="text-white">{data.counts.total_active_edges}</strong>
              </span>
              <span className="px-2.5 py-1 rounded-lg bg-emerald-950/30 border border-emerald-800/60 text-emerald-300">
                Explicit: <strong>{data.counts.explicit_edges}</strong>
              </span>
              <span className="px-2.5 py-1 rounded-lg bg-amber-950/30 border border-amber-800/60 text-amber-300">
                Inferred Possible: <strong>{data.counts.inferred_edges}</strong>
              </span>
              {data.has_cycles && (
                <span className="px-2.5 py-1 rounded-lg bg-red-950/40 border border-red-700/70 text-red-300 font-semibold">
                  Cycles Detected: {data.counts.cycle_count}
                </span>
              )}
            </div>

            <div className="flex flex-wrap items-center gap-3">
              <select
                value={depTypeFilter}
                onChange={(e) => setDepTypeFilter(e.target.value)}
                className="bg-slate-950 border border-slate-700 rounded-lg px-2.5 py-1 text-xs text-slate-200"
              >
                <option value="">All types</option>
                <option value="blocks">blocks</option>
                <option value="depends_on">depends_on</option>
                <option value="requires">requires</option>
              </select>
              <label className="flex items-center space-x-1.5 text-slate-300 cursor-pointer">
                <input
                  type="checkbox"
                  checked={includeInferred}
                  onChange={(e) => setIncludeInferred(e.target.checked)}
                />
                <span>Show inferred</span>
              </label>
              <label className="flex items-center space-x-1.5 text-slate-300 cursor-pointer">
                <input
                  type="checkbox"
                  checked={includeRemoved}
                  onChange={(e) => setIncludeRemoved(e.target.checked)}
                />
                <span>Show removed</span>
              </label>
            </div>
          </div>
        )}
      </div>

      {error && (
        <div className="p-3 bg-red-950/50 border border-red-800 rounded-xl text-xs text-red-200">{error}</div>
      )}

      {/* Cycle Warning Banner (Never silently deletes edges) */}
      {data?.has_cycles && (
        <div className="bg-red-950/30 border border-red-700/70 rounded-2xl p-4 space-y-2">
          <div className="flex items-center space-x-2 text-xs font-bold text-red-300">
            <AlertTriangle className="w-4 h-4 text-red-400" />
            <span>Circular Dependency Warning — Review Required (Edges Preserved)</span>
          </div>
          {data.cycles.map((c, idx) => (
            <p key={idx} className="text-xs text-red-200/90">
              • {c.message}
            </p>
          ))}
        </div>
      )}

      {/* Empty State */}
      {!loading && data && data.edges.length === 0 && (
        <div className="bg-slate-900/70 border border-slate-800 rounded-2xl p-8 text-center space-y-2">
          <GitFork className="w-8 h-8 text-slate-600 mx-auto" />
          <h3 className="text-sm font-semibold text-slate-300">No Dependency Evidence Recorded</h3>
          <p className="text-xs text-slate-400 max-w-md mx-auto">
            {data.empty_state_note || 'An empty dependency graph means no dependency evidence is currently recorded — not that no dependencies exist.'}
          </p>
        </div>
      )}

      {/* Main Content: Graph/List + Task Detail Chain */}
      {data && data.edges.length > 0 && (
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-5">
          <div className="lg:col-span-2 space-y-3">
            {viewMode === 'graph' ? (
              <div className="bg-slate-900/80 border border-slate-800 rounded-2xl p-4 overflow-x-auto">
                <p className="text-[11px] text-slate-400 mb-3">
                  Click any node to inspect its upstream blockers and downstream affected tasks. Dashed amber lines represent inferred possible dependencies.
                </p>
                <svg width={graphLayout.width} height={graphLayout.height} className="block">
                  <defs>
                    <marker id="dep-arrow" markerWidth="8" markerHeight="8" refX="7" refY="4" orient="auto">
                      <path d="M0,0 L8,4 L0,8 Z" fill="#10b981" />
                    </marker>
                    <marker id="dep-arrow-inf" markerWidth="8" markerHeight="8" refX="7" refY="4" orient="auto">
                      <path d="M0,0 L8,4 L0,8 Z" fill="#f59e0b" />
                    </marker>
                  </defs>
                  {graphLayout.edges.map(({ edge, from, to }) => (
                    <g key={edge.id}>
                      <line
                        x1={from.x + 170}
                        y1={from.y + 24}
                        x2={to.x}
                        y2={to.y + 24}
                        stroke={edge.is_inferred ? '#f59e0b' : '#10b981'}
                        strokeWidth="2"
                        strokeDasharray={edge.is_inferred ? '5,4' : undefined}
                        markerEnd={edge.is_inferred ? 'url(#dep-arrow-inf)' : 'url(#dep-arrow)'}
                      />
                    </g>
                  ))}
                  {graphLayout.nodes.map((node) => {
                    const isSel = selectedTaskId === node.id;
                    return (
                      <g
                        key={node.id}
                        transform={`translate(${node.x}, ${node.y})`}
                        onClick={() => setSelectedTaskId(node.id)}
                        className="cursor-pointer"
                      >
                        <rect
                          width="170"
                          height="48"
                          rx="10"
                          fill={isSel ? '#064e3b' : '#0f172a'}
                          stroke={isSel ? '#10b981' : '#334155'}
                          strokeWidth={isSel ? '2' : '1.5'}
                        />
                        <text x="10" y="21" fill="#f8fafc" fontSize="12" fontWeight="600">
                          {node.title.slice(0, 21)}
                        </text>
                        <text x="10" y="38" fill="#94a3b8" fontSize="10">
                          {node.status}
                        </text>
                      </g>
                    );
                  })}
                </svg>
              </div>
            ) : (
              <div className="space-y-3">
                {data.edges.map((edge) => (
                  <div
                    key={edge.id}
                    className={`bg-slate-900/80 border rounded-2xl p-4 space-y-2.5 ${
                      edge.is_removed
                        ? 'border-slate-800/50 opacity-60'
                        : edge.is_inferred
                        ? 'border-amber-700/50'
                        : 'border-slate-800'
                    }`}
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex flex-wrap items-center gap-2 text-xs font-semibold">
                        <button
                          onClick={() => setSelectedTaskId(edge.from_task_id)}
                          className="px-2 py-1 rounded-lg bg-slate-950 border border-slate-700 text-white hover:border-emerald-500"
                        >
                          {edge.from_task_title}
                        </button>
                        <ArrowRight className="w-3.5 h-3.5 text-emerald-400" />
                        <span className="px-2 py-0.5 rounded bg-slate-800 text-slate-300 font-mono text-[11px]">
                          {edge.dependency_type}
                        </span>
                        <ArrowRight className="w-3.5 h-3.5 text-emerald-400" />
                        <button
                          onClick={() => setSelectedTaskId(edge.to_task_id)}
                          className="px-2 py-1 rounded-lg bg-slate-950 border border-slate-700 text-white hover:border-emerald-500"
                        >
                          {edge.to_task_title}
                        </button>
                      </div>

                      <div className="flex items-center gap-1.5 text-[10px]">
                        {edge.is_inferred ? (
                          <span className="px-2 py-0.5 rounded bg-amber-950/60 border border-amber-700/60 text-amber-300 font-semibold">
                            inferred possible
                          </span>
                        ) : (
                          <span className="px-2 py-0.5 rounded bg-emerald-950/60 border border-emerald-700/60 text-emerald-300 font-semibold">
                            explicit
                          </span>
                        )}
                        {edge.is_user_confirmed && (
                          <span className="px-2 py-0.5 rounded bg-sky-950/60 border border-sky-700/60 text-sky-300 font-semibold">
                            user confirmed
                          </span>
                        )}
                        {edge.is_removed && (
                          <span className="px-2 py-0.5 rounded bg-red-950/60 border border-red-700/60 text-red-300 font-semibold">
                            removed
                          </span>
                        )}
                      </div>
                    </div>

                    {edge.rationale && (
                      <p className="text-xs text-slate-400 italic">"{edge.rationale}"</p>
                    )}

                    <div className="flex flex-wrap items-center justify-between gap-2 pt-1 text-xs">
                      <div className="flex items-center space-x-2">
                        {edge.citation && (
                          <button
                            onClick={() => setActiveCitation(edge.citation!)}
                            className="inline-flex items-center space-x-1 text-[11px] text-emerald-400 hover:text-emerald-300"
                          >
                            <Eye className="w-3.5 h-3.5" />
                            <span>Inspect source evidence</span>
                          </button>
                        )}
                      </div>

                      <div className="flex items-center space-x-2">
                        {!edge.is_removed ? (
                          <>
                            {edge.is_inferred && (
                              <button
                                onClick={() => handleReview(edge, 'confirm')}
                                className="inline-flex items-center space-x-1 px-2 py-1 rounded-lg bg-emerald-950/60 hover:bg-emerald-900/70 border border-emerald-700/60 text-emerald-300 text-[11px]"
                              >
                                <CheckCircle2 className="w-3 h-3" />
                                <span>Confirm</span>
                              </button>
                            )}
                            <button
                              onClick={() => handleReview(edge, 'correct', true)}
                              className="inline-flex items-center space-x-1 px-2 py-1 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-200 text-[11px]"
                            >
                              <ArrowLeftRight className="w-3 h-3" />
                              <span>Reverse</span>
                            </button>
                            <button
                              onClick={() => handleReview(edge, 'remove')}
                              className="inline-flex items-center space-x-1 px-2 py-1 rounded-lg bg-red-950/50 hover:bg-red-900/60 border border-red-800/60 text-red-300 text-[11px]"
                            >
                              <Trash2 className="w-3 h-3" />
                              <span>Remove</span>
                            </button>
                          </>
                        ) : (
                          <button
                            onClick={() => handleReview(edge, 'restore')}
                            className="px-2 py-1 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-200 text-[11px]"
                          >
                            Restore
                          </button>
                        )}
                      </div>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>

          {/* Right Column: Task Chain Detail */}
          <div className="bg-slate-900/80 border border-slate-800 rounded-2xl p-4 space-y-4 h-fit">
            <h3 className="text-xs font-bold uppercase tracking-wider text-slate-400">
              Task Dependency Chain
            </h3>
            {selectedChain ? (
              <div className="space-y-4">
                <div className="p-3 rounded-xl bg-slate-950 border border-slate-800">
                  <div className="text-sm font-bold text-white">{selectedChain.task_title}</div>
                </div>

                <div>
                  <h4 className="text-[11px] font-semibold text-amber-300 uppercase mb-1.5">
                    Upstream Blockers ({selectedChain.upstream_blockers.length})
                  </h4>
                  {selectedChain.upstream_blockers.length === 0 ? (
                    <p className="text-xs text-slate-500">No recorded upstream blockers.</p>
                  ) : (
                    <ul className="space-y-1.5">
                      {selectedChain.upstream_blockers.map((n) => (
                        <li
                          key={`${n.task_id}-${n.edge_id}`}
                          className="text-xs p-2 rounded-lg bg-slate-950 border border-slate-800 flex items-center justify-between"
                        >
                          <span className="text-slate-200 font-medium">{n.title}</span>
                          <span className="text-[10px] text-slate-400">
                            depth {n.depth} • {n.current_status}
                          </span>
                        </li>
                      ))}
                    </ul>
                  )}
                </div>

                <div>
                  <h4 className="text-[11px] font-semibold text-emerald-300 uppercase mb-1.5">
                    Downstream Affected ({selectedChain.downstream_affected.length})
                  </h4>
                  {selectedChain.downstream_affected.length === 0 ? (
                    <p className="text-xs text-slate-500">No recorded downstream tasks.</p>
                  ) : (
                    <ul className="space-y-1.5">
                      {selectedChain.downstream_affected.map((n) => (
                        <li
                          key={`${n.task_id}-${n.edge_id}`}
                          className="text-xs p-2 rounded-lg bg-slate-950 border border-slate-800 flex items-center justify-between"
                        >
                          <span className="text-slate-200 font-medium">{n.title}</span>
                          <span className="text-[10px] text-slate-400">
                            depth {n.depth} • {n.current_status}
                          </span>
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
              </div>
            ) : (
              <p className="text-xs text-slate-500">Select any task node to inspect upstream blockers and downstream impact.</p>
            )}
          </div>
        </div>
      )}

      {activeCitation && (
        <EvidenceModal workspaceId={workspaceId} citation={activeCitation} onClose={() => setActiveCitation(null)} />
      )}
    </div>
  );
};

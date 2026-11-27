import React, { useEffect, useState } from 'react';
import {
  GraphEntityItem,
  GraphOverviewResponse,
  GraphTraversalResponse,
  MergedEntityEntry,
  ResolvedCitation,
} from '../types';
import { api } from '../api/client';
import { EvidenceModal } from './EvidenceModal';
import {
  ArrowRight,
  Cpu,
  GitMerge,
  Loader2,
  Network,
  RefreshCw,
  Search,
  Split,
} from 'lucide-react';

interface Props {
  workspaceId: string;
}

const ENTITY_TYPES = [
  'Person',
  'Team',
  'Task',
  'Decision',
  'Milestone',
  'Document',
  'ProjectModule',
  'Service',
  'API',
  'Technology',
  'Requirement',
  'Risk',
  'Topic',
];

export const ArchitecturePanel: React.FC<Props> = ({ workspaceId }) => {
  const [graph, setGraph] = useState<GraphOverviewResponse | null>(null);
  const [merged, setMerged] = useState<MergedEntityEntry[]>([]);
  const [loading, setLoading] = useState(true);
  const [extracting, setExtracting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [entityTypeFilter, setEntityTypeFilter] = useState('');
  const [statusFilter, setStatusFilter] = useState('');
  const [search, setSearch] = useState('');

  const [selectedEntity, setSelectedEntity] = useState<GraphEntityItem | null>(null);
  const [traversal, setTraversal] = useState<GraphTraversalResponse | null>(null);
  const [traversalDepth, setTraversalDepth] = useState(2);
  const [traversalLoading, setTraversalLoading] = useState(false);

  const [mergeKeepId, setMergeKeepId] = useState('');
  const [mergeDropId, setMergeDropId] = useState('');
  const [activeCitation, setActiveCitation] = useState<ResolvedCitation | null>(null);

  const loadGraph = async () => {
    setLoading(true);
    setError(null);
    try {
      const [g, m] = await Promise.all([
        api.getGraph(workspaceId, {
          entity_type: entityTypeFilter || undefined,
          status_label: statusFilter || undefined,
          search: search || undefined,
        }),
        api.listMergedEntities(workspaceId),
      ]);
      setGraph(g);
      setMerged(m.items);
      if (g.entities.length > 0 && !selectedEntity) {
        inspectEntity(g.entities[0], traversalDepth);
      }
    } catch (err: any) {
      setError(err.message || 'Failed to load architecture graph');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    setSelectedEntity(null);
    setTraversal(null);
    loadGraph();
  }, [workspaceId, entityTypeFilter, statusFilter]);

  const handleRebuild = async () => {
    setExtracting(true);
    setError(null);
    try {
      await api.extractGraph(workspaceId);
      await loadGraph();
    } catch (err: any) {
      setError(err.message || 'Graph rebuild failed');
    } finally {
      setExtracting(false);
    }
  };

  const inspectEntity = async (entity: GraphEntityItem, depth = traversalDepth) => {
    setSelectedEntity(entity);
    setTraversalLoading(true);
    setError(null);
    try {
      const tr = await api.traverseEntity(workspaceId, entity.id, depth);
      setTraversal(tr);
    } catch (err: any) {
      setError(err.message || 'Failed to traverse entity relationships');
    } finally {
      setTraversalLoading(false);
    }
  };

  const handleMerge = async (keepId: string, dropId: string, reason: string) => {
    if (!keepId || !dropId || keepId === dropId) return;
    setError(null);
    try {
      await api.mergeEntities(workspaceId, {
        keep_entity_id: keepId,
        merge_entity_id: dropId,
        reason,
      });
      await loadGraph();
    } catch (err: any) {
      setError(err.message || 'Entity merge failed');
    }
  };

  const handleSplit = async (entityId: string) => {
    setError(null);
    try {
      await api.splitEntity(workspaceId, entityId, 'Restored separate entity identity via UI');
      await loadGraph();
    } catch (err: any) {
      setError(err.message || 'Entity split failed');
    }
  };

  const statusPill = (statusLabel: string, validationState: string) => {
    if (statusLabel === 'implemented' || statusLabel === 'confirmed') {
      return (
        <span className="px-2 py-0.5 rounded-full text-[10px] font-semibold bg-emerald-950/70 text-emerald-300 border border-emerald-700/60">
          {statusLabel} ({validationState})
        </span>
      );
    }
    if (statusLabel === 'proposed') {
      return (
        <span className="px-2 py-0.5 rounded-full text-[10px] font-semibold bg-amber-950/70 text-amber-300 border border-amber-700/60">
          Proposed ({validationState})
        </span>
      );
    }
    if (statusLabel === 'superseded') {
      return (
        <span className="px-2 py-0.5 rounded-full text-[10px] font-semibold bg-slate-800 text-slate-400 border border-slate-600 line-through">
          Superseded
        </span>
      );
    }
    return (
      <span className="px-2 py-0.5 rounded-full text-[10px] font-semibold bg-sky-950/60 text-sky-300 border border-sky-700/60">
        {statusLabel} ({validationState})
      </span>
    );
  };

  return (
    <div className="space-y-5" data-testid="architecture-panel">
      {/* Header & Filters */}
      <div className="bg-slate-800/80 border border-slate-700/60 rounded-xl p-4 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-sm font-bold text-slate-100 flex items-center space-x-2">
              <Network className="w-4 h-4 text-emerald-400" />
              <span>Project Knowledge Graph & Technical Architecture Explorer</span>
            </h2>
            <p className="text-xs text-slate-400 mt-0.5">
              Every node and relationship is backed strictly by persisted evidence records. Proposed/inferred items remain distinct from confirmed components.
            </p>
          </div>
          <button
            onClick={handleRebuild}
            disabled={extracting}
            className="flex items-center space-x-1.5 px-3 py-1.5 bg-slate-700 hover:bg-slate-600 text-xs text-slate-100 rounded-lg"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${extracting ? 'animate-spin' : ''}`} />
            <span>{extracting ? 'Extracting...' : 'Rebuild Graph'}</span>
          </button>
        </div>

        <div className="flex flex-wrap items-center gap-2 text-xs">
          <form
            onSubmit={(e) => {
              e.preventDefault();
              loadGraph();
            }}
            className="flex items-center space-x-1.5"
          >
            <div className="relative">
              <Search className="w-3.5 h-3.5 text-slate-400 absolute left-2.5 top-2.5" />
              <input
                type="text"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Filter entities..."
                className="pl-8 pr-3 py-1.5 bg-slate-900 border border-slate-700 rounded-lg text-slate-100 placeholder-slate-500"
              />
            </div>
            <button type="submit" className="px-3 py-1.5 bg-slate-700 hover:bg-slate-600 rounded-lg text-slate-100">
              Filter
            </button>
          </form>

          <select
            value={entityTypeFilter}
            onChange={(e) => setEntityTypeFilter(e.target.value)}
            aria-label="Filter by entity type"
            className="px-2.5 py-1.5 bg-slate-900 border border-slate-700 rounded-lg text-slate-200"
          >
            <option value="">All Entity Types</option>
            {ENTITY_TYPES.map((t) => (
              <option key={t} value={t}>
                {t}
              </option>
            ))}
          </select>

          <select
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            aria-label="Filter by architecture status"
            className="px-2.5 py-1.5 bg-slate-900 border border-slate-700 rounded-lg text-slate-200"
          >
            <option value="">All Architecture Statuses</option>
            <option value="implemented">Implemented</option>
            <option value="confirmed">Confirmed</option>
            <option value="proposed">Proposed</option>
            <option value="mentioned">Mentioned</option>
            <option value="superseded">Superseded</option>
          </select>
        </div>
      </div>

      {error && (
        <div className="bg-red-950/40 border border-red-700/60 rounded-xl px-4 py-2.5 text-xs text-red-200">
          {error}
        </div>
      )}

      {/* Counts Bar */}
      {graph && (
        <div className="grid grid-cols-2 sm:grid-cols-6 gap-2.5 text-xs">
          <div className="bg-slate-800/80 border border-slate-700/60 rounded-xl p-3">
            <div className="text-slate-400">Persisted Entities</div>
            <div className="text-xl font-bold text-slate-100 mt-0.5">{graph.counts.total_entities}</div>
          </div>
          <div className="bg-slate-800/80 border border-slate-700/60 rounded-xl p-3">
            <div className="text-slate-400">Typed Edges</div>
            <div className="text-xl font-bold text-emerald-400 mt-0.5">{graph.counts.total_relations}</div>
          </div>
          <div className="bg-slate-800/80 border border-slate-700/60 rounded-xl p-3">
            <div className="text-slate-400">Confirmed</div>
            <div className="text-xl font-bold text-teal-400 mt-0.5">{graph.counts.confirmed_entities}</div>
          </div>
          <div className="bg-slate-800/80 border border-slate-700/60 rounded-xl p-3">
            <div className="text-slate-400">Proposed / Inferred</div>
            <div className="text-xl font-bold text-amber-400 mt-0.5">{graph.counts.proposed_or_inferred_entities}</div>
          </div>
          <div className="bg-slate-800/80 border border-slate-700/60 rounded-xl p-3">
            <div className="text-slate-400">Tech Confirmed</div>
            <div className="text-xl font-bold text-emerald-300 mt-0.5">{graph.counts.technologies_confirmed}</div>
          </div>
          <div className="bg-slate-800/80 border border-slate-700/60 rounded-xl p-3">
            <div className="text-slate-400">Tech Proposed</div>
            <div className="text-xl font-bold text-amber-300 mt-0.5">{graph.counts.technologies_proposed}</div>
          </div>
        </div>
      )}

      {/* Split View: Entity Index (left) & Neighborhood Explorer (right) */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
        {/* Entities List */}
        <div className="lg:col-span-5 bg-slate-800/80 border border-slate-700/60 rounded-xl overflow-hidden flex flex-col max-h-[540px]">
          <div className="px-4 py-2.5 bg-slate-900/70 border-b border-slate-700/60 text-xs font-bold text-slate-300 uppercase">
            Entities ({graph?.entities.length || 0})
          </div>
          {loading ? (
            <div className="p-8 flex items-center justify-center space-x-2 text-xs text-slate-400">
              <Loader2 className="w-4 h-4 animate-spin text-emerald-400" />
              <span>Loading graph entities...</span>
            </div>
          ) : !graph || graph.entities.length === 0 ? (
            <div className="p-8 text-center text-xs text-slate-400">
              No persisted graph entities match this filter.
            </div>
          ) : (
            <div className="divide-y divide-slate-700/50 overflow-y-auto">
              {graph.entities.map((ent) => (
                <button
                  key={ent.id}
                  onClick={() => inspectEntity(ent)}
                  className={`w-full text-left p-3 hover:bg-slate-700/40 transition flex items-center justify-between gap-2 ${
                    selectedEntity?.id === ent.id ? 'bg-emerald-950/30 border-l-2 border-emerald-500' : ''
                  }`}
                >
                  <div className="min-w-0">
                    <div className="flex items-center space-x-2">
                      <span className="text-[10px] font-mono uppercase px-1.5 py-0.5 rounded bg-slate-900 text-teal-300 border border-slate-700">
                        {ent.entity_type}
                      </span>
                      <span className="text-xs font-semibold text-slate-100 truncate">
                        {ent.canonical_name}
                      </span>
                    </div>
                  </div>
                  {statusPill(ent.status_label, ent.validation_state)}
                </button>
              ))}
            </div>
          )}
        </div>

        {/* Bounded Traversal Neighborhood Viewer */}
        <div className="lg:col-span-7 bg-slate-800/80 border border-slate-700/60 rounded-xl p-4 space-y-4 max-h-[540px] overflow-y-auto" data-testid="graph-traversal-view">
          {!selectedEntity ? (
            <div className="text-center py-16 text-xs text-slate-400">
              Select any persisted entity on the left to inspect its bounded neighborhood & evidence links.
            </div>
          ) : traversalLoading ? (
            <div className="flex items-center justify-center py-16 space-x-2 text-xs text-slate-400">
              <Loader2 className="w-4 h-4 animate-spin text-emerald-400" />
              <span>Traversing relations (max depth {traversalDepth})...</span>
            </div>
          ) : traversal ? (
            <>
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-700/60 pb-3">
                <div>
                  <div className="flex items-center space-x-2">
                    <Cpu className="w-4 h-4 text-emerald-400" />
                    <span className="text-sm font-bold text-slate-100">{traversal.root.canonical_name}</span>
                    <span className="text-[10px] font-mono uppercase px-1.5 py-0.5 rounded bg-slate-900 text-teal-300">
                      {traversal.root.entity_type}
                    </span>
                    {statusPill(traversal.root.status_label, traversal.root.validation_state)}
                  </div>
                  <div className="text-[11px] text-slate-400 mt-1">
                    Traversal depth capped at {traversal.max_depth_applied} • {traversal.nodes.length} reachable node(s), {traversal.edges.length} evidence-backed edge(s)
                  </div>
                </div>
                <select
                  value={traversalDepth}
                  onChange={(e) => {
                    const d = Number(e.target.value);
                    setTraversalDepth(d);
                    inspectEntity(selectedEntity, d);
                  }}
                  aria-label="Traversal depth"
                  className="px-2 py-1 bg-slate-900 border border-slate-700 rounded text-xs text-slate-200"
                >
                  <option value={1}>Depth 1</option>
                  <option value={2}>Depth 2</option>
                  <option value={3}>Depth 3</option>
                </select>
              </div>

              <div className="space-y-2">
                <div className="text-xs font-bold uppercase text-slate-300">Connected Relationships</div>
                {traversal.edges.length === 0 ? (
                  <p className="text-xs text-slate-500">No persisted edges attached directly to this entity yet.</p>
                ) : (
                  traversal.edges.map((edge) => (
                    <div key={edge.id} className="bg-slate-900/70 border border-slate-700/70 rounded-lg p-3 text-xs space-y-1">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex flex-wrap items-center gap-1.5 font-medium">
                          <span className="text-slate-100">{edge.subject_name}</span>
                          <ArrowRight className="w-3 h-3 text-emerald-400" />
                          <span className="px-1.5 py-0.5 rounded bg-slate-800 text-emerald-300 font-mono text-[10px]">
                            {edge.predicate}
                          </span>
                          <ArrowRight className="w-3 h-3 text-emerald-400" />
                          <span className="text-slate-100">{edge.object_name}</span>
                        </div>
                        <span className="text-[10px] text-slate-400">
                          {edge.validation_state} ({Math.round(edge.confidence * 100)}%)
                        </span>
                      </div>
                      {edge.rationale && (
                        <div className="text-[11px] text-slate-400">{edge.rationale}</div>
                      )}
                      {edge.citation && (
                        <div className="flex items-center justify-between gap-2 pt-1 text-[11px]">
                          <span className="text-slate-300 truncate italic">"{edge.citation.exact_excerpt}"</span>
                          <button
                            onClick={() => setActiveCitation(edge.citation || null)}
                            className="text-emerald-400 hover:text-emerald-300 underline shrink-0"
                          >
                            Evidence
                          </button>
                        </div>
                      )}
                    </div>
                  ))
                )}
              </div>
            </>
          ) : null}
        </div>
      </div>

      {/* Cautious Entity Resolution: Candidate Review + Audited Merge / Split Controls */}
      {graph && (
        <div className="bg-slate-800/80 border border-slate-700/60 rounded-xl p-4 space-y-4 text-xs">
          <div className="font-bold text-slate-100 flex items-center space-x-2">
            <GitMerge className="w-4 h-4 text-sky-400" />
            <span>Entity Resolution & Audited Merge / Split</span>
          </div>

          {graph.merge_candidates.length > 0 && (
            <div className="space-y-2">
              <div className="text-amber-300 font-semibold">
                Similar Person Names Detected (Not Auto-Merged — Review Required):
              </div>
              {graph.merge_candidates.map((mc, idx) => (
                <div
                  key={idx}
                  className="bg-amber-950/30 border border-amber-800/50 rounded-lg p-2.5 flex flex-wrap items-center justify-between gap-2"
                >
                  <div>
                    <span className="font-semibold text-amber-200">
                      "{mc.entity_a.name}" vs "{mc.entity_b.name}"
                    </span>
                    <span className="text-amber-300/80 ml-2">{mc.reason}</span>
                  </div>
                  <button
                    onClick={() => handleMerge(mc.entity_a.id, mc.entity_b.id, mc.reason)}
                    className="px-2.5 py-1 bg-amber-700 hover:bg-amber-600 text-white rounded text-[11px] font-medium"
                  >
                    Merge "{mc.entity_b.name}" &rarr; "{mc.entity_a.name}"
                  </button>
                </div>
              ))}
            </div>
          )}

          <div className="flex flex-wrap items-center gap-2">
            <select
              value={mergeKeepId}
              onChange={(e) => setMergeKeepId(e.target.value)}
              aria-label="Keep entity"
              className="px-2.5 py-1.5 bg-slate-900 border border-slate-700 rounded text-slate-200"
            >
              <option value="">Keep primary entity...</option>
              {graph.entities.map((e) => (
                <option key={e.id} value={e.id}>
                  [{e.entity_type}] {e.canonical_name}
                </option>
              ))}
            </select>
            <select
              value={mergeDropId}
              onChange={(e) => setMergeDropId(e.target.value)}
              aria-label="Merge duplicate entity"
              className="px-2.5 py-1.5 bg-slate-900 border border-slate-700 rounded text-slate-200"
            >
              <option value="">Select duplicate to merge...</option>
              {graph.entities.map((e) => (
                <option key={e.id} value={e.id}>
                  [{e.entity_type}] {e.canonical_name}
                </option>
              ))}
            </select>
            <button
              onClick={() => handleMerge(mergeKeepId, mergeDropId, 'Manual audited merge via Explorer')}
              disabled={!mergeKeepId || !mergeDropId || mergeKeepId === mergeDropId}
              className="px-3 py-1.5 bg-sky-600 hover:bg-sky-500 disabled:opacity-40 text-white rounded font-semibold"
            >
              Merge Entities
            </button>
          </div>

          {merged.length > 0 && (
            <div className="space-y-1.5 border-t border-slate-700/60 pt-3">
              <div className="text-slate-400 font-semibold">Previously Merged Entities (Split / Restore Available):</div>
              {merged.map((m) => (
                <div key={m.id} className="flex items-center justify-between bg-slate-900/60 border border-slate-700/60 rounded px-3 py-1.5">
                  <span className="text-slate-300">
                    "{m.canonical_name}" ({m.entity_type}) merged into <strong>{m.parent_name}</strong>
                  </span>
                  <button
                    onClick={() => handleSplit(m.id)}
                    className="inline-flex items-center space-x-1 px-2 py-1 bg-slate-700 hover:bg-slate-600 text-slate-100 rounded text-[11px]"
                  >
                    <Split className="w-3 h-3" />
                    <span>Split / Restore</span>
                  </button>
                </div>
              ))}
            </div>
          )}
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

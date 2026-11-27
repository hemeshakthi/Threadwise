import {
  Workspace,
  Source,
  IngestionReport,
  ChatMessage,
  AskResponse,
  SessionSummary,
  SessionDetail,
  ResolvedCitation,
  WorkspaceOverview,
  TaskProjection,
  TaskHistoryEntry,
  DecisionProjection,
  DecisionHistoryEntry,
  TimelineResponse,
  SourceVersion,
  DocumentBlockItem,
  DocumentSearchHit,
  VersionComparisonResponse,
  TimeTravelStateResponse,
  DateComparisonResponse,
  ReactionsSummaryResponse,
  DiscussionThread,
  TranslateResponse,
  GraphOverviewResponse,
  GraphTraversalResponse,
  MergedEntityEntry,
  DependenciesOverviewResponse,
  MilestoneDetailItem,
  WorkloadAnalysisResponse,
  SignalsListResponse,
  ProactiveSignalItem,
  ProjectPulseResponse,
  ReplyDraftItem,
  GeneratedReportItem,
  ActionDefinition,
  ActionExecuteResponse,
  FeatureDiagnosticsResponse,
} from '../types';

const API_BASE = '/api';

async function parseErrorMessage(res: Response, fallback: string): Promise<string> {
  try {
    const body = await res.json();
    return body.message || body.detail || fallback;
  } catch {
    return fallback;
  }
}

export const api = {
  // Health
  async getHealth(): Promise<{ status: string; database: string }> {
    const res = await fetch(`${API_BASE}/health`);
    if (!res.ok) throw new Error('Health check failed');
    return res.json();
  },

  // Workspaces
  async listWorkspaces(): Promise<Workspace[]> {
    const res = await fetch(`${API_BASE}/workspaces`);
    if (!res.ok) throw new Error(await parseErrorMessage(res, 'Failed to fetch workspaces'));
    return res.json();
  },

  async createWorkspace(name: string, description?: string): Promise<Workspace> {
    const res = await fetch(`${API_BASE}/workspaces`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ name, description }),
    });
    if (!res.ok) throw new Error(await parseErrorMessage(res, 'Failed to create workspace'));
    return res.json();
  },

  async deleteWorkspace(id: string): Promise<void> {
    const res = await fetch(`${API_BASE}/workspaces/${id}`, { method: 'DELETE' });
    if (!res.ok) throw new Error(await parseErrorMessage(res, 'Failed to delete workspace'));
  },

  // Sources
  async listSources(workspaceId: string): Promise<Source[]> {
    const res = await fetch(`${API_BASE}/workspaces/${workspaceId}/sources`);
    if (!res.ok) throw new Error(await parseErrorMessage(res, 'Failed to fetch sources'));
    return res.json();
  },

  async uploadSource(workspaceId: string, file: File): Promise<IngestionReport> {
    const formData = new FormData();
    formData.append('file', file);

    const res = await fetch(`${API_BASE}/workspaces/${workspaceId}/sources/upload`, {
      method: 'POST',
      body: formData,
    });
    if (!res.ok) {
      throw new Error(await parseErrorMessage(res, 'Upload failed'));
    }
    return res.json();
  },

  async deleteSource(workspaceId: string, sourceId: string): Promise<void> {
    const res = await fetch(`${API_BASE}/workspaces/${workspaceId}/sources/${sourceId}`, {
      method: 'DELETE',
    });
    if (!res.ok) throw new Error(await parseErrorMessage(res, 'Failed to delete source'));
  },

  async getSourceMessages(
    workspaceId: string,
    sourceId: string,
    limit: number = 100,
    offset: number = 0
  ): Promise<{ total: number; messages: ChatMessage[] }> {
    const res = await fetch(
      `${API_BASE}/workspaces/${workspaceId}/sources/${sourceId}/messages?limit=${limit}&offset=${offset}`
    );
    if (!res.ok) throw new Error(await parseErrorMessage(res, 'Failed to fetch messages'));
    return res.json();
  },

  async getSourceBlocks(
    workspaceId: string,
    sourceId: string,
    limit: number = 100,
    offset: number = 0,
    versionId?: string
  ): Promise<{ total: number; blocks: DocumentBlockItem[] }> {
    const q = new URLSearchParams({ limit: String(limit), offset: String(offset) });
    if (versionId) q.set('version_id', versionId);
    const res = await fetch(
      `${API_BASE}/workspaces/${workspaceId}/sources/${sourceId}/blocks?${q.toString()}`
    );
    if (!res.ok) throw new Error(await parseErrorMessage(res, 'Failed to fetch document blocks'));
    return res.json();
  },

  async listSourceVersions(workspaceId: string, sourceId: string): Promise<SourceVersion[]> {
    const res = await fetch(`${API_BASE}/workspaces/${workspaceId}/sources/${sourceId}/versions`);
    if (!res.ok) throw new Error(await parseErrorMessage(res, 'Failed to fetch source versions'));
    return res.json();
  },

  async retrySource(workspaceId: string, sourceId: string, versionId?: string): Promise<IngestionReport> {
    const qs = versionId ? `?version_id=${encodeURIComponent(versionId)}` : '';
    const res = await fetch(`${API_BASE}/workspaces/${workspaceId}/sources/${sourceId}/retry${qs}`, {
      method: 'POST',
    });
    if (!res.ok) throw new Error(await parseErrorMessage(res, 'Retry failed'));
    return res.json();
  },

  async confirmSourceVersion(workspaceId: string, sourceId: string, versionId: string): Promise<Source> {
    const res = await fetch(
      `${API_BASE}/workspaces/${workspaceId}/sources/${sourceId}/versions/${versionId}/confirm`,
      { method: 'POST' }
    );
    if (!res.ok) throw new Error(await parseErrorMessage(res, 'Failed to confirm version'));
    return res.json();
  },

  async searchDocuments(
    workspaceId: string,
    query: string,
    fileType?: string
  ): Promise<{ query: string; results: DocumentSearchHit[] }> {
    const q = new URLSearchParams({ q: query });
    if (fileType) q.set('file_type', fileType);
    const res = await fetch(`${API_BASE}/workspaces/${workspaceId}/sources/documents/search?${q.toString()}`);
    if (!res.ok) throw new Error(await parseErrorMessage(res, 'Document search failed'));
    return res.json();
  },

  async compareVersions(
    workspaceId: string,
    params: { source_a_id: string; version_a_id?: string; source_b_id?: string; version_b_id?: string }
  ): Promise<VersionComparisonResponse> {
    const q = new URLSearchParams({ source_a_id: params.source_a_id });
    if (params.version_a_id) q.set('version_a_id', params.version_a_id);
    if (params.source_b_id) q.set('source_b_id', params.source_b_id);
    if (params.version_b_id) q.set('version_b_id', params.version_b_id);
    const res = await fetch(`${API_BASE}/workspaces/${workspaceId}/sources/compare?${q.toString()}`);
    if (!res.ok) throw new Error(await parseErrorMessage(res, 'Comparison failed'));
    return res.json();
  },

  // AI Assistant & Sessions
  async askQuestion(
    workspaceId: string,
    payload: {
      question: string;
      session_id?: string | null;
      source_ids?: string[] | null;
      language_preference?: 'auto' | 'en' | 'hinglish';
      as_of_date?: string | null;
    }
  ): Promise<AskResponse> {
    const res = await fetch(`${API_BASE}/workspaces/${workspaceId}/ask`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    if (!res.ok) throw new Error(await parseErrorMessage(res, 'Failed to get answer'));
    return res.json();
  },

  async listSessions(workspaceId: string): Promise<SessionSummary[]> {
    const res = await fetch(`${API_BASE}/workspaces/${workspaceId}/sessions`);
    if (!res.ok) throw new Error(await parseErrorMessage(res, 'Failed to load sessions'));
    return res.json();
  },

  async createSession(workspaceId: string, title?: string): Promise<SessionSummary> {
    const res = await fetch(`${API_BASE}/workspaces/${workspaceId}/sessions`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ title }),
    });
    if (!res.ok) throw new Error(await parseErrorMessage(res, 'Failed to create session'));
    return res.json();
  },

  async getSession(workspaceId: string, sessionId: string): Promise<SessionDetail> {
    const res = await fetch(`${API_BASE}/workspaces/${workspaceId}/sessions/${sessionId}`);
    if (!res.ok) throw new Error(await parseErrorMessage(res, 'Failed to load conversation'));
    return res.json();
  },

  async deleteSession(workspaceId: string, sessionId: string): Promise<void> {
    const res = await fetch(`${API_BASE}/workspaces/${workspaceId}/sessions/${sessionId}`, {
      method: 'DELETE',
    });
    if (!res.ok) throw new Error(await parseErrorMessage(res, 'Failed to clear session'));
  },

  async submitFeedback(
    workspaceId: string,
    answerId: string,
    payload: {
      feedback_type: 'helpful' | 'wrong_answer' | 'wrong_citation';
      evidence_id?: string | null;
      reason?: string | null;
    }
  ): Promise<void> {
    const res = await fetch(`${API_BASE}/workspaces/${workspaceId}/answers/${answerId}/feedback`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    if (!res.ok) throw new Error(await parseErrorMessage(res, 'Failed to submit feedback'));
  },

  // Intelligence, Overview, Tasks, Decisions, Timeline
  async getOverview(workspaceId: string): Promise<WorkspaceOverview> {
    const res = await fetch(`${API_BASE}/workspaces/${workspaceId}/overview`);
    if (!res.ok) throw new Error(await parseErrorMessage(res, 'Failed to load workspace overview'));
    return res.json();
  },

  async triggerExtract(workspaceId: string): Promise<any> {
    const res = await fetch(`${API_BASE}/workspaces/${workspaceId}/extract`, { method: 'POST' });
    if (!res.ok) throw new Error(await parseErrorMessage(res, 'Extraction failed'));
    return res.json();
  },

  async listTasks(
    workspaceId: string,
    params?: { status?: string; owner?: string; search?: string; limit?: number; offset?: number }
  ): Promise<TaskProjection[]> {
    const q = new URLSearchParams();
    if (params?.status) q.set('status', params.status);
    if (params?.owner) q.set('owner', params.owner);
    if (params?.search) q.set('search', params.search);
    if (params?.limit !== undefined) q.set('limit', String(params.limit));
    if (params?.offset !== undefined) q.set('offset', String(params.offset));
    const qs = q.toString() ? `?${q.toString()}` : '';
    const res = await fetch(`${API_BASE}/workspaces/${workspaceId}/tasks${qs}`);
    if (!res.ok) throw new Error(await parseErrorMessage(res, 'Failed to load tasks'));
    return res.json();
  },

  async getTaskHistory(
    workspaceId: string,
    taskId: string
  ): Promise<{ task: TaskProjection; history: TaskHistoryEntry[] }> {
    const res = await fetch(`${API_BASE}/workspaces/${workspaceId}/tasks/${taskId}/history`);
    if (!res.ok) throw new Error(await parseErrorMessage(res, 'Failed to load task history'));
    return res.json();
  },

  async correctTask(
    workspaceId: string,
    taskId: string,
    payload: {
      owner_name?: string | null;
      status_value: string;
      commitment_date?: string | null;
      reason: string;
      evidence_id: string;
      actor?: string;
    }
  ): Promise<TaskProjection> {
    const res = await fetch(`${API_BASE}/workspaces/${workspaceId}/tasks/${taskId}/correct`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    if (!res.ok) throw new Error(await parseErrorMessage(res, 'Failed to correct task'));
    return res.json();
  },

  async listDecisions(
    workspaceId: string,
    params?: { status?: string; topic?: string; search?: string; limit?: number; offset?: number }
  ): Promise<DecisionProjection[]> {
    const q = new URLSearchParams();
    if (params?.status) q.set('status', params.status);
    if (params?.topic) q.set('topic', params.topic);
    if (params?.search) q.set('search', params.search);
    if (params?.limit !== undefined) q.set('limit', String(params.limit));
    if (params?.offset !== undefined) q.set('offset', String(params.offset));
    const qs = q.toString() ? `?${q.toString()}` : '';
    const res = await fetch(`${API_BASE}/workspaces/${workspaceId}/decisions${qs}`);
    if (!res.ok) throw new Error(await parseErrorMessage(res, 'Failed to load decisions'));
    return res.json();
  },

  async getDecisionHistory(
    workspaceId: string,
    decisionId: string
  ): Promise<{ decision: DecisionProjection; history: DecisionHistoryEntry[] }> {
    const res = await fetch(`${API_BASE}/workspaces/${workspaceId}/decisions/${decisionId}/history`);
    if (!res.ok) throw new Error(await parseErrorMessage(res, 'Failed to load decision history'));
    return res.json();
  },

  async correctDecision(
    workspaceId: string,
    decisionId: string,
    payload: {
      decision_text: string;
      status_value: string;
      reason: string;
      evidence_id: string;
      actor?: string;
    }
  ): Promise<DecisionProjection> {
    const res = await fetch(`${API_BASE}/workspaces/${workspaceId}/decisions/${decisionId}/correct`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    if (!res.ok) throw new Error(await parseErrorMessage(res, 'Failed to correct decision'));
    return res.json();
  },

  async getTimeline(
    workspaceId: string,
    params?: {
      start_date?: string;
      end_date?: string;
      sender?: string;
      source_id?: string;
      topic?: string;
      event_type?: string;
      search?: string;
      limit?: number;
      offset?: number;
    }
  ): Promise<TimelineResponse> {
    const q = new URLSearchParams();
    if (params?.start_date) q.set('start_date', params.start_date);
    if (params?.end_date) q.set('end_date', params.end_date);
    if (params?.sender) q.set('sender', params.sender);
    if (params?.source_id) q.set('source_id', params.source_id);
    if (params?.topic) q.set('topic', params.topic);
    if (params?.event_type) q.set('event_type', params.event_type);
    if (params?.search) q.set('search', params.search);
    if (params?.limit !== undefined) q.set('limit', String(params.limit));
    if (params?.offset !== undefined) q.set('offset', String(params.offset));
    const qs = q.toString() ? `?${q.toString()}` : '';
    const res = await fetch(`${API_BASE}/workspaces/${workspaceId}/timeline${qs}`);
    if (!res.ok) throw new Error(await parseErrorMessage(res, 'Failed to load timeline'));
    return res.json();
  },

  async getStateAsOf(workspaceId: string, at: string): Promise<TimeTravelStateResponse> {
    const res = await fetch(`${API_BASE}/workspaces/${workspaceId}/temporal/as-of?at=${encodeURIComponent(at)}`);
    if (!res.ok) throw new Error(await parseErrorMessage(res, 'Failed to reconstruct historical state'));
    return res.json();
  },

  async compareDates(workspaceId: string, dateA: string, dateB: string): Promise<DateComparisonResponse> {
    const res = await fetch(
      `${API_BASE}/workspaces/${workspaceId}/temporal/compare?date_a=${encodeURIComponent(dateA)}&date_b=${encodeURIComponent(dateB)}`
    );
    if (!res.ok) throw new Error(await parseErrorMessage(res, 'Failed to compare dates'));
    return res.json();
  },

  async getReactionsSummary(workspaceId: string): Promise<ReactionsSummaryResponse> {
    const res = await fetch(`${API_BASE}/workspaces/${workspaceId}/temporal/reactions`);
    if (!res.ok) throw new Error(await parseErrorMessage(res, 'Failed to load reactions summary'));
    return res.json();
  },

  async listThreads(workspaceId: string, messageId?: string): Promise<{ total: number; items: DiscussionThread[] }> {
    const qs = messageId ? `?message_id=${encodeURIComponent(messageId)}` : '';
    const res = await fetch(`${API_BASE}/workspaces/${workspaceId}/threads${qs}`);
    if (!res.ok) throw new Error(await parseErrorMessage(res, 'Failed to load discussion threads'));
    return res.json();
  },

  async reconstructThreads(workspaceId: string): Promise<{ total: number; items: DiscussionThread[] }> {
    const res = await fetch(`${API_BASE}/workspaces/${workspaceId}/threads/reconstruct`, { method: 'POST' });
    if (!res.ok) throw new Error(await parseErrorMessage(res, 'Failed to reconstruct threads'));
    return res.json();
  },

  async correctThread(
    workspaceId: string,
    threadId: string,
    payload: { action: 'ignore' | 'confirm' | 'unlink_message'; message_id?: string; reason?: string }
  ): Promise<DiscussionThread> {
    const res = await fetch(`${API_BASE}/workspaces/${workspaceId}/threads/${threadId}/correct`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    if (!res.ok) throw new Error(await parseErrorMessage(res, 'Failed to apply thread correction'));
    return res.json();
  },

  async translateText(workspaceId: string, text: string, targetLang: 'en' | 'hinglish' = 'en'): Promise<TranslateResponse> {
    const res = await fetch(`${API_BASE}/workspaces/${workspaceId}/translate`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ text, target_lang: targetLang }),
    });
    if (!res.ok) throw new Error(await parseErrorMessage(res, 'Translation failed'));
    return res.json();
  },

  async resolveEvidence(workspaceId: string, evidenceId: string): Promise<ResolvedCitation> {
    const res = await fetch(`${API_BASE}/workspaces/${workspaceId}/evidence/${evidenceId}`);
    if (!res.ok) throw new Error(await parseErrorMessage(res, 'Failed to load evidence citation'));
    return res.json();
  },

  // Knowledge Graph & Technical Architecture
  async getGraph(
    workspaceId: string,
    params?: { entity_type?: string; validation_state?: string; status_label?: string; search?: string }
  ): Promise<GraphOverviewResponse> {
    const q = new URLSearchParams();
    if (params?.entity_type) q.set('entity_type', params.entity_type);
    if (params?.validation_state) q.set('validation_state', params.validation_state);
    if (params?.status_label) q.set('status_label', params.status_label);
    if (params?.search) q.set('search', params.search);
    const qs = q.toString() ? `?${q.toString()}` : '';
    const res = await fetch(`${API_BASE}/workspaces/${workspaceId}/graph${qs}`);
    if (!res.ok) throw new Error(await parseErrorMessage(res, 'Failed to load knowledge graph'));
    return res.json();
  },

  async extractGraph(workspaceId: string): Promise<GraphOverviewResponse> {
    const res = await fetch(`${API_BASE}/workspaces/${workspaceId}/graph/extract?force=true`, { method: 'POST' });
    if (!res.ok) throw new Error(await parseErrorMessage(res, 'Graph extraction failed'));
    return res.json();
  },

  async traverseEntity(workspaceId: string, entityId: string, maxDepth: number = 2): Promise<GraphTraversalResponse> {
    const res = await fetch(`${API_BASE}/workspaces/${workspaceId}/graph/entities/${entityId}/traverse?max_depth=${maxDepth}`);
    if (!res.ok) throw new Error(await parseErrorMessage(res, 'Graph traversal failed'));
    return res.json();
  },

  async listMergedEntities(workspaceId: string): Promise<{ items: MergedEntityEntry[] }> {
    const res = await fetch(`${API_BASE}/workspaces/${workspaceId}/graph/merged`);
    if (!res.ok) throw new Error(await parseErrorMessage(res, 'Failed to load merged entities'));
    return res.json();
  },

  async mergeEntities(
    workspaceId: string,
    payload: { keep_entity_id: string; merge_entity_id: string; reason?: string }
  ): Promise<any> {
    const res = await fetch(`${API_BASE}/workspaces/${workspaceId}/graph/entities/merge`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    if (!res.ok) throw new Error(await parseErrorMessage(res, 'Merge failed'));
    return res.json();
  },

  async splitEntity(workspaceId: string, entityId: string, reason?: string): Promise<any> {
    const res = await fetch(`${API_BASE}/workspaces/${workspaceId}/graph/entities/${entityId}/split`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ reason: reason || 'User unmerged entity' }),
    });
    if (!res.ok) throw new Error(await parseErrorMessage(res, 'Split failed'));
    return res.json();
  },

  // Phase 11 — Dependencies, Milestones & Team Workload
  async getDependencies(
    workspaceId: string,
    params?: { task_id?: string; dependency_type?: string; include_inferred?: boolean; include_removed?: boolean; module?: string }
  ): Promise<DependenciesOverviewResponse> {
    const q = new URLSearchParams();
    if (params?.task_id) q.set('task_id', params.task_id);
    if (params?.dependency_type) q.set('dependency_type', params.dependency_type);
    if (params?.include_inferred !== undefined) q.set('include_inferred', String(params.include_inferred));
    if (params?.include_removed !== undefined) q.set('include_removed', String(params.include_removed));
    if (params?.module) q.set('module', params.module);
    const qs = q.toString() ? `?${q.toString()}` : '';
    const res = await fetch(`${API_BASE}/workspaces/${workspaceId}/dependencies${qs}`);
    if (!res.ok) throw new Error(await parseErrorMessage(res, 'Failed to load dependencies'));
    return res.json();
  },

  async extractDependencies(workspaceId: string): Promise<DependenciesOverviewResponse> {
    const res = await fetch(`${API_BASE}/workspaces/${workspaceId}/dependencies/extract`, { method: 'POST' });
    if (!res.ok) throw new Error(await parseErrorMessage(res, 'Dependency extraction failed'));
    return res.json();
  },

  async reviewDependency(
    workspaceId: string,
    edgeId: string,
    payload: { action: 'confirm' | 'correct' | 'remove' | 'restore'; dependency_type?: string; swap_direction?: boolean; rationale?: string; reason?: string }
  ): Promise<any> {
    const res = await fetch(`${API_BASE}/workspaces/${workspaceId}/dependencies/${edgeId}/review`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    if (!res.ok) throw new Error(await parseErrorMessage(res, 'Dependency review failed'));
    return res.json();
  },

  async getMilestonesDetailed(
    workspaceId: string,
    params?: { as_of_date?: string; status?: string }
  ): Promise<MilestoneDetailItem[]> {
    const q = new URLSearchParams();
    if (params?.as_of_date) q.set('as_of_date', params.as_of_date);
    if (params?.status) q.set('status', params.status);
    const qs = q.toString() ? `?${q.toString()}` : '';
    const res = await fetch(`${API_BASE}/workspaces/${workspaceId}/milestones${qs}`);
    if (!res.ok) throw new Error(await parseErrorMessage(res, 'Failed to load milestones'));
    return res.json();
  },

  async correctMilestone(
    workspaceId: string,
    milestoneId: string,
    payload: { status_value: string; target_date_iso?: string | null; actual_date_iso?: string | null; expected_deliverables?: string | null; reason?: string }
  ): Promise<MilestoneDetailItem> {
    const res = await fetch(`${API_BASE}/workspaces/${workspaceId}/milestones/${milestoneId}/correct`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    if (!res.ok) throw new Error(await parseErrorMessage(res, 'Milestone correction failed'));
    return res.json();
  },

  async getWorkload(
    workspaceId: string,
    params?: { start_date?: string; end_date?: string; owner?: string; status?: string; module?: string }
  ): Promise<WorkloadAnalysisResponse> {
    const q = new URLSearchParams();
    if (params?.start_date) q.set('start_date', params.start_date);
    if (params?.end_date) q.set('end_date', params.end_date);
    if (params?.owner) q.set('owner', params.owner);
    if (params?.status) q.set('status', params.status);
    if (params?.module) q.set('module', params.module);
    const qs = q.toString() ? `?${q.toString()}` : '';
    const res = await fetch(`${API_BASE}/workspaces/${workspaceId}/workload${qs}`);
    if (!res.ok) throw new Error(await parseErrorMessage(res, 'Failed to load workload analysis'));
    return res.json();
  },

  // Phase 12 — Proactive Signals, Knowledge Gaps & Project Pulse
  async getSignals(
    workspaceId: string,
    params?: { status?: string; severity?: string; signal_type?: string; include_resolved?: boolean; include_dismissed?: boolean }
  ): Promise<SignalsListResponse> {
    const q = new URLSearchParams();
    if (params?.status) q.set('status', params.status);
    if (params?.severity) q.set('severity', params.severity);
    if (params?.signal_type) q.set('signal_type', params.signal_type);
    if (params?.include_resolved) q.set('include_resolved', 'true');
    if (params?.include_dismissed) q.set('include_dismissed', 'true');
    const qs = q.toString() ? `?${q.toString()}` : '';
    const res = await fetch(`${API_BASE}/workspaces/${workspaceId}/signals${qs}`);
    if (!res.ok) throw new Error(await parseErrorMessage(res, 'Failed to load risk signals'));
    return res.json();
  },

  async recomputeSignals(workspaceId: string): Promise<SignalsListResponse> {
    const res = await fetch(`${API_BASE}/workspaces/${workspaceId}/signals/recompute`, { method: 'POST' });
    if (!res.ok) throw new Error(await parseErrorMessage(res, 'Signal recomputation failed'));
    return res.json();
  },

  async getSignalDetail(workspaceId: string, signalId: string): Promise<ProactiveSignalItem> {
    const res = await fetch(`${API_BASE}/workspaces/${workspaceId}/signals/${signalId}`);
    if (!res.ok) throw new Error(await parseErrorMessage(res, 'Failed to load signal detail'));
    return res.json();
  },

  async updateSignalStatus(
    workspaceId: string,
    signalId: string,
    payload: { action: 'acknowledge' | 'dismiss' | 'snooze' | 'resolve' | 'reopen'; note?: string; snoozed_until?: string }
  ): Promise<ProactiveSignalItem> {
    const res = await fetch(`${API_BASE}/workspaces/${workspaceId}/signals/${signalId}/status`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    if (!res.ok) throw new Error(await parseErrorMessage(res, 'Signal status update failed'));
    return res.json();
  },

  async getProjectPulse(workspaceId: string, days: number = 7): Promise<ProjectPulseResponse> {
    const res = await fetch(`${API_BASE}/workspaces/${workspaceId}/pulse?days=${days}`);
    if (!res.ok) throw new Error(await parseErrorMessage(res, 'Failed to load project pulse'));
    return res.json();
  },

  async updateStaleThreshold(workspaceId: string, days: number | null): Promise<any> {
    const res = await fetch(`${API_BASE}/workspaces/${workspaceId}/settings`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ stale_source_threshold_days: days ?? 0 }),
    });
    if (!res.ok) throw new Error(await parseErrorMessage(res, 'Failed to update settings'));
    return res.json();
  },

  // Phase 13 — Smart Replies, Meeting Preparation & Onboarding
  async createReplyDraft(
    workspaceId: string,
    payload: {
      target_type?: 'message' | 'thread' | 'answer' | 'custom';
      target_id?: string | null;
      target_text?: string | null;
      intent?: string;
      tone?: string;
      length_pref?: 'short' | 'medium' | 'detailed';
      language?: 'auto' | 'en' | 'hinglish';
    }
  ): Promise<ReplyDraftItem> {
    const res = await fetch(`${API_BASE}/workspaces/${workspaceId}/reply-drafts`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    if (!res.ok) throw new Error(await parseErrorMessage(res, 'Failed to generate reply draft'));
    return res.json();
  },

  async listReplyDrafts(workspaceId: string): Promise<ReplyDraftItem[]> {
    const res = await fetch(`${API_BASE}/workspaces/${workspaceId}/reply-drafts`);
    if (!res.ok) throw new Error(await parseErrorMessage(res, 'Failed to load reply drafts'));
    return res.json();
  },

  async updateReplyDraft(workspaceId: string, draftId: string, editedText: string): Promise<ReplyDraftItem> {
    const res = await fetch(`${API_BASE}/workspaces/${workspaceId}/reply-drafts/${draftId}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ edited_text: editedText }),
    });
    if (!res.ok) throw new Error(await parseErrorMessage(res, 'Failed to save draft edits'));
    return res.json();
  },

  async transformReplyDraft(
    workspaceId: string,
    draftId: string,
    action: 'shorten' | 'clearer' | 'change_tone' | 'regenerate',
    tone?: string
  ): Promise<ReplyDraftItem> {
    const res = await fetch(`${API_BASE}/workspaces/${workspaceId}/reply-drafts/${draftId}/transform`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ action, tone }),
    });
    if (!res.ok) throw new Error(await parseErrorMessage(res, 'Failed to transform reply draft'));
    return res.json();
  },

  async markReplyDraftCopied(workspaceId: string, draftId: string): Promise<ReplyDraftItem> {
    const res = await fetch(`${API_BASE}/workspaces/${workspaceId}/reply-drafts/${draftId}/copy`, {
      method: 'POST',
    });
    if (!res.ok) throw new Error(await parseErrorMessage(res, 'Failed to record copy'));
    return res.json();
  },

  async createMeetingAgenda(
    workspaceId: string,
    payload: {
      title?: string;
      meeting_datetime?: string;
      topics?: string[];
      participants?: string[];
      start_date?: string;
      end_date?: string;
      parent_report_id?: string;
    }
  ): Promise<GeneratedReportItem> {
    const res = await fetch(`${API_BASE}/workspaces/${workspaceId}/meeting-agenda`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    if (!res.ok) throw new Error(await parseErrorMessage(res, 'Failed to generate meeting agenda'));
    return res.json();
  },

  async createOnboardingBrief(
    workspaceId: string,
    payload: { role: string; cutoff_date?: string; parent_report_id?: string }
  ): Promise<GeneratedReportItem> {
    const res = await fetch(`${API_BASE}/workspaces/${workspaceId}/onboarding-brief`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    if (!res.ok) throw new Error(await parseErrorMessage(res, 'Failed to generate onboarding brief'));
    return res.json();
  },

  async listReports(workspaceId: string, reportType?: string): Promise<GeneratedReportItem[]> {
    const qs = reportType ? `?report_type=${encodeURIComponent(reportType)}` : '';
    const res = await fetch(`${API_BASE}/workspaces/${workspaceId}/reports${qs}`);
    if (!res.ok) throw new Error(await parseErrorMessage(res, 'Failed to load reports'));
    return res.json();
  },

  async updateReport(workspaceId: string, reportId: string, editedMarkdown: string, title?: string): Promise<GeneratedReportItem> {
    const res = await fetch(`${API_BASE}/workspaces/${workspaceId}/reports/${reportId}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ edited_markdown: editedMarkdown, title }),
    });
    if (!res.ok) throw new Error(await parseErrorMessage(res, 'Failed to update report'));
    return res.json();
  },

  getReportExportUrl(workspaceId: string, reportId: string, format: 'md' | 'pdf' | 'csv' = 'md'): string {
    return `${API_BASE}/workspaces/${workspaceId}/reports/${reportId}/export?format=${format}`;
  },

  async generateReport(
    workspaceId: string,
    payload: {
      report_type: string;
      title?: string;
      start_date?: string;
      end_date?: string;
      cutoff_date?: string;
      role?: string;
      period_days?: number;
    }
  ): Promise<GeneratedReportItem> {
    const res = await fetch(`${API_BASE}/workspaces/${workspaceId}/reports/generate`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    if (!res.ok) throw new Error(await parseErrorMessage(res, 'Failed to generate report'));
    return res.json();
  },

  async regenerateReport(workspaceId: string, reportId: string): Promise<GeneratedReportItem> {
    const res = await fetch(`${API_BASE}/workspaces/${workspaceId}/reports/${reportId}/regenerate`, {
      method: 'POST',
    });
    if (!res.ok) throw new Error(await parseErrorMessage(res, 'Failed to regenerate report'));
    return res.json();
  },

  async archiveReport(workspaceId: string, reportId: string): Promise<any> {
    const res = await fetch(`${API_BASE}/workspaces/${workspaceId}/reports/${reportId}/archive`, {
      method: 'POST',
    });
    if (!res.ok) throw new Error(await parseErrorMessage(res, 'Failed to archive report'));
    return res.json();
  },

  async deleteReport(workspaceId: string, reportId: string): Promise<void> {
    const res = await fetch(`${API_BASE}/workspaces/${workspaceId}/reports/${reportId}`, {
      method: 'DELETE',
    });
    if (!res.ok) throw new Error(await parseErrorMessage(res, 'Failed to delete report'));
  },

  // Phase 15 — Central Action Registry & System Diagnostics
  async listActions(workspaceId: string): Promise<{ items: ActionDefinition[] }> {
    const res = await fetch(`${API_BASE}/workspaces/${workspaceId}/actions`);
    if (!res.ok) throw new Error(await parseErrorMessage(res, 'Failed to load workspace actions'));
    return res.json();
  },

  async executeAction(
    workspaceId: string,
    actionId: string,
    params: Record<string, any> = {}
  ): Promise<ActionExecuteResponse> {
    const res = await fetch(`${API_BASE}/workspaces/${workspaceId}/actions/execute`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ action_id: actionId, params }),
    });
    if (!res.ok) throw new Error(await parseErrorMessage(res, 'Action execution failed'));
    return res.json();
  },

  async getFeatureDiagnostics(): Promise<FeatureDiagnosticsResponse> {
    const res = await fetch(`${API_BASE}/health/features`);
    if (!res.ok) throw new Error(await parseErrorMessage(res, 'Failed to load feature registry'));
    return res.json();
  },
};

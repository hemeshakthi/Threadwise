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
    offset: number = 0
  ): Promise<{ total: number; blocks: any[] }> {
    const res = await fetch(
      `${API_BASE}/workspaces/${workspaceId}/sources/${sourceId}/blocks?limit=${limit}&offset=${offset}`
    );
    if (!res.ok) throw new Error(await parseErrorMessage(res, 'Failed to fetch document blocks'));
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
    if (params?.search) q.set('search', params.search);
    if (params?.limit !== undefined) q.set('limit', String(params.limit));
    if (params?.offset !== undefined) q.set('offset', String(params.offset));
    const qs = q.toString() ? `?${q.toString()}` : '';
    const res = await fetch(`${API_BASE}/workspaces/${workspaceId}/timeline${qs}`);
    if (!res.ok) throw new Error(await parseErrorMessage(res, 'Failed to load timeline'));
    return res.json();
  },

  async resolveEvidence(workspaceId: string, evidenceId: string): Promise<ResolvedCitation> {
    const res = await fetch(`${API_BASE}/workspaces/${workspaceId}/evidence/${evidenceId}`);
    if (!res.ok) throw new Error(await parseErrorMessage(res, 'Failed to load evidence citation'));
    return res.json();
  },
};

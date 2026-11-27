import {
  Workspace,
  Source,
  IngestionReport,
  ChatMessage,
  AskResponse,
  SessionSummary,
  SessionDetail,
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
};

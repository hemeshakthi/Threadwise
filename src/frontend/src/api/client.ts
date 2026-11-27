import { Workspace, Source, IngestionReport, ChatMessage } from '../types';

const API_BASE = '/api';

export const api = {
  // Workspaces
  async listWorkspaces(): Promise<Workspace[]> {
    const res = await fetch(`${API_BASE}/workspaces`);
    if (!res.ok) throw new Error('Failed to fetch workspaces');
    return res.json();
  },

  async createWorkspace(name: string, description?: string): Promise<Workspace> {
    const res = await fetch(`${API_BASE}/workspaces`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ name, description }),
    });
    if (!res.ok) throw new Error('Failed to create workspace');
    return res.json();
  },

  async deleteWorkspace(id: string): Promise<void> {
    const res = await fetch(`${API_BASE}/workspaces/${id}`, { method: 'DELETE' });
    if (!res.ok) throw new Error('Failed to delete workspace');
  },

  // Sources
  async listSources(workspaceId: string): Promise<Source[]> {
    const res = await fetch(`${API_BASE}/workspaces/${workspaceId}/sources`);
    if (!res.ok) throw new Error('Failed to fetch sources');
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
      const err = await res.json().catch(() => ({ detail: 'Upload failed' }));
      throw new Error(err.detail || 'Upload failed');
    }
    return res.json();
  },

  async deleteSource(workspaceId: string, sourceId: string): Promise<void> {
    const res = await fetch(`${API_BASE}/workspaces/${workspaceId}/sources/${sourceId}`, {
      method: 'DELETE',
    });
    if (!res.ok) throw new Error('Failed to delete source');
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
    if (!res.ok) throw new Error('Failed to fetch messages');
    return res.json();
  },
};

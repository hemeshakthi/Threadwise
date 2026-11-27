export interface Workspace {
  id: string;
  name: string;
  description: string | null;
  created_at: string;
  updated_at: string;
  source_count: number;
  message_count: number;
}

export interface Source {
  id: string;
  workspace_id: string;
  filename: string;
  file_type: string;
  mime_type: string;
  file_size: number;
  content_hash: string;
  version: number;
  status: 'queued' | 'processing' | 'completed' | 'partially_processed' | 'failed';
  error_message: string | null;
  warning_count: number;
  created_at: string;
  updated_at: string;
  record_count: number;
}

export interface IngestionReport {
  source_id: string;
  filename: string;
  file_type: string;
  status: string;
  total_messages: number;
  total_blocks: number;
  participants: string[];
  date_range_start: string | null;
  date_range_end: string | null;
  warnings: string[];
  is_duplicate: boolean;
}

export interface ChatMessage {
  id: string;
  line_start: number;
  line_end: number;
  raw_timestamp: string;
  parsed_timestamp: string | null;
  sender: string | null;
  content: string;
  message_type: string;
  is_system: boolean;
  is_media: boolean;
  is_deleted: boolean;
  is_edited: boolean;
}

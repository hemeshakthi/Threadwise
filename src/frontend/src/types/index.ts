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

export interface ResolvedCitation {
  evidence_id: string;
  workspace_id: string;
  source_id: string;
  source_filename: string;
  source_version: number;
  file_type: string;
  target_type: 'message' | 'document_block';
  exact_excerpt: string;
  recorded_at: string;
  message_id: string | null;
  sender: string | null;
  raw_timestamp: string | null;
  occurred_at: string | null;
  line_start: number | null;
  line_end: number | null;
  is_edited: boolean;
  is_deleted: boolean;
  is_media: boolean;
  block_id: string | null;
  block_type: string | null;
  page_number: number | null;
  slide_number: number | null;
  sheet_name: string | null;
  cell_range: string | null;
  heading: string | null;
}

export interface AnswerClaim {
  claim_text: string;
  evidence_ids: string[];
  epistemic_status: string;
}

export interface AskResponse {
  session_id: string;
  turn_id: string;
  answer_id: string;
  question: string;
  resolved_question: string;
  answer_text: string;
  result_status: 'SUPPORTED' | 'PARTIAL' | 'NOT_FOUND';
  language: string;
  confidence: number;
  route_used: string[];
  claims: AnswerClaim[];
  citations: ResolvedCitation[];
  missing_information: string[];
  related_context: ResolvedCitation[];
  clarification_needed: boolean;
  created_at: string;
}

export interface SessionSummary {
  id: string;
  workspace_id: string;
  title: string | null;
  turn_count: number;
  created_at: string;
  updated_at: string;
}

export interface TurnWithAnswer {
  turn_id: string;
  question: string;
  answer: AskResponse | null;
  created_at: string;
}

export interface SessionDetail {
  id: string;
  workspace_id: string;
  title: string | null;
  turns: TurnWithAnswer[];
  created_at: string;
  updated_at: string;
}

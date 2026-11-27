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
  current_version_id?: string | null;
  status: 'queued' | 'processing' | 'completed' | 'partially_processed' | 'failed';
  interpretation_status?: string;
  version_order_ambiguous?: boolean;
  error_message: string | null;
  warning_count: number;
  created_at: string;
  updated_at: string;
  record_count: number;
}

export interface IngestionReport {
  source_id: string;
  source_version_id?: string | null;
  version_number?: number;
  filename: string;
  file_type: string;
  status: string;
  interpretation_status?: string;
  version_order_ambiguous?: boolean;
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

export interface TaskProjection {
  id: string;
  workspace_id: string;
  title: string;
  normalized_title: string;
  current_owner_name: string | null;
  current_status: string;
  commitment_date: string | null;
  blocker_summary: string | null;
  has_conflict: boolean;
  conflict_notes: string | null;
  is_user_confirmed: boolean;
  occurred_at: string;
  evidence_ids: string[];
}

export interface DecisionProjection {
  id: string;
  workspace_id: string;
  topic: string;
  normalized_topic: string;
  current_decision_text: string;
  current_status: string;
  proposed_by: string | null;
  confirmed_by: string | null;
  superseded_by_decision_id: string | null;
  has_conflict: boolean;
  is_user_confirmed: boolean;
  occurred_at: string;
  evidence_ids: string[];
}

export interface OwnerSummary {
  owner_name: string;
  assigned_tasks: TaskProjection[];
  completed_count: number;
  in_progress_count: number;
  unconfirmed_count: number;
  blocked_count: number;
}

export interface UnresolvedSummary {
  workspace_id: string;
  unassigned_tasks: TaskProjection[];
  proposed_tasks: TaskProjection[];
  unconfirmed_completions: TaskProjection[];
  conflicting_tasks: TaskProjection[];
  unresolved_decisions: DecisionProjection[];
  unresolved_extraction_notes: string[];
}

export interface MilestoneItem {
  id: string;
  title: string;
  target_date_raw: string | null;
  target_date_iso: string | null;
  status: string;
  occurred_at: string;
  evidence_id: string;
  citation: ResolvedCitation | null;
}

export interface RecentChangeItem {
  kind: 'task' | 'decision';
  label: string;
  actor: string | null;
  status: string;
  occurred_at: string;
  evidence_id: string;
  citation: ResolvedCitation | null;
}

export interface WorkspaceOverview {
  workspace_id: string;
  counts: {
    total_tasks: number;
    confirmed_completed: number;
    completion_unconfirmed: number;
    in_progress: number;
    blocked: number;
    unassigned: number;
    conflicting: number;
    confirmed_decisions: number;
    superseded_decisions: number;
  };
  confirmed_decisions: DecisionProjection[];
  superseded_decisions: DecisionProjection[];
  tasks: TaskProjection[];
  owners: OwnerSummary[];
  unresolved: UnresolvedSummary;
  milestones: MilestoneItem[];
  recent_events: RecentChangeItem[];
  sources: Source[];
}

export interface TaskHistoryEntry {
  event: {
    id: string;
    task_id: string;
    event_type: string;
    actor_name: string | null;
    previous_value: string | null;
    new_value: string | null;
    evidence_id: string;
    occurred_at: string;
    confidence: number;
    extraction_run_id: string | null;
  };
  citation: ResolvedCitation | null;
}

export interface DecisionHistoryEntry {
  event: {
    id: string;
    decision_id: string;
    event_type: string;
    actor_name: string | null;
    previous_value: string | null;
    new_value: string | null;
    evidence_id: string;
    occurred_at: string;
    confidence: number;
    extraction_run_id: string | null;
  };
  citation: ResolvedCitation | null;
}

export interface TimelineMessage {
  id: string;
  source_id: string;
  source_filename: string;
  line_start: number;
  line_end: number;
  raw_timestamp: string;
  occurred_at: string | null;
  sender: string | null;
  content: string;
  language?: string;
  message_type: string;
  reply_to?: string | null;
  is_system: boolean;
  is_media: boolean;
  is_edited: boolean;
  metadata_json?: string | null;
}

export interface TimelineResponse {
  total: number;
  limit: number;
  offset: number;
  participants: string[];
  items: TimelineMessage[];
}

export interface TimeTravelTaskItem {
  task_id: string;
  title: string;
  owner_name: string | null;
  status: string;
  due_date: string | null;
  occurred_at: string;
}

export interface TimeTravelDecisionItem {
  decision_id: string;
  topic: string;
  decision_text: string;
  status: string;
  proposed_by: string | null;
  superseded_by: string | null;
  occurred_at: string;
}

export interface TimeTravelStateResponse {
  workspace_id: string;
  as_of: string;
  cutoff_iso: string;
  tasks: TimeTravelTaskItem[];
  decisions: TimeTravelDecisionItem[];
  task_events_replayed: number;
  decision_events_replayed: number;
}

export interface DateComparisonResponse {
  workspace_id: string;
  date_a: string;
  date_b: string;
  state_a: TimeTravelStateResponse;
  state_b: TimeTravelStateResponse;
  tasks_added: TimeTravelTaskItem[];
  tasks_changed: Array<{
    task_id: string;
    title: string;
    changes: string[];
    before: TimeTravelTaskItem;
    after: TimeTravelTaskItem;
  }>;
  decisions_added: TimeTravelDecisionItem[];
  decisions_changed: Array<{
    decision_id: string;
    topic: string;
    before_status: string;
    after_status: string;
    before_text: string;
    after_text: string;
  }>;
  chronological_events: Array<{
    kind: string;
    event_type: string;
    label: string;
    actor: string | null;
    new_value: string | null;
    occurred_at: string;
    evidence_id: string;
  }>;
}

export interface ReactionsSummaryResponse {
  workspace_id: string;
  reactions_present: boolean;
  message: string;
  items: Array<{
    id: string;
    reacting_user: string;
    emoji: string;
    target_excerpt: string | null;
    occurred_at: string | null;
    source_filename: string;
  }>;
}

export interface ThreadMessageMember {
  role: string;
  edge_type: string;
  confidence: number;
  reason: string | null;
  message_id: string;
  source_id: string;
  source_filename: string;
  line_start: number;
  line_end: number;
  raw_timestamp: string;
  occurred_at: string | null;
  sender: string | null;
  content: string;
  language?: string;
}

export interface DiscussionThread {
  id: string;
  workspace_id: string;
  title: string;
  relationship_type: 'explicit_reply' | 'quoted_reference' | 'inferred_topic_cluster';
  grouping_method: string;
  confidence: number;
  evidence_reason: string;
  start_at: string | null;
  end_at: string | null;
  participants: string[];
  key_changes: string[];
  user_status: 'active' | 'ignored' | 'confirmed';
  messages: ThreadMessageMember[];
}

export interface TranslateResponse {
  original_text: string;
  translated_text: string;
  detected_language: string;
  target_language: string;
  method: string;
  preserved_original: boolean;
}

export interface GraphEntityItem {
  id: string;
  workspace_id: string;
  canonical_name: string;
  entity_type: string;
  aliases_json: string;
  extraction_method: string;
  confidence: number;
  validation_state: string;
  status_label: string;
  description: string | null;
  is_user_confirmed: number;
  occurred_at: string | null;
}

export interface GraphRelationItem {
  id: string;
  subject_entity_id: string;
  subject_name: string;
  subject_type: string;
  predicate: string;
  object_entity_id: string;
  object_name: string;
  object_type: string;
  validation_state: string;
  confidence: number;
  rationale: string | null;
  evidence_id: string;
  occurred_at: string;
  citation?: ResolvedCitation | null;
}

export interface GraphOverviewResponse {
  workspace_id: string;
  entities: GraphEntityItem[];
  relations: GraphRelationItem[];
  merge_candidates: Array<{
    entity_a: { id: string; name: string };
    entity_b: { id: string; name: string };
    reason: string;
  }>;
  counts: {
    total_entities: number;
    total_relations: number;
    confirmed_entities: number;
    proposed_or_inferred_entities: number;
    technologies_confirmed: number;
    technologies_proposed: number;
  };
}

export interface GraphTraversalResponse {
  workspace_id: string;
  root: GraphEntityItem;
  max_depth_applied: number;
  nodes: GraphEntityItem[];
  edges: GraphRelationItem[];
  mentions: ResolvedCitation[];
}

export interface MergedEntityEntry {
  id: string;
  canonical_name: string;
  entity_type: string;
  merged_into_entity_id: string;
  parent_name: string;
}

export interface SourceVersion {
  id: string;
  source_id: string;
  workspace_id: string;
  version_number: number;
  content_hash: string;
  file_size: number;
  storage_path: string;
  parser_version: string;
  status: string;
  is_authoritative: boolean;
  version_order_ambiguous: boolean;
  confirmed_by_user: boolean;
  version_note: string | null;
  error_message: string | null;
  warning_count: number;
  recorded_at: string;
}

export interface DocumentBlockItem {
  id: string;
  source_id: string;
  source_version_id: string | null;
  block_type: string;
  page_number: number | null;
  slide_number: number | null;
  sheet_name: string | null;
  cell_range: string | null;
  heading: string | null;
  content: string;
  metadata_json: string | null;
  recorded_at: string;
}

export interface DocumentSearchHit {
  block_id: string;
  source_id: string;
  filename: string;
  file_type: string;
  version_number: number;
  page_number: number | null;
  slide_number: number | null;
  sheet_name: string | null;
  cell_range: string | null;
  heading: string | null;
  content: string;
  location: string;
  evidence_id: string;
  citation: ResolvedCitation | null;
}

export interface VersionComparisonResponse {
  workspace_id: string;
  source_a: {
    source_id: string;
    filename: string;
    version_id: string;
    version_number: number;
    content_hash: string;
    is_authoritative: boolean;
  };
  source_b: {
    source_id: string;
    filename: string;
    version_id: string;
    version_number: number;
    content_hash: string;
    is_authoritative: boolean;
  };
  identical_content: boolean;
  ambiguous_version_warning: string | null;
  summary: {
    added_count: number;
    removed_count: number;
    changed_count: number;
    textual_change_count: number;
    semantic_inferred_change_count: number;
  };
  added: Array<{ section_key: string; location: string; new_content: string; change_kind: string }>;
  removed: Array<{ section_key: string; location: string; old_content: string; change_kind: string }>;
  changed: Array<{
    section_key: string;
    location_a: string;
    location_b: string;
    old_content: string;
    new_content: string;
    diff_lines: string[];
    change_kind: 'textual' | 'semantic_inferred';
    semantic_signals: string[];
  }>;
}

// Phase 11 — Dependencies, Milestones & Team Responsibility / Workload
export interface DependencyEdgeItem {
  id: string;
  workspace_id: string;
  from_task_id: string;
  to_task_id: string;
  upstream_task_id: string;
  downstream_task_id: string;
  from_task_title: string;
  from_task_status: string;
  from_task_owner: string | null;
  from_module: string | null;
  to_task_title: string;
  to_task_status: string;
  to_task_owner: string | null;
  to_module: string | null;
  dependency_type: string;
  rationale: string | null;
  occurred_at: string;
  confidence: number;
  validation_state: string;
  is_inferred: boolean;
  is_user_confirmed: boolean;
  is_removed: boolean;
  removed_reason?: string | null;
  module_name?: string | null;
  evidence_id: string;
  citation: ResolvedCitation | null;
}

export interface DependencyChainNode {
  task_id: string;
  title: string;
  current_status: string;
  owner_name: string | null;
  depth: number;
  edge_id: string;
  dependency_type: string;
  is_inferred: boolean;
  evidence_id: string;
}

export interface DependencyCycleWarning {
  task_ids: string[];
  task_titles: string[];
  edge_ids: string[];
  message: string;
}

export interface DependenciesOverviewResponse {
  workspace_id: string;
  edges: DependencyEdgeItem[];
  tasks: Array<{
    id: string;
    title: string;
    current_status: string;
    current_owner_name: string | null;
    module_name?: string | null;
  }>;
  cycles: DependencyCycleWarning[];
  has_cycles: boolean;
  chains: Record<string, {
    task_id: string;
    task_title: string;
    upstream_blockers: DependencyChainNode[];
    downstream_affected: DependencyChainNode[];
  }>;
  counts: {
    total_active_edges: number;
    explicit_edges: number;
    inferred_edges: number;
    user_confirmed_edges: number;
    cycle_count: number;
  };
  empty_state_note: string | null;
}

export interface MilestoneHistoryEvent {
  id: string;
  event_type: string;
  title: string;
  target_date_raw: string | null;
  target_date_iso: string | null;
  actual_date_iso: string | null;
  expected_deliverables: string | null;
  status_value: string;
  note: string | null;
  actor: string | null;
  occurred_at: string;
  evidence_id: string;
  citation: ResolvedCitation | null;
}

export interface MilestoneDetailItem {
  id: string;
  workspace_id: string;
  title: string;
  milestone_key: string | null;
  target_date_raw: string | null;
  target_date_iso: string | null;
  actual_date_iso: string | null;
  expected_deliverables: string | null;
  status: string;
  raw_status: string;
  effective_status: string;
  target_date_passed: boolean;
  status_note: string | null;
  occurred_at: string;
  is_user_confirmed: boolean;
  evidence_id: string;
  citation: ResolvedCitation | null;
  history: MilestoneHistoryEvent[];
}

export interface WorkloadOwnerRow {
  owner_name: string;
  is_unassigned_bucket: boolean;
  total_tasks: number;
  open_tasks_count: number;
  assigned_count: number;
  in_progress_count: number;
  blocked_count: number;
  completed_count: number;
  completion_unconfirmed_count: number;
  proposed_count: number;
  conflicting_count: number;
  effort_summary: string;
  tasks: Array<TaskProjection & { module_name: string; effort_label: string; has_upstream_blocker: boolean }>;
}

export interface WorkloadAnalysisResponse {
  workspace_id: string;
  owners_distribution: WorkloadOwnerRow[];
  most_open_tasks_owner: WorkloadOwnerRow | null;
  unassigned_tasks: Array<TaskProjection & { module_name: string; effort_label: string; has_upstream_blocker: boolean }>;
  conflicting_tasks: Array<TaskProjection & { module_name: string; effort_label: string; has_upstream_blocker: boolean }>;
  blocked_tasks: Array<TaskProjection & { module_name: string; effort_label: string; has_upstream_blocker: boolean }>;
  filters_available: {
    owners: string[];
    modules: string[];
  };
  totals: {
    total_tasks: number;
    explicitly_assigned_open: number;
    unassigned: number;
    conflicting: number;
    blocked: number;
  };
  methodology_note: string;
}

// Phase 13 — Smart Replies, Meeting Preparation & New Member Onboarding
export interface ReplyDraftItem {
  id: string;
  workspace_id: string;
  run_id: string;
  run_status: string;
  target_type: 'message' | 'thread' | 'answer' | 'custom';
  target_id: string | null;
  target_excerpt: string;
  intent: string;
  tone: string;
  length_pref: string;
  language: string;
  draft_text: string;
  edited_text: string;
  version: number;
  parent_draft_id: string | null;
  source_ids: string[];
  evidence_ids: string[];
  citations: ResolvedCitation[];
  claims_review: Array<{ claim_text: string; evidence_ids: string[]; epistemic_status: string }>;
  uncertain_points: string[];
  contradictions: string[];
  insufficient_context: boolean;
  is_copied: boolean;
  copied_at: string | null;
  is_sent: boolean;
  provider_notice: string | null;
  created_at: string;
  updated_at: string;
}

export interface GeneratedReportItem {
  id: string;
  workspace_id: string;
  run_id: string | null;
  run_status: string;
  report_type: 'meeting_agenda' | 'onboarding_brief' | string;
  title: string;
  content_markdown: string;
  edited_markdown: string;
  version: number;
  parent_report_id: string | null;
  inputs_snapshot: Record<string, any>;
  sections: Array<{
    key: string;
    title: string;
    epistemic_status: string;
    items: Array<{ label: string; suggested_question?: string; evidence_ids: string[]; epistemic_status: string }>;
    evidence_ids: string[];
  }>;
  evidence_ids: string[];
  citations: ResolvedCitation[];
  provider_notice: string | null;
  created_at: string;
  updated_at: string;
}

// Phase 12 — Proactive Risks, Knowledge Gaps & Project Pulse
export interface ProactiveSignalItem {
  id: string;
  workspace_id: string;
  dedup_key: string;
  signal_type: string;
  severity: 'high' | 'medium' | 'low';
  title: string;
  explanation: string;
  affected_entities: Array<{ kind: string; id: string; label: string }>;
  evidence_ids: string[];
  citations: ResolvedCitation[];
  detection_method: string;
  scope_reviewed: string;
  detected_at: string;
  updated_at: string;
  source_freshness: string | null;
  status: 'new' | 'acknowledged' | 'dismissed' | 'snoozed' | 'resolved';
  snoozed_until: string | null;
  owner_name: string | null;
  recommended_next_action: string;
  resolved_at: string | null;
  resolution_note: string | null;
  history?: Array<{
    id: string;
    event_type: string;
    previous_status: string | null;
    new_status: string;
    actor: string;
    note: string | null;
    recorded_at: string;
  }>;
}

export interface SignalsListResponse {
  workspace_id: string;
  items: ProactiveSignalItem[];
  counts: {
    total_returned: number;
    active_high: number;
    active_medium: number;
    active_low: number;
    by_status: Record<string, number>;
  };
  methodology_note: string;
}

// Phase 13 — Smart Replies, Meeting Preparation & New Member Onboarding
export interface ReplyDraftItem {
  id: string;
  workspace_id: string;
  run_id: string;
  run_status: string;
  target_type: 'message' | 'thread' | 'answer' | 'custom';
  target_id: string | null;
  target_excerpt: string;
  intent: string;
  tone: string;
  length_pref: string;
  language: string;
  draft_text: string;
  edited_text: string;
  version: number;
  parent_draft_id: string | null;
  source_ids: string[];
  evidence_ids: string[];
  citations: ResolvedCitation[];
  claims_review: Array<{ claim_text: string; evidence_ids: string[]; epistemic_status: string }>;
  uncertain_points: string[];
  contradictions: string[];
  insufficient_context: boolean;
  is_copied: boolean;
  copied_at: string | null;
  is_sent: boolean;
  provider_notice: string | null;
  created_at: string;
  updated_at: string;
}

export interface GeneratedReportItem {
  id: string;
  workspace_id: string;
  run_id: string | null;
  run_status: string;
  report_type: 'meeting_agenda' | 'onboarding_brief' | string;
  title: string;
  content_markdown: string;
  edited_markdown: string;
  version: number;
  parent_report_id: string | null;
  inputs_snapshot: Record<string, any>;
  sections: Array<{
    key: string;
    title: string;
    epistemic_status: string;
    items: Array<{ label: string; suggested_question?: string; evidence_ids: string[]; epistemic_status: string }>;
    evidence_ids: string[];
  }>;
  evidence_ids: string[];
  citations: ResolvedCitation[];
  provider_notice: string | null;
  created_at: string;
  updated_at: string;
}

export interface ProjectPulseResponse {
  workspace_id: string;
  period: { start_iso: string; end_iso: string; days: number };
  newly_changed_items: Array<{
    kind: string;
    label: string;
    actor: string | null;
    status: string;
    occurred_at: string;
    evidence_id: string;
    citation: ResolvedCitation | null;
  }>;
  recent_sources: Array<{ id: string; filename: string; version: number; updated_at: string; record_count: number }>;
  open_work: {
    total_open: number;
    unassigned: number;
    blocked: number;
    items: Array<{ id: string; title: string; owner_name: string | null; status: string }>;
  };
  milestones_summary: {
    confirmed_completed: Array<{ id: string; title: string; actual_date_iso: string | null }>;
    active_or_upcoming: Array<{ id: string; title: string; target_date_iso: string | null; status: string }>;
    completion_unconfirmed_count: number;
  };
  active_signals: {
    counts: SignalsListResponse['counts'];
    items: ProactiveSignalItem[];
  };
  methodology_note: string;
}

// Phase 13 — Smart Replies, Meeting Preparation & New Member Onboarding
export interface ReplyDraftItem {
  id: string;
  workspace_id: string;
  run_id: string;
  run_status: string;
  target_type: 'message' | 'thread' | 'answer' | 'custom';
  target_id: string | null;
  target_excerpt: string;
  intent: string;
  tone: string;
  length_pref: string;
  language: string;
  draft_text: string;
  edited_text: string;
  version: number;
  parent_draft_id: string | null;
  source_ids: string[];
  evidence_ids: string[];
  citations: ResolvedCitation[];
  claims_review: Array<{ claim_text: string; evidence_ids: string[]; epistemic_status: string }>;
  uncertain_points: string[];
  contradictions: string[];
  insufficient_context: boolean;
  is_copied: boolean;
  copied_at: string | null;
  is_sent: boolean;
  provider_notice: string | null;
  created_at: string;
  updated_at: string;
}

export interface GeneratedReportItem {
  id: string;
  workspace_id: string;
  run_id: string | null;
  run_status: string;
  report_type: 'meeting_agenda' | 'onboarding_brief' | string;
  title: string;
  content_markdown: string;
  edited_markdown: string;
  version: number;
  parent_report_id: string | null;
  inputs_snapshot: Record<string, any>;
  sections: Array<{
    key: string;
    title: string;
    epistemic_status: string;
    items: Array<{ label: string; suggested_question?: string; evidence_ids: string[]; epistemic_status: string }>;
    evidence_ids: string[];
  }>;
  evidence_ids: string[];
  citations: ResolvedCitation[];
  provider_notice: string | null;
  created_at: string;
  updated_at: string;
}

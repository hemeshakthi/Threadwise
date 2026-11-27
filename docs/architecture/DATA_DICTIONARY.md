# Data Dictionary & Entity-Relationship Architecture

**System:** Project Memory — Team Intelligence Platform  
**Database Engine:** SQLite 3 (WAL mode, Foreign Keys enforced, FTS5 lexical search)  
**Schema Version:** `1.0` (Managed via `src/backend/migrations/runner.py`)

---

## 1. Authoritative Storage vs. Derived Projections

A core architectural invariant of Project Memory is separating **authoritative, immutable source records and event logs** from **derived materialized projections**:

| Table | Classification | Mutability Policy | Purpose |
|---|---|---|---|
| `workspaces` | Authoritative | Mutable metadata | Top-level tenant/project isolation boundary. |
| `workspace_settings` | Authoritative | Mutable configuration | Language, LLM/embedding config, external search toggle. |
| `sources` | Authoritative | Version-pointer mutable | Canonical identity for each uploaded file in a workspace. |
| `source_versions` | **Authoritative** | **Immutable** | Append-only file versions (`content_hash`, `storage_path`, `parser_version`). |
| `messages` | **Authoritative** | **Immutable** | Verbatim parsed chat messages with exact `line_start`/`line_end` and `occurred_at`. |
| `document_blocks` | **Authoritative** | **Immutable** | Verbatim document chunks with page, slide, sheet, cell/section coordinates. |
| `evidence_references` | **Authoritative** | **Immutable** | Foreign-key backed pointers to exact message or block spans. |
| `ingestion_jobs` | Authoritative | Append/status log | Tracks parsing job status, warnings, errors, and counts. |
| `extraction_runs` | Authoritative | Append/status log | Tracks extraction passes (`extraction_method`, `model_version`, `schema_version`). |
| `entities` | Authoritative | Append/merge | Canonical people, technologies, modules, and systems with aliases. |
| `entity_mentions` | **Authoritative** | **Immutable** | Evidence-backed mentions linking `entities` to `evidence_references`. |
| `task_events` | **Authoritative** | **Append-Only** | Chronological history of task assignments, reassignments, progress, and corrections. |
| `decision_events` | **Authoritative** | **Append-Only** | Chronological history of proposals, confirmations, reversals, and corrections. |
| `milestones` | Authoritative | Temporal records | Milestones with planned vs confirmed actual dates and `evidence_id`. |
| `dependency_edges` | Authoritative | Temporal records | Directed task dependency links (`blocks`, `requires`) with `evidence_id`. |
| `graph_relations` | Authoritative | Temporal records | Subject-Predicate-Object knowledge graph edges with `evidence_id`. |
| `query_sessions` / `query_turns` / `answers` / `answer_evidence` | Authoritative | Append-Only | Full conversational Q&A log with claim-level evidence pointers. |
| `user_feedback` | Authoritative | Append-Only | User ratings and textual corrections on answers/citations. |
| `reports` | Authoritative | Append-Only | Exportable generated briefs, agendas, and handovers. |
| `audit_events` | **Authoritative** | **Append-Only** | Immutable audit trail of user overrides and state corrections. |
| `tasks` | **Derived Projection** | **Materialized** | Latest state per task. Rebuildable from `task_events`; protected if `is_user_confirmed=1`. |
| `decisions` | **Derived Projection** | **Materialized** | Latest state per decision. Rebuildable from `decision_events`; protected if `is_user_confirmed=1`. |
| `fts_messages` / `fts_document_blocks` | **Derived Index** | **Rebuildable** | SQLite FTS5 virtual tables for active source versions. |

---

## 2. Entity-Relationship Diagram

```mermaid
erDiagram
    WORKSPACES ||--|| WORKSPACE_SETTINGS : configures
    WORKSPACES ||--o{ SOURCES : owns
    SOURCES ||--o{ SOURCE_VERSIONS : versions
    SOURCE_VERSIONS ||--o{ MESSAGES : contains
    SOURCE_VERSIONS ||--o{ DOCUMENT_BLOCKS : contains

    MESSAGES ||--o{ EVIDENCE_REFERENCES : "cited by"
    DOCUMENT_BLOCKS ||--o{ EVIDENCE_REFERENCES : "cited by"

    WORKSPACES ||--o{ ENTITIES : defines
    ENTITIES ||--o{ ENTITY_MENTIONS : "mentioned in"
    EVIDENCE_REFERENCES ||--o{ ENTITY_MENTIONS : supports

    EVIDENCE_REFERENCES ||--o{ TASK_EVENTS : proves
    TASK_EVENTS }o--|| TASKS : "projects into"
    EVIDENCE_REFERENCES ||--o{ DECISION_EVENTS : proves
    DECISION_EVENTS }o--|| DECISIONS : "projects into"

    TASKS ||--o{ DEPENDENCY_EDGES : "from/to"
    EVIDENCE_REFERENCES ||--o{ DEPENDENCY_EDGES : proves
    EVIDENCE_REFERENCES ||--o{ MILESTONES : proves
    ENTITIES ||--o{ GRAPH_RELATIONS : connects
    EVIDENCE_REFERENCES ||--o{ GRAPH_RELATIONS : proves

    WORKSPACES ||--o{ QUERY_SESSIONS : hosts
    QUERY_SESSIONS ||--o{ QUERY_TURNS : contains
    QUERY_TURNS ||--|| ANSWERS : produces
    ANSWERS ||--o{ ANSWER_EVIDENCE : "grounded by"
    EVIDENCE_REFERENCES ||--o{ ANSWER_EVIDENCE : resolves
    ANSWERS ||--o{ USER_FEEDBACK : receives
    WORKSPACES ||--o{ AUDIT_EVENTS : logs
```

---

## 3. Temporal & Provenance Semantics

Every extracted canonical fact (`task_events`, `decision_events`, `milestones`, `dependency_edges`, `graph_relations`, and projections) separates three distinct time dimensions:

1. **`occurred_at`:** When the original chat message was sent or event actually happened in the real world (ISO 8601).
2. **`recorded_at`:** When Project Memory ingested or extracted the fact into the database (UTC ISO 8601).
3. **`valid_from` / `valid_to`:** The temporal validity window during which a state/fact applied. When a task is reassigned or a decision is reversed, the prior event's `valid_to` is closed at the new event's `occurred_at`, and `superseded_by_event_id` links forward. Active facts have `valid_to IS NULL`.

### User Correction & Overwrite Protection
- Every projection and event includes `extraction_method` (`deterministic_rule`, `llm_structured`, `user_correction`, `hybrid`), `validation_state` (`unverified`, `validated`, `user_confirmed`, `superseded`, `rejected`), and `is_user_confirmed`.
- When a user corrects a task or decision, an `AuditEvent` captures both `previous_state_json` and `new_state_json`, and `is_user_confirmed` is set to `1`.
- Subsequent automated re-extractions append to history if new, but **never overwrite** user-confirmed fields in the `tasks` or `decisions` projections.

---

## 4. Core Table Details & Integrity Constraints

### `evidence_references`
- `id` (PK), `workspace_id` (FK $\rightarrow$ `workspaces`), `source_id` (FK $\rightarrow$ `sources`), `source_version_id` (FK $\rightarrow$ `source_versions`).
- `message_id` (nullable FK $\rightarrow$ `messages` ON DELETE CASCADE), `block_id` (nullable FK $\rightarrow$ `document_blocks` ON DELETE CASCADE).
- **Constraint:** `CHECK ((message_id IS NOT NULL AND block_id IS NULL) OR (message_id IS NULL AND block_id IS NOT NULL))`.
- Ensures an evidence ID cannot exist without pointing to an immutable source message or document block inside the exact same workspace.

### `source_versions`
- `id` (PK), `source_id` (FK $\rightarrow$ `sources`), `workspace_id` (FK $\rightarrow$ `workspaces`), `version_number` (INTEGER), `content_hash` (SHA-256), `storage_path`, `parser_version`, `status`, `recorded_at`.
- **Constraint:** `UNIQUE(source_id, version_number)`.
- Re-uploading an identical `content_hash` in the same workspace is idempotent; uploading changed bytes under the same filename increments `version_number` and preserves all prior version files and messages.

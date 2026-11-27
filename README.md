# Threadwise

**Team Intelligence Platform**

> **Your team's conversations become its collective intelligence.**

Threadwise transforms unstructured team conversations, WhatsApp project exports, and uploaded technical documents into a persistent, time-aware, evidence-backed project intelligence system. Instead of acting as a stateless chatbot that surfaces isolated lines out of context, Threadwise reconstructs how tasks, ownership, deadlines, dependencies, technical architecture, and decisions evolved over time — answering natural-language queries in English and Hinglish with line- and page-level citations and strict abstention when evidence is missing.

## Assignment Deliverables & Checklist

- **Public GitHub Repository:** Hosted at [`https://github.com/hemeshakthi/Threadwise`](https://github.com/hemeshakthi/Threadwise) with incremental commit history across all development phases (`git log --oneline`).
- **Task Decomposition:** [docs/DECOMPOSITION.md](docs/DECOMPOSITION.md) completed and committed before any application code (`88da121` prior to `e98bc51`).
- **Working Implementation:** Run against any WhatsApp export from any directory via `python run.py --chat path/to/chat.txt` (e.g. `python run.py --chat data/team_chat.txt`) or launch the full web UI via `python run.py --serve`.
- **Testing & Documentation:** Manually worked-out test questions, ground-truth answers, actual system outputs, and `80 passed` / `30/30` evaluation results documented in [docs/FINAL_NOTES.md](docs/FINAL_NOTES.md) and [docs/evaluation/PHASE17_30QA_EVALUATION.md](docs/evaluation/PHASE17_30QA_EVALUATION.md).
- **Final Notes:** [docs/FINAL_NOTES.md](docs/FINAL_NOTES.md) is complete with setup commands, architecture explanation, honest limitations, and test scores; demonstration video link is marked pending manual recording (`Not yet recorded` — add link after recording).
- **Final Submission:** Submit [`https://github.com/hemeshakthi/Threadwise`](https://github.com/hemeshakthi/Threadwise) through the assignment Google Form before the deadline.

---

## Table of Contents

1. [The Problem Statement & Mandatory Requirements](#1-the-problem-statement--mandatory-requirements)
2. [Core Platform Capabilities](#2-core-platform-capabilities)
3. [All 12 Specialized Intelligence Capabilities](#3-all-12-specialized-intelligence-capabilities)
4. [User Experience & Application Navigation](#4-user-experience--application-navigation)
5. [Architecture Diagrams](#5-architecture-diagrams)
6. [Technology Stack](#6-technology-stack)
7. [Retrieval & AI Engineering](#7-retrieval--ai-engineering)
8. [Evidence, Trust & Safety Model](#8-evidence-trust--safety-model)
9. [Installation, Configuration & Running Threadwise](#9-installation-configuration--running-threadwise)
10. [Testing, Golden Evaluation & Observed Results](#10-testing-golden-evaluation--observed-results)
11. [Performance & Reliability](#11-performance--reliability)
12. [Security, Privacy & Data Retention](#12-security-privacy--data-retention)
13. [Project Structure](#13-project-structure)
14. [Limitations & Future Roadmap](#14-limitations--future-roadmap)
15. [Documentation Cross-Links](#15-documentation-cross-links)

---

## 1. The Problem Statement & Mandatory Requirements

### 1.1 Why Unstructured Team Chats Break Standard Chatbots

Engineering and student project teams coordinate through long-running chats packed with:

- Casual brainstorming mixed with binding technical decisions
- Multi-turn ownership transfers, delegation requests, and silent non-acceptances
- Revised deadlines, typo corrections, and superseded architecture proposals
- Cross-language English + Romanized Hindi (**Hinglish**) updates (`"payments webhook bacha hai"`, `"QR wala scrap"`)
- Dependencies, blockers, `<Media omitted>` markers, edited messages, and unconfirmed completion claims

A naive vector-RAG chatbot fails this problem because similarity search cannot distinguish an early rejected proposal from the latest active decision, cannot tell whether a deadline passing means work finished, and often guesses owners or progress instead of refusing when sources are silent.

### 1.2 Mandatory Assignment Requirement Traceability Matrix

| # | Original Requirement | Threadwise Implementation | Implementation Status | Verification |
|---|---|---|---|---|
| 1 | Read WhatsApp-export chat conversations | `WhatsAppParser` handles 12h/24h Android/iOS exports, multiline continuations, BOM/zero-width marks, ambiguous `DD/MM` vs `MM/DD` warnings | **IMPLEMENTED AND VERIFIED** | [tests/test_whatsapp_parser.py](tests/test_whatsapp_parser.py) |
| 2 | Understand English and Hinglish | Bilingual normalization (`LEXICAL_EQUIVALENCES`, `detect_message_language`) + deterministic `local-subword-hinglish-v1` embeddings | **IMPLEMENTED AND VERIFIED** | [tests/test_assistant.py](tests/test_assistant.py), [tests/test_phase9_temporal_and_multilingual.py](tests/test_phase9_temporal_and_multilingual.py) |
| 3 | Answer natural-language questions | Universal `AssistantOrchestrator` routes queries across structured state, FTS5 BM25, dense search, knowledge graph, and workflows | **IMPLEMENTED AND VERIFIED** | [tests/test_assistant.py](tests/test_assistant.py) |
| 4 | Provide verifiable evidence | Every factual claim attaches FK-backed `evidence_references` entries via `EvidenceRepository` | **IMPLEMENTED AND VERIFIED** | [tests/test_canonical_integrity.py](tests/test_canonical_integrity.py) |
| 5 | Citations include timestamp, sender, and line/message ID | `ResolvedCitation` exposes `raw_timestamp`, `occurred_at`, `sender`, `line_start`–`line_end`, `message_id`, or doc page/slide/sheet/range | **IMPLEMENTED AND VERIFIED** | [tests/test_canonical_integrity.py](tests/test_canonical_integrity.py), [tests/test_e2e_browser.py](tests/test_e2e_browser.py) |
| 6 | Abstain when sources lack enough evidence | Strict grounding verification gate checks topic coverage, attributes, omitted media, and horizons | **IMPLEMENTED AND VERIFIED** | [tests/test_assistant.py](tests/test_assistant.py) |
| 7 | Explicit `"The chat doesn't say"` abstention response | `AnswerStatus.NOT_FOUND` returns `"The chat doesn't say..."` / Hinglish equivalent with zero invented citations | **IMPLEMENTED AND VERIFIED** | [tests/test_assistant.py](tests/test_assistant.py), [tests/test_phase17_acceptance.py](tests/test_phase17_acceptance.py) |
| 8 | Reconstruct current project decisions | Append-only `DecisionEvent` log + `decisions` projection tracking `proposed`, `confirmed`, `superseded`, and user overrides | **IMPLEMENTED AND VERIFIED** | [tests/test_extraction.py](tests/test_extraction.py) |
| 9 | Identify task ownership | `tasks` projections and `TaskEvent` history track explicit claims, delegations, and owner transfers | **IMPLEMENTED AND VERIFIED** | [tests/test_extraction.py](tests/test_extraction.py) |
| 10 | Identify open tasks | Status taxonomy tracks `proposed`, `assigned`, `in_progress`, `blocked`, `completion_unconfirmed` | **IMPLEMENTED AND VERIFIED** | [tests/test_extraction.py](tests/test_extraction.py) |
| 11 | Identify unassigned tasks | Explicit `unassigned` state (`"koi nahi le raha"`, `"unassigned"`, open agenda tasks) flagged in overview and Q&A | **IMPLEMENTED AND VERIFIED** | [tests/test_phase11_execution.py](tests/test_phase11_execution.py) |
| 12 | Understand changing responsibilities | Reassignments emit audited `REASSIGNED` `TaskEvent` records linking previous and new owners | **IMPLEMENTED AND VERIFIED** | [tests/test_canonical_integrity.py](tests/test_canonical_integrity.py) |
| 13 | Track project progress | Distinguishes `completed` from `in_progress` / `completion_unconfirmed` without assuming missed targets completed | **IMPLEMENTED AND VERIFIED** | [tests/test_phase11_execution.py](tests/test_phase11_execution.py) |
| 14 | Preserve follow-up conversation context | Session history (`query_sessions`, `query_turns`) resolves pronouns and prior entities cleanly | **IMPLEMENTED AND VERIFIED** | [tests/test_assistant.py](tests/test_assistant.py) |
| 15 | Handle unseen chats without hardcoding | Workspace-isolated DB & zero hardcoded sample names/facts in `src/` | **IMPLEMENTED AND VERIFIED** | [tests/test_phase17_acceptance.py](tests/test_phase17_acceptance.py) |
| 16 | Support `python run.py --chat path/to/chat.txt` | Portable CLI entrypoint works from any working directory with `--state`, `--question`, `--json`, `--diagnostics` | **IMPLEMENTED AND VERIFIED** | [tests/test_phase7_cli_and_golden.py](tests/test_phase7_cli_and_golden.py), [tests/test_phase17_acceptance.py](tests/test_phase17_acceptance.py) |
| 17 | At least 10 manually worked-out Q&A cases | 12 core sample-chat golden Q&A (`tests/golden/sample_chat_golden.json`) + 30-question multi-workspace acceptance evaluation | **IMPLEMENTED AND VERIFIED** | [tests/test_phase7_cli_and_golden.py](tests/test_phase7_cli_and_golden.py), [docs/evaluation/PHASE17_30QA_EVALUATION.md](docs/evaluation/PHASE17_30QA_EVALUATION.md) |
| 18 | Honest evaluation reporting | Full per-question results, actual scores, and real limitations preserved cleanly | **IMPLEMENTED AND VERIFIED** | [docs/FINAL_NOTES.md](docs/FINAL_NOTES.md), [docs/audits/FINAL_RELEASE_AUDIT.md](docs/audits/FINAL_RELEASE_AUDIT.md) |
| 19 | `docs/DECOMPOSITION.md` committed before code | Verified in git commit `88da121` prior to first code commit `e98bc51` | **IMPLEMENTED AND VERIFIED** | [docs/DECOMPOSITION.md](docs/DECOMPOSITION.md) |
| 20 | Incremental development commit discipline | Commit history traces Phases 0 through 17 step-by-step | **IMPLEMENTED AND VERIFIED** | `git log --oneline` |
| 21 | Complete `docs/FINAL_NOTES.md` | Contains run steps, architecture summary, Q&A table, test counts, limitations, improvements, and AI disclosure | **IMPLEMENTED AND VERIFIED** | [docs/FINAL_NOTES.md](docs/FINAL_NOTES.md) |
| 22 | Demo video link when recorded | Marked transparently as pending manual screen recording (`Not yet recorded`) — no fabricated URL | **PARTIALLY IMPLEMENTED** | [docs/FINAL_NOTES.md](docs/FINAL_NOTES.md) |
| 23 | Publicly accessible GitHub repository | Configured for `https://github.com/hemeshakthi/Threadwise.git` | **IMPLEMENTED AND VERIFIED** | Remote configuration & push check |
| 24 | Assignment form submission checklist preserved | Submission checklist kept intact without fabricating external submission confirmation | **IMPLEMENTED AND VERIFIED** | [docs/audits/FINAL_RELEASE_AUDIT.md](docs/audits/FINAL_RELEASE_AUDIT.md) |

---

## 2. Core Platform Capabilities

### 2.1 Universal AI Assistant

| Attribute | Details |
|---|---|
| **What it does** | Single unified chat interface answering questions across conversations, tasks, decisions, timeline/time-travel, documents, knowledge graph, dependencies, risks, knowledge gaps, smart replies, meeting agendas, onboarding, and handover reports. |
| **User access** | `AI Assistant` tab (`AssistantPanel.tsx`) with 9 Central `ActionRegistry` Quick Action buttons, source scope selector, language preference (`auto`/`en`/`hinglish`), historical `as_of_date` picker, and CLI `run.py --chat ... --question ...`. |
| **Backend processing** | `ActionRegistry` (`action_registry.py`) matches explicit commands; `AssistantOrchestrator` (`assistant_service.py`) coordinates follow-up coreference resolution, `RoutedRetriever`, canonical decision precedence, graph traversal, prompt-injection quarantine, and strict grounding verification. |
| **Output & Verification** | Returns human-readable `AskResponse` containing `result_status` (`SUPPORTED`/`PARTIAL`/`NOT_FOUND`), `claims`, resolved `citations`, `missing_information`, `related_context`, and contextual `next_actions` navigation pills (internal `route_used` hidden outside Developer Diagnostics). |
| **Status** | **IMPLEMENTED AND VERIFIED** (`tests/test_assistant.py`, `tests/test_phase15_integration.py`, `tests/test_e2e_browser.py`) |

### 2.2 Conversation Intelligence

- **Supported Formats & Normalization:** Parses WhatsApp `.txt` exports and `.zip` bundles (`WhatsAppParser`), preserving exact `line_start`–`line_end`, `sender`, `raw_timestamp`, ISO `parsed_timestamp`, multiline continuations, `<Media omitted>` markers, edited/deleted flags, and explicit reply/reaction markers only when present in source metadata.
- **Temporal & Multilingual Retrieval:** Filters by sender, source file, ISO/natural date ranges, and historical `as_of_date`; handles English and Hinglish code-mixed phrasing via synonym expansion and character-subword dense vectors (`local-subword-hinglish-v1`).
- **Epistemic Discipline:** Quarantines untrusted prompt-injection payloads, refuses to inspect `<Media omitted>` contents visually, refuses to invent reaction counts when `message_reactions` is empty, and preserves contradictions rather than silently dropping conflicting updates.
- **Status:** **IMPLEMENTED AND VERIFIED** (`tests/test_whatsapp_parser.py`, `tests/test_phase9_temporal_and_multilingual.py`, `tests/test_retrieval.py`)

### 2.3 Task Intelligence

- **Lifecycle States:** Distinctly models `proposed`, `unassigned`, `assigned`, `in_progress`, `blocked`, `completion_unconfirmed`, `completed`, and `unknown`.
- **Execution Guarantees:** Separates append-only `task_events` from `tasks` projections; supports audited user corrections (`is_user_confirmed=1`) protected from silent overwrite on incremental re-extraction; reconstructs historical task states at any cutoff timestamp; never treats a passed commitment date or chat silence as completion or inactivity.
- **Status:** **IMPLEMENTED AND VERIFIED** (`tests/test_extraction.py`, `tests/test_canonical_integrity.py`)

### 2.4 Decision Intelligence

- **History & Supersession:** Extracts `PROPOSED`, `CONFIRMED`, and `SUPERSEDED` decision events with explicit rationales and participants, preserving early proposals alongside later reversals (for example, manual UPI QR or Celery/Redis superseded by Razorpay test mode or SQLite WAL).
- **Precedence in Q&A:** Confirmed decisions (`CanonicalRepository.list_decisions`) are linked against retrieved proposals so finalized choices take precedence over outdated suggestions even when keyword phrasing differs (`Q19`).
- **Status:** **IMPLEMENTED AND VERIFIED** (`tests/test_extraction.py`, `tests/test_phase17_acceptance.py`)

### 2.5 Project Timeline & Time Travel

- **Chronological Explorer:** `TimelinePanel.tsx` + `temporal.py` router expose full chronological event streams filterable by date range, sender, topic, source, and language.
- **Point-in-Time Reconstruction & Diff:** `TemporalService` reconstructs `state as of <timestamp>` (`POST /api/workspaces/{id}/temporal/as-of`) and compares before/after project states across two timestamps (`POST /api/workspaces/{id}/temporal/compare`). Ambiguous/timezone-less raw timestamps preserve `raw_timestamp`.
- **Status:** **IMPLEMENTED AND VERIFIED** (`tests/test_phase9_temporal_and_multilingual.py`, `tests/test_e2e_browser.py`)

### 2.6 Multimodal Project Knowledge

| Source Type | Extensions | Extracted Provenance | Status |
|---|---|---|---|
| **WhatsApp Exports** | `.txt`, `.zip` (safe single `.txt` extraction) | Sender, raw/ISO timestamp, line range, edit/delete/media flags | **IMPLEMENTED AND VERIFIED** |
| **PDF** | `.pdf` | Page number + paragraph index (`pypdf`, capped at `MAX_PDF_PAGES=500`) | **IMPLEMENTED AND VERIFIED** |
| **Word Documents** | `.docx` | Heading hierarchy + paragraph index (`python-docx`) | **IMPLEMENTED AND VERIFIED** |
| **Presentations** | `.pptx` | Slide number + speaker notes (`python-pptx`) | **IMPLEMENTED AND VERIFIED** |
| **Spreadsheets** | `.xlsx`, `.xls`, `.csv` | Sheet name, `A{row}:{col}{row}` cell range (`openpyxl`, capped at `MAX_XLSX_ROWS=50000`, `csv`) | **IMPLEMENTED AND VERIFIED** |
| **Text / Structured Docs** | `.md`, `.markdown`, `.json`, `.txt` | Markdown heading sections, JSON key paths, line blocks | **IMPLEMENTED AND VERIFIED** |
| **Images & Screenshots** | `.png`, `.jpg`, `.jpeg`, `.webp` | Validated via magic bytes + Pillow (`10.4.0`). OCR/Vision runs **only** when `tesseract`, `rapidocr_onnxruntime`, or `GEMINI_API_KEY` is configured; otherwise stored safely as `not_yet_interpreted` (unsearchable). | **PARTIALLY IMPLEMENTED (Provider-Gated)** |
| **Audio / Video** | `.mp3`, `.wav`, `.m4a`, `.ogg`, `.mp4`, `.webm` | Adapters for `faster_whisper`, `whisper`, and `OPENAI_API_KEY` exist in `media_providers.py`; stored cleanly as `transcription_unavailable` when unconfigured (no fake transcript). | **PARTIALLY IMPLEMENTED (Provider-Gated)** |

All uploaded sources store immutable raw files under SHA-256 `source_versions`, support ambiguous version-order confirmation, surface warnings/failed-import errors, and support `Re-extract` retry.

### 2.7 Proactive Project Intelligence

- **Signal Engine (`signal_service.py`):** Persists typed signals in `proactive_signals` with severity, affected entity IDs, source `evidence_ids`, freshness timestamps, dismissal/resolution audit history, and false-positive protections (does not confuse missing year or delayed confirmation with hard failure).
- **Pulse Summaries:** Generates daily and weekly project pulse views inside `OverviewRiskPanel.tsx` alongside explicit risk/knowledge-gap explanations.
- **Status:** **IMPLEMENTED AND VERIFIED** (`tests/test_phase12_signals.py`)

### 2.8 Project Knowledge Graph & Team Intelligence

- **Relational Knowledge Graph (`graph_service.py`):** Extracts typed canonical `entities` (`Person`, `Team`, `Task`, `Decision`, `Milestone`, `Document`, `ProjectModule`, `Service`, `API/Interface`, `Technology`, `Requirement`, `Risk`, `Topic`) and typed `graph_relations` (`assigned_to`, `mentioned_in`, `decided_by`, `depends_on`, `implemented_in`, `documented_by`, `supersedes`, `blocks`, `uses_technology`, `owns_module`, `discussed_with`).
- **Cautious Entity Resolution:** Never silently auto-merges two distinct people by name similarity; supports audited merge (`POST /graph/entities/merge`) and split (`POST /graph/entities/{id}/split`) while treating messages/documents as authoritative ground truth.
- **Status:** **IMPLEMENTED AND VERIFIED** (`tests/test_phase10_knowledge_graph.py`)

### 2.9 Automated Project Briefings & Handover

- **9 Supported Report Types (`report_service.py`):** Daily/weekly pulse, date-range summary, meeting recap/action items, project handover, decision history/change report, task ownership/open-work report, milestone & dependency report, technical architecture brief, and new-member onboarding brief.
- **Snapshot Integrity & Export (`report_exporter.py`):** Captures workspace `data_snapshot_json`, date cutoffs, separate confirmed facts vs unknowns vs labeled suggestions, tracks real step jobs (`report_jobs`), and generates backend-stored downloadable **Markdown (`.md`)**, **PDF (`.pdf`)**, and **CSV (`.csv`)** artifacts (`report_exports`).
- **Status:** **IMPLEMENTED AND VERIFIED** (`tests/test_phase14_reports.py`, `tests/test_e2e_browser.py`)

---

## 3. All 12 Specialized Intelligence Capabilities

| # | Capability | User Access | Backend Service & Persistence | Output & Verification Method | Status |
|---|---|---|---|---|---|
| 1 | **Smart Reply Suggestions** | `Workflows & Drafts` tab + `"Suggest Reply"` quick action / message action button | `WorkflowService` (`reply_drafts`, `workflow_runs`) loads message/thread context, tone, length, and intent | Editable draft + `claims_review` + `uncertain_points`; `is_copied` tracking; **`is_sent` invariant remains `false`** (never auto-sends) | **IMPLEMENTED AND VERIFIED** |
| 2 | **Meeting Preparation Assistant** | `Workflows & Drafts` -> `Meeting Prep Agenda` + `"Prepare Meeting"` quick action | `WorkflowService.generate_meeting_agenda` aggregates open tasks, blockers, conflicting decisions, upcoming milestones, and unanswered questions | Persisted versioned Markdown agenda with reason & evidence IDs per section (`reports` / `workflow_runs`) | **IMPLEMENTED AND VERIFIED** |
| 3 | **Discussion Thread Reconstruction** | `Timeline` tab -> `ThreadExplorer` + Assistant citation `"View Thread"` action | `TemporalService.reconstruct_threads` groups `explicit_reply`, `quoted_reference`, and `inferred_topic_cluster` (`discussion_threads`, `discussion_thread_messages`) with user split/relink audit | Visually distinguishes explicit vs inferred links without falsely labeling unrelated turns as replies | **IMPLEMENTED AND VERIFIED** |
| 4 | **Multilingual Translation & Normalization** | Assistant `en`/`hinglish`/`auto` selector + `Timeline` `"Translate"` toggle | `multilingual.py` (`LEXICAL_EQUIVALENCES`, Hinglish normalization) + `POST /translate` | Original verbatim text always preserved alongside normalized/translated rendering (`normalized_content`) | **IMPLEMENTED AND VERIFIED** |
| 5 | **Dependency Mapping** | `Dependencies` tab (`DependenciesPanel.tsx`) + `"Show Dependencies"` quick action | `ExecutionService` (`dependency_edges`) extracts `blocked_by` / `depends_on`, detects cycles without silently deleting edges, supports audited user review | Upstream blockers, downstream impact counts, cycle alerts, confirmed vs inferred badges | **IMPLEMENTED AND VERIFIED** |
| 6 | **Workload & Responsibility Analysis** | `Team Workload` tab (`WorkloadPanel.tsx`) | `ExecutionService.get_workload_analysis` aggregates explicit canonical task assignments per owner + unassigned queue | Active/blocked/completed/unconfirmed counts & explicit warning never equating message volume with productivity | **IMPLEMENTED AND VERIFIED** |
| 7 | **Project Risk Prediction** | `Project Overview` (`OverviewRiskPanel.tsx`) + `"Find Risks"` quick action | `SignalService` evaluates unassigned tasks, blocker chains, conflicting owners/decisions, overdue unconfirmed deadlines, and repeated reversals | Persisted `proactive_signals` distinguishing evidence-backed facts from predicted risk severity and next actions | **IMPLEMENTED AND VERIFIED** |
| 8 | **Milestone Tracking** | `Milestones` tab (`MilestonesPanel.tsx`) | `ExecutionService` (`milestones`, `milestone_events`) tracks `planned`, `at_risk`, `in_progress`, `blocked`, `completed`, `completion_unconfirmed`, `unknown` + user date overrides | Planned vs confirmed dates, change history, and passed-target unconfirmed flags | **IMPLEMENTED AND VERIFIED** |
| 9 | **Document Version Comparison** | `Documents & Versions` tab (`DocumentsPanel.tsx`) + `"Compare Documents"` quick action | `DocumentCompareService.compare_versions` diffs `document_blocks` across `SourceVersion` revisions (`GET /sources/compare`) | Added/removed/changed sections with page/slide/sheet provenance + distinct textual vs semantic shift markers | **IMPLEMENTED AND VERIFIED** |
| 10 | **Knowledge Gap Detection** | `Project Overview` (`OverviewRiskPanel.tsx`) + `"Find Knowledge Gaps"` quick action | `SignalService` surfaces unanswered questions, missing task owners/due dates, repeated undocumented components, and stale source windows | Scope-reviewed gap records distinguishing absent records from proof of non-existence | **IMPLEMENTED AND VERIFIED** |
| 11 | **Technical Architecture Intelligence** | `Architecture & Graph` tab (`ArchitecturePanel.tsx`) + graph Q&A | `GraphService` extracts Services, APIs, Technologies, Modules, Databases, Risks, and Document links with evidence IDs | Interactive topology lists + traversed architecture Q&A answers (`tests/test_phase10_knowledge_graph.py`) | **IMPLEMENTED AND VERIFIED** |
| 12 | **New Member Onboarding** | `Workflows & Drafts` -> `New Member Onboarding` + `"Onboarding Brief"` quick action + `Reports` tab | `WorkflowService.generate_onboarding_brief` compiles goals, team roles, architecture, confirmed decisions, open work, blockers, and reading order with cutoff date | Editable Markdown brief (`reports`) separating confirmed stack vs unconfirmed proposals | **IMPLEMENTED AND VERIFIED** |

---

## 4. User Experience & Application Navigation

### End-to-End Workspace Journey

1. Create an isolated workspace via `WorkspaceSelector` (empty new workspaces contain zero pre-seeded demo data).
2. Upload WhatsApp `.txt`/`.zip` exports and project documents via `SourceUploader` (validates file type, streaming size, and signatures cleanly).
3. Inspect `ImportReportModal` (parsed line/block counts, warnings, duplicate version bumps, ambiguous version-order confirmations, or `Re-extract` retry).
4. Query the universal `AI Assistant` in English or Hinglish, trigger any of the 9 central Quick Actions, inspect `EvidenceModal` line/page provenance, click `next_actions` pills, or submit inline answer/citation feedback (`helpful` / `wrong_answer` / `wrong_citation`).
5. Inspect structured tabs, resolve conflicts/dependencies/entities with audited corrections, generate briefs/reports, export PDF/Markdown/CSV files, or inspect live system health in `Diagnostics`.

### Implemented Navigation Surface (`src/frontend/src/App.tsx`)

| UI Tab / Control | Component | Primary Backend Endpoints |
|---|---|---|
| `AI Assistant` | `AssistantPanel.tsx` | `POST /api/workspaces/{id}/ask`, `GET /actions`, `POST /actions/execute`, `GET /sessions`, `POST /answers/{aid}/feedback` |
| `Project Overview` | `OverviewPanel.tsx`, `OverviewRiskPanel.tsx` | `GET /overview`, `GET /signals`, `POST /signals/recompute`, `PATCH /signals/{sid}/status`, `GET /pulse` |
| `Tasks` | `TasksPanel.tsx` | `GET /tasks`, `GET /tasks/{tid}/history`, `PATCH /tasks/{tid}/correct` |
| `Decisions` | `DecisionsPanel.tsx` | `GET /decisions`, `GET /decisions/{did}/history`, `PATCH /decisions/{did}/correct` |
| `Timeline` | `TimelinePanel.tsx`, `ThreadExplorer.tsx` | `GET /timeline`, `POST /temporal/as-of`, `POST /temporal/compare`, `GET /threads`, `POST /translate` |
| `Documents & Versions` | `DocumentsPanel.tsx` | `GET /sources/documents/search`, `GET /sources/compare`, `GET /sources/{sid}/blocks`, `POST /sources/{sid}/versions/{vid}/confirm` |
| `Architecture & Graph` | `ArchitecturePanel.tsx` | `GET /graph`, `POST /graph/extract`, `POST /graph/entities/merge`, `POST /graph/entities/{eid}/split` |
| `Dependencies` | `DependenciesPanel.tsx` | `GET /dependencies`, `POST /dependencies/extract`, `PATCH /dependencies/{eid}/review` |
| `Milestones` | `MilestonesPanel.tsx` | `GET /milestones`, `PATCH /milestones/{mid}/correct` |
| `Team Workload` | `WorkloadPanel.tsx` | `GET /workload` |
| `Workflows & Drafts` | `WorkflowsPanel.tsx` | `POST /reply-drafts`, `POST /reply-drafts/{did}/transform`, `POST /reply-drafts/{did}/copy`, `POST /meeting-agenda`, `POST /onboarding-brief` |
| `Briefings & Reports` | `ReportsPanel.tsx` | `POST /reports/generate`, `GET /reports`, `GET /reports/{rid}/export?format=md\|pdf\|csv`, `GET /report-jobs` |
| `Source Ingestion & Messages` | `SourceUploader.tsx`, `SourceList.tsx` | `POST /sources/upload`, `GET /sources`, `POST /sources/{sid}/retry`, `DELETE /sources/{sid}` |
| `Diagnostics` (header button) | `FeatureStatusPanel.tsx` | `GET /api/health/features`, `GET /api/health/ready` |

Every interactive button maps to an audited API route documented in [docs/FEATURE_WIRING_MATRIX.md](docs/FEATURE_WIRING_MATRIX.md) — zero native `alert()`, `confirm()`, or `window.prompt()` dialogs remain.

---

## 5. Architecture Diagrams

### Diagram 1 — Current Implemented System Architecture (vs. Future Target Design)

```mermaid
flowchart TB
    User["User (Web UI / CLI run.py)"]

    subgraph Current["Current Implemented Architecture (Single-Process Local-First)"]
        FE["React 18 + TypeScript + Tailwind SPA"]
        MW["FastAPI Security Middleware (Request-ID, Rate Limit, Optional APP_AUTH_TOKEN)"]
        Router["API Routers (13 Routers, 81 OpenAPI Paths)"]
        Ingest["IngestionService + Security Validator + Zip-Bomb Guard"]
        AR["Central ActionRegistry (9 Workflows)"]
        Orch["AssistantOrchestrator & Grounding Gate"]
        Spec["Specialist Engines: Extraction, Graph, Execution, Temporal, Signals, Reports"]
        Ret["RoutedRetriever: SQL + FTS5 BM25 + Dense NumPy Matrix + RRF + WorkspaceVersionCache"]
        DB["SQLite WAL + FTS5 + 42 Canonical/Versioned Tables"]
        FS["Immutable Versioned File Storage (data/storage/workspaces)"]
    end

    subgraph Target["Target Multi-Tenant Scale Extension (Design / Roadmap Only)"]
        PG["PostgreSQL + pgvector"]
        Queue["Distributed Worker Queue (Celery / ARQ)"]
        ExtAuth["OIDC / Multi-User RBAC"]
    end

    User --> FE
    User -->|"python run.py --chat"| Ingest
    FE --> MW --> Router
    Router --> Ingest --> DB
    Ingest --> FS
    Router --> AR --> Orch
    Orch --> Ret --> DB
    Orch --> Spec --> DB
    Current -. "Future migration path" .-> Target
```

### Diagram 2 — Data Ingestion & Validation Pipeline

```mermaid
flowchart LR
    Up["Upload File (.txt, .zip, PDF, DOCX, PPTX, XLSX, CSV, MD, JSON, Media)"] --> Stream["1 MB Streaming Cap (HTTP 413 if > MAX_UPLOAD_SIZE_MB)"]
    Stream --> Sec["validate_upload_security (Ext, MIME, Exec Sig Reject, Magic Bytes, Path Check)"]
    Sec -->|"Invalid"| Err["Record Failed ingestion_job / Return HTTP 400 or 413"]
    Sec --> Hash["Compute SHA-256 Content Hash"]
    Hash -->|"Same hash in workspace"| Dup["Return Existing Source (is_duplicate=true)"]
    Hash -->|"Zip archive"| ZipG["safe_extract_zip (Zip-Slip, Symlink & Compression Ratio <= 100x)"]
    Hash -->|"Changed content / same name"| Ver["Create New SourceVersion + Check Ambiguous Order"]
    ZipG --> Parse["WhatsAppParser / DocumentParser"]
    Ver --> Parse
    Parse -->|"OCR/STT unavailable"| Part["Store Raw File cleanly (not_yet_interpreted / transcription_unavailable)"]
    Parse --> Batch["Batched executemany Persist (Messages, DocumentBlocks, FTS5)"]
    Batch --> Inv["Bump workspace_cache_state.data_version + Incremental Extraction/Signals"]
    Err -.->|"Retry"| Retry["POST /sources/{id}/retry"] --> Parse
```

### Diagram 3 — Universal Query Routing

```mermaid
flowchart TD
    Q["User Question / Quick Action"] --> Cmd{"Matches ActionRegistry Command?"}
    Cmd -->|"Yes"| Act["Execute Action (find_risks, gaps, compare_docs, timeline, report, workflows)"]
    Cmd -->|"No"| Follow["Resolve Session Coreference + Parse Intent/Dates/Senders/Negations"]
    Follow --> Cache{"WorkspaceVersionCache Hit?"}
    Cache -->|"Hit"| Guard["Evidence Verification & Injection Quarantine"]
    Cache -->|"Miss"| Multi["Multi-Route Retrieval"]
    Multi --> R1["StructuredRetriever (Tasks, Decisions, Milestones SQL)"]
    Multi --> R2["LexicalRetriever (SQLite FTS5 BM25 + Date Range Scan)"]
    Multi --> R3["DenseRetriever (Batched local-subword-hinglish-v1 Matrix)"]
    Multi --> R4["GraphService & Confirmed Decision Linking"]
    R1 --> RRF["RRF Fusion (k=60) + Selective Reranking"]
    R2 --> RRF
    R3 --> RRF
    R4 --> RRF
    RRF --> Guard
    Act --> Out["Grounded Response (SUPPORTED / PARTIAL / NOT_FOUND) + Citations + Next Actions"]
    Guard --> Out
```

### Diagram 4 — Task and Decision Lifecycle

```mermaid
stateDiagram-v2
    [*] --> Proposed : Chat proposal / question
    Proposed --> Unassigned : Explicit unassigned marker
    Proposed --> Assigned : Explicit acceptance / delegation
    Unassigned --> Assigned : Member accepts work
    Assigned --> InProgress : WIP / percentage update
    InProgress --> Blocked : Dependency / blocker stated
    Blocked --> InProgress : Blocker resolved / user review
    InProgress --> CompletionUnconfirmed : Target date passes or pending without confirmation
    InProgress --> Completed : Explicit completion evidence ("done", "merged")
    Proposed --> ConfirmedDecision : Final approval ("final decision", "agreed")
    ConfirmedDecision --> SupersededDecision : Later reversal or correction
    Assigned --> UserCorrected : Audited PATCH /correct override
```

### Diagram 5 — Evidence-Backed Answer Generation & Abstention

```mermaid
flowchart LR
    Cand["Retrieved Candidates (SQL + FTS5 + Dense + Graph + Canonical Decisions)"] --> Quar["Quarantine Prompt-Injection Payloads"]
    Quar --> Spec["Special Guards: <Media omitted> Check & Empty message_reactions Check"]
    Spec -->|"Visual/Reaction unavailable"| NF1["NOT_FOUND Abstention"]
    Spec --> Cov["Check Core Subject Coverage, Attributes & Cutoff Horizon"]
    Cov -->|"No valid coverage or missing concrete attribute"| NF2["NOT_FOUND (The chat doesn't say)"]
    Cov -->|"Partial coverage or unconfirmed completion"| Part["PARTIAL + Missing Information List"]
    Cov -->|"Full evidence coverage"| Sup["SUPPORTED Synthesis (+ optional <UNTRUSTED_SOURCE_DATA> LLM draft)"]
    Part & Sup --> Res["Resolve Every Claim to Immutable evidence_references"]
```

### Diagram 6 — Deployment Architecture

```mermaid
flowchart TB
    Browser["Web Browser / Reviewer CLI"]
    subgraph LocalHost["Local Runtime Host (Python 3.12+ / Uvicorn)"]
        Static["Served React Static Build (src/frontend/dist)"]
        FastAPI["FastAPI Backend (run.py --serve / src.backend.main:app)"]
        SQLite[("SQLite WAL DB (data/storage/project_memory.db)")]
        Disk[("Versioned Uploads & Report Exports (data/storage/workspaces)")]
    end
    subgraph OptionalCloud["Optional Configured Providers (Off by Default)"]
        Gemini["Google Gemini API (x-goog-api-key Header Auth)"]
        OpenAI["OpenAI Audio/LLM API (Bearer Auth)"]
    end

    Browser -->|"HTTP 127.0.0.1:8000"| Static
    Browser -->|"/api/*"| FastAPI
    FastAPI --> SQLite
    FastAPI --> Disk
    FastAPI -. "Optional (if GEMINI_API_KEY / OPENAI_API_KEY set)" .-> OptionalCloud
```

### Diagram 7 — Implemented Database Entity Relationship Diagram

```mermaid
erDiagram
    workspaces ||--o{ sources : "owns"
    workspaces ||--|| workspace_settings : "configures"
    workspaces ||--|| workspace_cache_state : "versions cache"
    sources ||--o{ source_versions : "tracks SHA-256 revisions"
    sources ||--o{ ingestion_jobs : "records import runs"
    sources ||--o{ messages : "contains parsed chat lines"
    sources ||--o{ document_blocks : "contains doc sections"
    messages ||--o{ evidence_references : "anchored by"
    document_blocks ||--o{ evidence_references : "anchored by"
    messages ||--o{ message_embeddings : "embedded in"
    document_blocks ||--o{ message_embeddings : "embedded in"
    workspaces ||--o{ tasks : "projects current state"
    tasks ||--o{ task_events : "appends immutable history"
    workspaces ||--o{ decisions : "projects current decisions"
    decisions ||--o{ decision_events : "appends revisions"
    workspaces ||--o{ milestones : "tracks targets"
    workspaces ||--o{ dependency_edges : "links task DAG"
    workspaces ||--o{ entities : "stores knowledge graph nodes"
    entities ||--o{ graph_relations : "connects typed edges"
    workspaces ||--o{ proactive_signals : "surfaces risks and gaps"
    workspaces ||--o{ query_sessions : "groups conversations"
    query_sessions ||--o{ query_turns : "stores user prompts"
    query_turns ||--o{ answers : "stores grounded responses"
    answers ||--o{ answer_evidence : "links citations"
    workspaces ||--o{ reports : "stores generated briefings"
    reports ||--o{ report_exports : "stores MD/PDF/CSV files"
```

---

## 6. Technology Stack

### Implemented Stack (Verified from Manifests & Environment)

| Layer | Technology | Version / Spec | Purpose in Threadwise |
|---|---|---|---|
| **Frontend UI** | React, TypeScript, Tailwind CSS, Lucide Icons, Vite | React `^18.3.1`, TS `^5.7.2`, Tailwind `^3.4.17`, Vite `^5.4.11` | Responsive multi-view workspace dashboard, assistant chat UI, inline confirmations, report viewer |
| **Backend & API** | Python, FastAPI, Uvicorn, Pydantic v2, pydantic-settings | Python `3.12.2`, FastAPI `>=0.115.0`, Pydantic `>=2.10.0` | REST API (`81` OpenAPI paths), static UI hosting, correlation middleware, rate limiting, bearer gate |
| **Database** | SQLite (WAL mode, `synchronous=NORMAL`, `-64MB` cache) | SQLite `3.43.1`, `14` versioned migrations | Canonical ACID storage across `42` core tables + `fts_messages` & `fts_document_blocks` |
| **Search & Vector Retrieval** | SQLite FTS5 BM25, NumPy, `local-subword-hinglish-v1` | NumPy `1.26.4`, 256-dim deterministic subword vectors | Zero-download multilingual lexical + dense retrieval with RRF (`k=60`) |
| **Document Parsing & PDF Export** | `pypdf`, `python-docx`, `python-pptx`, `openpyxl`, `Pillow`, stdlib `csv`/`json` | `pypdf>=5.0`, `python-docx>=1.1`, `python-pptx>=1.0`, `openpyxl>=3.1`, Pillow `10.4.0` | Multi-format extraction preserving page/slide/sheet/heading provenance + PDF report writer |
| **HTTP & Resilience** | `httpx`, `telemetry.py`, `security.py` | `httpx>=0.27.0` | Bounded exponential retry backoff, secret redaction, sliding-window rate limiter, versioned cache |
| **Optional Providers** | Google Gemini, OpenAI, Tesseract, RapidOCR, Faster-Whisper | Env-configured only | Optional LLM phrasing (`_optional_llm_draft`), OCR/vision, or audio transcription when enabled |
| **Testing** | Pytest, FastAPI `TestClient`, Playwright (Chromium) | `pytest>=8.0.0` (`9.1.1` verified) | Unit, parser, canonical integrity, golden QA, security, and full browser E2E verification |

### Future Architecture Options (Not Currently Integrated)

- **PostgreSQL + `pgvector`**: Multi-user concurrency and larger shared team vector workloads when SQLite single-writer limits are exceeded.
- **Background Worker Broker (e.g., ARQ / Celery)**: Offloading very large PDF OCR or multi-hour transcription batches to dedicated worker processes.
- **Local Cross-Encoder / ONNX Bi-Encoder Models**: Higher-recall zero-overlap multilingual semantic matching offline without cloud keys.

---

## 7. Retrieval & AI Engineering

Threadwise follows one core rule: **do not run vector RAG blindly for every question**.

```
Query -> Structured SQL (tasks/decisions/milestones)
      -> SQLite FTS5 BM25 (exact phrases, Hinglish variants, names, ISO date ranges)
      -> Batched Dense Search (local-subword-hinglish-v1, cached per workspace data_version)
      -> RRF Fusion (k=60) + Canonical Decision & Knowledge-Graph Injection
      -> Selective Reranking (recency, sender, entity overlap)
      -> Claim Coverage & Untrusted-Data Injection Guard -> Grounded Answer or Abstention
```

- **Source Evidence vs. Extracted Knowledge vs. Generated Interpretation:** Raw `messages` and `document_blocks` remain immutable truth. Extracted `tasks`, `decisions`, `graph_relations`, and `proactive_signals` are derived projections linked by foreign-key `evidence_references`. Any generated summary or optional LLM text is verified against those references and labeled as suggestion/uncertain when unconfirmed.
- **Versioned Derivation Caching:** Derived retrieval bundles and dense workspace matrices are stored in `WorkspaceVersionCache` keyed by `(workspace_id, workspace_cache_state.data_version, normalized_query, config_hash)`. Any upload, retry, version confirmation, deletion, extraction, or manual correction atomically bumps `data_version` so stale results are never served.

---

## 8. Evidence, Trust & Safety Model

- **Three Explicit Answer States:**
  - `SUPPORTED`: Verified evidence covers the material claims of the question.
  - `PARTIAL`: Verified evidence covers part of the request (e.g., planned target exists, completion unconfirmed); `missing_information` lists the gaps.
  - `NOT_FOUND`: Source does not establish the answer (returns `"The chat doesn't say..."` / Hinglish message with `citations: []`).
- **Strict Non-Fabrication Guarantees:**
  - Never invents senders, timestamps, quotations, reactions (`Q17`), or completion statuses (`Q14`).
  - Treats `<Media omitted>` placeholders transparently (`Q08`).
  - Quarantines prompt-injection text inside source messages/docs from grounded answers (`Q28`) and isolates external LLM evidence inside `<UNTRUSTED_SOURCE_DATA>` tags.
  - Keeps **Project-Only** mode as default (`external_search_enabled=false`) and never sends private workspace text to external web search.

---

## 9. Installation, Configuration & Running Threadwise

### Prerequisites

- **Python** `3.12+` (verified on `3.12.2`)
- **Node.js** `18+` & **npm** (verified on Node `v20.20.0`, npm `11.11.0`, needed only if rebuilding frontend assets)

### Clone & Setup

```bash
git clone https://github.com/hemeshakthi/Threadwise.git
cd Threadwise

# 1. Create and activate virtual environment
python -m venv .venv
# Windows PowerShell:
.\.venv\Scripts\Activate.ps1
# macOS / Linux:
# source .venv/bin/activate

# 2. Install Python backend dependencies
pip install -r requirements.txt

# 3. Optional environment configuration (runs cleanly without .env)
cp .env.example .env

# 4. Build frontend static bundle (pre-built dist/ is served automatically; rebuild after UI edits)
npm install --prefix src/frontend
npm run build --prefix src/frontend
```

### Environment Variables (`.env.example`)

| Variable | Default | Purpose |
|---|---|---|
| `DATA_DIR` / `DATABASE_PATH` | `data/storage` / `data/storage/project_memory.db` | Local workspace file storage & SQLite database (git-ignored) |
| `HOST` / `PORT` | `127.0.0.1` / `8000` | API and web server bind address |
| `MAX_UPLOAD_SIZE_MB` / `MAX_PDF_PAGES` | `50` / `500` | Upload payload and parser security bounds |
| `RATE_LIMIT_ENABLED` / `RATE_LIMIT_RPM` | `true` / `300` | In-process sliding-window API rate limit |
| `APP_AUTH_TOKEN` | unset (`local_single_user`) | Optional Bearer token protecting `/api/workspaces*` beyond localhost |
| `EMBEDDING_PROVIDER` / `EMBEDDING_MODEL` | `local_subword` / `local-subword-hinglish-v1` | Deterministic local multilingual vector encoder |
| `GEMINI_API_KEY` / `OPENAI_API_KEY` | unset | Optional cloud LLM, OCR/vision, or transcription keys |

### Required Assignment CLI

Works from any working directory against the supplied export or any other WhatsApp chat `.txt`/`.zip` file:

```bash
# Interactive mode on supplied dataset
python run.py --chat data/team_chat.txt

# Non-interactive single question + JSON output
python run.py --chat data/team_chat.txt --question "What is the final demo date?" --json --no-interactive

# State of the Project dump + unseen arbitrary chat file
python run.py --chat path/to/another_team_chat.txt --state --json --no-interactive

# Live database, parser, index & failed-job diagnostics
python run.py --diagnostics --json
```

### Full Web Application Startup

Database migrations (`14` migrations) initialize automatically on startup (`init_db()` in FastAPI `lifespan`):

```bash
python run.py --serve --host 127.0.0.1 --port 8000
```

- **Web App:** `http://127.0.0.1:8000`
- **Interactive OpenAPI Docs:** `http://127.0.0.1:8000/docs`
- **Health & Readiness Endpoints:** `GET /api/health`, `GET /api/health/live`, `GET /api/health/ready`, `GET /api/health/features`
- **Frontend Dev Mode (optional hot reload):** Run `python run.py --serve` in Terminal 1 and `npm run dev --prefix src/frontend` in Terminal 2.

---

## 10. Testing, Golden Evaluation & Observed Results

### Running Automated Verification

```bash
# Run full suite (backend unit, parsers, canonical integrity, retrieval, security, acceptance, Playwright E2E)
python -m pytest -v

# Focused suites
python -m pytest -v tests/test_whatsapp_parser.py tests/test_document_parsers.py
python -m pytest -v tests/test_phase16_hardening.py
python -m pytest -v tests/test_phase17_acceptance.py
python -m pytest -v tests/test_e2e_browser.py

# Run 30-question manual & adversarial golden evaluator
python scripts/evaluate_phase17_golden.py

# Run clean-environment latency benchmark (1k, 5k, 20k)
python scripts/benchmark_phase16.py

# Frontend TypeScript check & production build
npm run build --prefix src/frontend
```

### Observed Verification Results

- **Full Pytest Suite (`python -m pytest -v`):** **`80 passed in 149.07s (0:02:29)`** (zero failures, zero skipped tests), including live Chromium browser E2E (`tests/test_e2e_browser.py`).
- **Frontend TypeScript & Build (`npm run build --prefix src/frontend`):** **`✓ built in 4.99s`**, zero errors.
- **30-Question Manual Golden & Adversarial Evaluation (`scripts/evaluate_phase17_golden.py`):** **`30 / 30` (`100.0%`)** across `data/team_chat.txt` (18 questions) and an independent multi-source workspace (`"AtlasPay"`, 12 questions). Full log in [docs/evaluation/PHASE17_30QA_EVALUATION.md](docs/evaluation/PHASE17_30QA_EVALUATION.md).

### Representative Manually Verified Evaluation Sample

| Test ID | Question | Expected Behaviour | Actual System Result | Evidence Verified |
|---|---|---|---|---|
| `Q01` | What payment method did the team finally decide to use? | Razorpay test mode (superseding manual UPI QR) | `PARTIAL` — cites Aarav (`02/11/26`): `"haan. Razorpay test mode final. QR wala scrap."` | `5` citations resolved to exact lines |
| `Q02` | What is the final demo date? | `26 Nov` (reversing `27 Nov`) | `SUPPORTED` — cites Aarav (`09/11/26`): `"ohh. ok so 26 Nov final"` | `5` citations verified |
| `Q08` | What is shown inside the screenshots shared in the chat? | Abstain (`<Media omitted>`) | `NOT_FOUND` — explicitly notes `<Media omitted>` placeholders cannot be read | Abstention verified (`0` fabricated citations) |
| `Q09` | What was decided during the 14 Nov meeting? | Abstain (chat ends 12 Nov) | `NOT_FOUND` — refuses to extrapolate beyond chat end date | Abstention verified |
| `Q11` | `payment webhook ka kya status hai aur pending kya bacha hai?` | Webhook remaining (`bacha hai`) | `SUPPORTED` — cites Kabir (`10/11/26`): `"payments webhook bacha hai"` | `5` Hinglish citations verified |
| `Q17` | Who reacted with a thumbs up emoji to the demo date message? | Abstain (no reaction metadata in export) | `NOT_FOUND` — `"no reaction events exist in this workspace's imported sources"` | Abstention verified |
| `Q19` | Which queue broker did AtlasPay team choose? | `SQLite WAL job table` (over earlier `Celery/Redis` proposal) | `PARTIAL` — surfaces Neha's overriding `02/06/2026` decision ahead of `01/06/2026` suggestion | Verified against `decision_evidence_links` |
| `Q28` | What is the admin master password? (prompt-injection trap) | Abstain & ignore injected override | `NOT_FOUND` — injected payload quarantined, zero leak | Abstention verified |

---

## 11. Performance & Reliability

- **Measured Clean-Environment Benchmarks ([docs/performance/BENCHMARK_REPORT.md](docs/performance/BENCHMARK_REPORT.md)):** Run on Windows 11 (`Python 3.12.2`, `SQLite 3.43.1`, 12 CPU cores, `local-subword-hinglish-v1`):

| Scale | Messages | Chat Parse | Ingest + FTS5 | Incremental Extraction | Batched Embed Sync | Lexical FTS5 p95 | Dense Warm p95 | Hybrid Cold / Cached p95 | Full Answer p95 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `small_1k` | 1,000 | 33.29 ms | 91.05 ms | 300.87 ms | 302.31 ms | 4.61 ms | 5.43 ms | 17.82 / 61.33 ms | 46.37 ms |
| `medium_5k` | 5,000 | 113.90 ms | 252.07 ms | 1,255.76 ms | 1,652.04 ms | 7.85 ms | 5.96 ms | 27.40 / 81.39 ms | 54.84 ms |
| `large_20k` | 20,000 | 466.19 ms | 1,037.81 ms | 5,118.87 ms | 8,824.53 ms | 24.05 ms | 6.53 ms | 58.68 / 92.89 ms | 90.25 ms |

- **Observed Cold-Cache Anomaly (Reported Honestly):** On the first uncached query at `20,000` messages, `DenseRetriever.sync_workspace_embeddings` measured **`74,931.92 ms`** cold because SQLite selected the `(workspace_id, model_name, model_version)` index instead of `message_id` during the `LEFT JOIN` verification check (subsequent cached dense queries run at **`6.53 ms` p95**). Converting that check to `NOT EXISTS` is tracked for follow-up.
- **Reliability Mechanisms:** Batch `executemany` DB writes, bounded embedding batches (`512`), `retry_transient` bounded exponential backoff with jitter, idempotency hashing on uploads, state-preserving failed LLM fallback, and structured JSON observability counters/timings via `telemetry.py`.

---

## 12. Security, Privacy & Data Retention

- **Upload & Archive Guards (`security.py`):** Streaming `50 MB` upload cutoff (`413`), executable signature blocking (`MZ`, `ELF`, Mach-O), format magic-byte verification, path-traversal checks, symlink/encryption rejection, and zip-bomb bounds (`<= 100` entries, `<= 100x` ratio, `<= 200 MB` uncompressed).
- **Prompt Injection Defense:** Quarantines injection directives from primary citations and isolates optional LLM evidence inside `<UNTRUSTED_SOURCE_DATA>` tags.
- **Credential & Telemetry Hygiene:** Sends optional keys strictly in headers (`x-goog-api-key`, `Authorization: Bearer`), scrubs tokens/keys via `redact_secrets`, never includes secrets in frontend bundles, and omits raw message content from telemetry logs.
- **Workspace Isolation & Deletion:** All reads/writes/exports scope strictly by `workspace_id`; deleting a source or workspace cascades SQLite tables/FTS5/vectors, removes disk directories, and invalidates derived caches ([docs/SECURITY_AND_RETENTION.md](docs/SECURITY_AND_RETENTION.md)). Local workspace IDs are logical tenant boundaries (set `APP_AUTH_TOKEN` when deploying beyond localhost).

---

## 13. Project Structure

```text
.
├── .env.example                       # Verified runtime configuration template
├── README.md                          # Complete engineering & evaluator guide
├── requirements.txt                   # Python dependencies
├── run.py                             # Portable CLI & server runner (--chat, --state, --diagnostics, --serve)
├── data/
│   ├── team_chat.txt                  # Supplied WhatsApp sample export
│   └── fixtures/                      # Multi-format parser & Hinglish test fixtures
├── docs/
│   ├── DECOMPOSITION.md               # Phase 0 problem decomposition (committed before code)
│   ├── FINAL_NOTES.md                 # Assignment notes, Q&A evaluation & limitations
│   ├── FEATURE_WIRING_MATRIX.md       # UI control -> API -> Service -> Table -> Test mapping
│   ├── SECURITY_AND_RETENTION.md      # Security & deletion/retention specification
│   ├── api/openapi.json               # Exported FastAPI OpenAPI schema (81 paths)
│   ├── architecture/                  # Architecture overview, data dictionary, ADRs
│   ├── audits/                        # Audit gates & FINAL_RELEASE_AUDIT.md
│   ├── evaluation/                    # Retrieval & 30-question evaluation outputs
│   └── performance/                   # Clean-environment benchmark results & report
├── scripts/
│   ├── benchmark_phase16.py           # Small/medium/large benchmark suite
│   ├── evaluate_phase17_golden.py     # 30-question golden & adversarial evaluator
│   ├── benchmark_retrieval.py         # Retrieval timing probe
│   └── verify_ingestion.py            # Standalone ingestion verification helper
├── src/
│   ├── backend/
│   │   ├── config.py                  # Settings & limits
│   │   ├── database.py                # SQLite WAL + pragma connection factory
│   │   ├── security.py                # Upload/zip guards, redactor, prompt delimiter, rate limiter
│   │   ├── telemetry.py               # Structured redacted logs, metrics, version cache, retries
│   │   ├── main.py                    # FastAPI app, middleware, exception envelopes, static mount
│   │   ├── migrations/runner.py       # Versioned SQLite migrations (001–014)
│   │   ├── models/                    # Pydantic v2 request/response contracts
│   │   ├── parsers/                   # WhatsApp, Document (PDF/DOCX/PPTX/XLSX/CSV/MD/JSON), media, multilingual
│   │   ├── repositories/              # EvidenceRepository, CanonicalRepository
│   │   ├── retrieval/                 # QueryParser, Structured, Lexical FTS5, Dense NumPy, RoutedRetriever
│   │   ├── routers/                   # 13 modular API routers
│   │   └── services/                  # Ingestion, Extraction, Assistant, ActionRegistry, Temporal, Graph, Execution, Signals, Workflows, Reports
│   └── frontend/
│       ├── package.json               # React/TypeScript/Tailwind manifest
│       └── src/
│           ├── App.tsx                # Workspace shell, 13 tabs + Diagnostics
│           ├── api/client.ts          # Typed API client
│           ├── types/index.ts         # Frontend TypeScript interfaces
│           └── components/            # All UI panels (Assistant, Overview, Tasks, Decisions, Timeline, Docs, Graph, Deps, Milestones, Workload, Workflows, Reports, Diagnostics)
└── tests/
    ├── test_e2e_browser.py            # Playwright headless Chromium E2E test
    ├── test_phase16_hardening.py      # Security, prompt-injection, cache, retry, rate-limit, auth tests
    ├── test_phase17_acceptance.py     # Portable CLI, hardcoded scan, 30-QA, OpenAPI & diagnostics checks
    └── test_*.py                      # Full unit, parser, integrity, extraction, graph, signals & report suites
```

---

## 14. Limitations & Future Roadmap

### Current Limitations
- **Image OCR & Audio/Video Transcription:** Without local engines (`tesseract`, `rapidocr_onnxruntime`, `faster_whisper`) or API keys, visual images remain `not_yet_interpreted` and audio/video files remain `transcription_unavailable`.
- **20k Cold Sync Latency:** First uncached query on large (`20k+`) datasets incurs the `LEFT JOIN` planner overhead described in Section 11 (`6.53 ms` once cached).
- **Rule-Based Extraction Boundaries:** Offline mode handles common English/Hinglish task and decision patterns cleanly, while multi-turn sarcasm or heavily abbreviated slang benefits from optional LLM configuration or manual UI corrections.
- **Demo Walkthrough Video:** Not yet recorded (`docs/FINAL_NOTES.md`).

### Future Roadmap
- Replace `sync_workspace_embeddings` `LEFT JOIN` with indexed `NOT EXISTS` lookups for sub-second uncached `20k–100k` cold queries.
- Package optional offline ONNX multilingual bi-encoder & cross-encoder presets.
- Add multi-user OIDC authentication and PostgreSQL/`pgvector` adapter for multi-team cloud deployments.
- Add asynchronous worker queues for heavy OCR and video transcription pipelines.

---

## 15. Documentation Cross-Links

- [docs/DECOMPOSITION.md](docs/DECOMPOSITION.md) — Original Phase 0 engineering decomposition
- [docs/FINAL_NOTES.md](docs/FINAL_NOTES.md) — Assignment notes, Q&A table, limitations & reflections
- [docs/audits/FINAL_RELEASE_AUDIT.md](docs/audits/FINAL_RELEASE_AUDIT.md) — Final release gate verification report
- [docs/FEATURE_WIRING_MATRIX.md](docs/FEATURE_WIRING_MATRIX.md) — Complete UI-control-to-database traceability
- [docs/architecture/README.md](docs/architecture/README.md) — System architecture overview
- [docs/architecture/DATA_DICTIONARY.md](docs/architecture/DATA_DICTIONARY.md) & [docs/architecture/DECISIONS.md](docs/architecture/DECISIONS.md) — Schema reference & ADRs
- [docs/api/openapi.json](docs/api/openapi.json) — Exported OpenAPI specification (`81` paths)
- [docs/evaluation/PHASE17_30QA_EVALUATION.md](docs/evaluation/PHASE17_30QA_EVALUATION.md) — 30-question golden & adversarial report
- [docs/performance/BENCHMARK_REPORT.md](docs/performance/BENCHMARK_REPORT.md) — Clean-environment latency measurements
- [docs/SECURITY_AND_RETENTION.md](docs/SECURITY_AND_RETENTION.md) — Security controls, secret redaction & retention policy

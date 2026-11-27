# Threadwise — [Watch Demo Video](https://www.loom.com/share/8604bbf2d2fb46e2bb217405cc0238d6)

**Team Intelligence Platform** | **Your team's conversations become its collective intelligence.**

Threadwise turns unstructured team chats, WhatsApp exports, and project documents into a persistent, time-aware, evidence-backed intelligence system. Instead of acting like a stateless chatbot that pulls isolated messages out of context, Threadwise tracks how tasks, owners, deadlines, blockers, technical architecture, and decisions evolve over time — answering questions in English and Hinglish with exact source citations and refusing to guess when the evidence isn't there.

## Assignment Deliverables

- **Demo Video:** [https://www.loom.com/share/8604bbf2d2fb46e2bb217405cc0238d6](https://www.loom.com/share/8604bbf2d2fb46e2bb217405cc0238d6)
- **Public GitHub Repository:** [`https://github.com/hemeshakthi/Threadwise`](https://github.com/hemeshakthi/Threadwise) with incremental commit history across all development phases (`git log --oneline`).
- **Task Decomposition:** [docs/DECOMPOSITION.md](docs/DECOMPOSITION.md) completed and committed before writing any implementation code.
- **Working Implementation:** Run directly on any WhatsApp chat via `python run.py --chat path/to/chat.txt` or launch the full web application via `python run.py --serve`.
- **Testing & Documentation:** Manually worked-out test questions, evaluation scores, and limitations documented in [docs/FINAL_NOTES.md](docs/FINAL_NOTES.md).

## Quick Execution Commands

```bash
# 1. Clone & install
git clone https://github.com/hemeshakthi/Threadwise.git
cd Threadwise
pip install -r requirements.txt
npm install --prefix src/frontend && npm run build --prefix src/frontend

# 2. Run CLI against the supplied chat or any unseen WhatsApp export
python run.py --chat data/team_chat.txt
python run.py --chat data/team_chat.txt --state --question "What is the latest payment decision?" --json --no-interactive
python run.py --chat path/to/any_chat.txt

# 3. Launch the full Web Application & REST API (http://127.0.0.1:8000)
python run.py --serve --host 127.0.0.1 --port 8000

# 4. Run diagnostics or full automated test suite
python run.py --diagnostics --json
python -m pytest -v
```

---

## Table of Contents

1. [The Problem Statement](#1-the-problem-statement)
2. [Core Platform Capabilities](#2-core-platform-capabilities)
3. [All 12 Specialized Intelligence Features](#3-all-12-specialized-intelligence-features)
4. [Architecture Diagrams](#4-architecture-diagrams)
5. [Technology Stack](#5-technology-stack)
6. [Retrieval, Trust & Safety Model](#6-retrieval-trust--safety-model)
7. [Installation, Configuration & Running](#7-installation-configuration--running)
8. [Testing, Evaluation & Performance](#8-testing-evaluation--performance)
9. [Security & Data Privacy](#9-security--data-privacy)
10. [Limitations & Roadmap](#10-limitations--roadmap)
11. [Documentation](#11-documentation)

---

## 1. The Problem Statement

Software and project teams run on long, noisy chat threads full of:

- Casual brainstorming mixed with binding engineering and deadline decisions
- Ownership handoffs, delegation requests, and unassigned open tasks
- Deadline preponements, postponements, typo fixes, and reversed technical choices
- Code-mixed **English and Hinglish** updates (`"payments webhook bacha hai"`, `"QR wala scrap"`)
- Blockers, `<Media omitted>` markers, deleted messages, and unconfirmed completion claims

A standard vector-RAG chatbot fails here because similarity search cannot distinguish a rejected early idea from today's active decision, cannot separate a missed target date from confirmed completion, and often guesses owners or answers instead of saying *"The chat doesn't say"*. Threadwise solves this by converting unstructured conversations and project files into structured, historical, source-linked intelligence.

---

## 2. Core Platform Capabilities

### Universal AI Assistant
Ask anything in natural English or Hinglish from one unified chat interface. Without needing to pick tools or databases manually, users can query conversations, tasks, decisions, historical dates, uploaded documents, architecture components, blockers, and project risks — or trigger one-click **Quick Actions** directly from the chat bar. Every answer reports whether it is **Supported**, **Partial**, or **Not Found**, links every claim back to clickable evidence cards, preserves follow-up context across turns, and lets users flag wrong answers or wrong citations.

### Conversation Intelligence
Reads Android and iOS WhatsApp exports (`.txt` or `.zip`), including 12h/24h dates, multiline messages, edited/deleted markers, BOM characters, and ambiguous date-format warnings. Understands Hinglish and English naturally, filters by sender, topic, source file, or date range, preserves original verbatim messages alongside normalized text, and refuses to fabricate contents of `<Media omitted>` attachments or absent reactions.

### Task Intelligence
Automatically extracts tasks and tracks distinct execution states: **Proposed**, **Unassigned**, **Assigned**, **In Progress**, **Blocked**, **Completion Unconfirmed**, **Completed**, and **Unknown**. Reconstructs full task assignment history over time, highlights explicitly unassigned work, supports audited manual corrections that survive re-extraction, and never equates silence or a passed deadline with completion.

### Decision Intelligence
Captures **Proposed**, **Confirmed**, and **Superseded** decisions alongside who proposed them, who agreed, and any stated reason for change. Keeps complete revision history rather than overwriting old decisions, and prioritizes confirmed superseding choices over earlier rejected proposals when answering questions.

### Project Timeline & Time Travel
Explore the full project chronology from earliest to latest event, filter by language/topic/sender/date range, inspect reconstructed state **as of any past date and time**, and run side-by-side before/after state comparisons to see exactly what changed after a given date.

### Multimodal Project Knowledge
Ingest and search across multiple formats beyond chat:
- **Implemented & Verified:** WhatsApp `.txt`/`.zip`, `.pdf` (page + paragraph), `.docx` (heading + paragraph), `.pptx` (slide + speaker notes), `.xlsx`/`.xls`/`.csv` (sheet + cell/row range), `.md`, `.json`, and `.txt` — with SHA-256 versioning, duplicate detection, ambiguous version-order warnings, search, and version-to-version diff comparison.
- **Provider-Gated (Safe Unavailable State by Default):** Images (`.png`, `.jpg`, `.jpeg`, `.webp`) and audio/video (`.mp3`, `.wav`, `.m4a`, `.ogg`, `.mp4`, `.webm`) are validated and version-stored cleanly; OCR/vision and speech-to-text run only when a real configured local engine or cloud API key is present, and otherwise stay explicitly marked un-interpreted/unsearchable rather than fabricated.

### Proactive Project Intelligence
Scans project state to flag actionable issues with explanations and source citations: unassigned tasks, owner/deadline conflicts, blocked dependency chains, overdue unconfirmed milestones, repeated decision reversals, unanswered questions, undocumented repeated technical references, and stale data windows — plus Daily and Weekly Project Pulse summaries.

### Project Knowledge Graph & Team Intelligence
Builds an evidence-backed relational graph connecting People, Teams, Tasks, Decisions, Milestones, Documents, Modules, Services, APIs, Technologies, Requirements, Risks, and Topics. Uses cautious entity resolution (never silently auto-merging two people by name similarity) with audited manual merge/split controls, while always treating raw messages and documents as authoritative truth.

### Automated Project Briefings & Handover
Generates structured briefings (Daily/Weekly Pulse, Date-Range Summary, Meeting Recap, Project Handover, Decision History, Task Ownership, Milestones & Dependencies, Architecture Brief, and Onboarding), separates confirmed facts from unknowns and labeled recommendations, tracks real job progress, and exports downloadable **Markdown**, **PDF**, and **CSV** files.

---

## 3. All 12 Specialized Intelligence Features

1. **Smart Reply Suggestions:** Generates editable, context-grounded reply drafts for answering questions, explaining delays, requesting updates, confirming tasks, or clarifying ambiguity — reviewing every claim against source evidence while never fabricating promises or auto-sending messages.
2. **Meeting Preparation Assistant:** Builds structured meeting agendas directly from unresolved decisions, open/blocked tasks, upcoming milestones, dependencies, and unanswered questions, explaining why each item is on the agenda with source links.
3. **Discussion Thread Reconstruction:** Groups related messages across time into explicit reply links, quoted references, and inferred topic clusters (visibly distinguishing explicit replies from inferred groupings) with manual thread split/relink auditing.
4. **Multilingual Translation & Normalization:** Bridges English and Hinglish code-mixed text (`"baaki"`, `"khatam"`, `"kal tak"`) during indexing and Q&A while preserving original verbatim messages and offering on-demand translation toggles.
5. **Dependency Mapping:** Extracts `blocked by` / `depends on` prerequisite chains across tasks and milestones, detects circular dependencies cleanly for review instead of silently deleting edges, and tracks upstream/downstream impact.
6. **Workload & Responsibility Analysis:** Summarizes explicit current task ownership (active, blocked, completed, unconfirmed) per team member alongside unassigned queues and reassignment history — without ever confusing message count with productivity.
7. **Project Risk Prediction:** Detects at-risk milestones, blocked queues, ownership ambiguity, repeated reversals, and missed confirmations from project history, keeping evidence-backed facts clearly distinct from predicted risks.
8. **Milestone Tracking:** Tracks planned, confirmed, at-risk, blocked, completed, completion-unconfirmed, and unknown milestones, comparing original planned dates against confirmed changes.
9. **Document Version Comparison:** Diffs uploaded document versions side by side, highlighting added, removed, and modified sections alongside exact page/slide/sheet provenance and semantic shift cues (dates, numbers, status changes).
10. **Knowledge Gap Detection:** Finds unanswered team questions, missing owners/due dates, incomplete technical specs, and undocumented components while clearly separating missing records from proof of non-existence.
11. **Technical Architecture Intelligence:** Maps technologies, services, APIs, databases, modules, and architecture decisions across chats and documents, answering topology questions directly from verified graph edges.
12. **New Member Onboarding:** Generates role-tailored onboarding briefs covering project goals, team responsibilities, confirmed stack & architecture decisions, active blockers, open work, and a cited reading order.

---

## 4. Architecture Diagrams

### Diagram 1 — System Architecture (Current Implemented vs. Target Design)

```mermaid
flowchart TB
    User["User (Web Browser or CLI)"]

    subgraph Current["Current Implemented Architecture (Local-First Single Process)"]
        UI["React + TypeScript + Tailwind Web App"]
        API["FastAPI Security & Routing Layer (Rate Limit, Optional Token Auth, Request ID)"]
        Ingest["Upload Security Validator + Parsers + SHA-256 Versioning"]
        Orch["Universal Query Router & Evidence Verification Gate"]
        Engines["Intelligence Engines (Tasks, Decisions, Timeline, Graph, Dependencies, Signals, Workflows, Reports)"]
        Ret["Hybrid Retrieval (Structured SQL + FTS5 BM25 + Batched Dense Vectors + RRF + Versioned Cache)"]
        Store["SQLite WAL Database + Versioned Local File Storage"]
    end

    subgraph Target["Target Multi-Tenant Scale Extensions (Roadmap Only)"]
        PG["PostgreSQL + pgvector"]
        Workers["Distributed Async Workers"]
        SSO["Multi-User OIDC / RBAC"]
    end

    User --> UI --> API
    User -->|"python run.py --chat"| Ingest
    API --> Ingest --> Store
    API --> Orch --> Ret --> Store
    Orch --> Engines --> Store
    Current -. "Future migration path" .-> Target
```

### Diagram 2 — Data Ingestion & Validation Pipeline

```mermaid
flowchart LR
    Up["Upload Chat or Document"] --> Cap["Streaming Size Limit Check (413 if oversized)"]
    Cap --> Val["Security Check (Extension, MIME, Exec Signature, Magic Bytes, Path Traversal)"]
    Val -->|"Invalid"| Fail["Failed Status Logged + Safe Retry Option"]
    Val --> Hash["SHA-256 Hash Check"]
    Hash -->|"Exact duplicate"| Dup["Skip Re-Import (Idempotent Return)"]
    Hash -->|"New or updated version"| Zip["Zip-Slip & Zip-Bomb Inspection"]
    Zip --> Parse["Format Parser (WhatsApp / PDF / DOCX / PPTX / XLSX / CSV / MD / JSON / Media)"]
    Parse -->|"OCR/STT unavailable"| Unint["Store Safely as Un-Interpreted"]
    Parse --> Batch["Batched Persistence + FTS5 Indexing + Incremental Extraction"]
    Batch --> Inv["Invalidate Workspace Cache -> Ready"]
    Fail -.->|"Retry"| Parse
```

### Diagram 3 — Universal Query Routing

```mermaid
flowchart TD
    Q["User Question or Quick Action"] --> Quick{"Quick Action Command?"}
    Quick -->|"Yes"| Act["Execute Registered Workflow Action"]
    Quick -->|"No"| Parse["Resolve Follow-Up Context + Parse Intent, Dates, Senders & Negation"]
    Parse --> Cache{"Versioned Cache Hit?"}
    Cache -->|"Hit"| Guard["Grounding Check & Injection Quarantine"]
    Cache -->|"Miss"| R1["Structured State SQL"]
    Parse -->|"Miss"| R2["Full-Text FTS5 BM25"]
    Parse -->|"Miss"| R3["Dense Subword Matrix"]
    Parse -->|"Miss"| R4["Knowledge Graph & Confirmed Decisions"]
    R1 --> Fuse["RRF Fusion (k=60) + Selective Reranking"]
    R2 --> Fuse
    R3 --> Fuse
    R4 --> Fuse
    Fuse --> Guard
    Act --> Out["Evidence-Backed Answer (SUPPORTED / PARTIAL / NOT_FOUND) + Next Actions"]
    Guard --> Out
```

### Diagram 4 — Task and Decision Lifecycle

```mermaid
stateDiagram-v2
    [*] --> Proposed : Suggestion or open proposal
    Proposed --> Unassigned : Explicit unassigned marker
    Proposed --> Assigned : Accepted or delegated owner
    Unassigned --> Assigned : Owner accepts work
    Assigned --> InProgress : Work started / progress update
    InProgress --> Blocked : Blocker or unresolved dependency
    Blocked --> InProgress : Blocker cleared
    InProgress --> CompletionUnconfirmed : Target passed or pending without proof
    InProgress --> Completed : Explicit completion confirmed
    Proposed --> ConfirmedDecision : Final team agreement
    ConfirmedDecision --> SupersededDecision : Reversed or corrected later
    Assigned --> UserCorrected : Audited manual override
```

### Diagram 5 — Evidence-Backed Answer Generation & Abstention

```mermaid
flowchart LR
    Cand["Retrieved Candidates"] --> Clean["Quarantine Prompt-Injection Lines"]
    Clean --> Guards["Check <Media omitted> & Empty Reactions Guards"]
    Guards -->|"Media/Reaction absent"| NF1["Abstain (NOT_FOUND)"]
    Guards --> Cov["Verify Subject Coverage, Attributes & Cutoff Date"]
    Cov -->|"Missing evidence"| NF2["Abstain: The chat doesn't say"]
    Cov -->|"Incomplete / unconfirmed"| Part["Return PARTIAL + Missing Info Notes"]
    Cov -->|"Fully supported"| Sup["Return SUPPORTED + Exact Source Citations"]
```

### Diagram 6 — Deployment Architecture

```mermaid
flowchart TB
    Client["Web Browser / CLI Evaluator"]
    subgraph Runtime["Local Runtime Host"]
        Web["React Static Bundle + FastAPI API Server"]
        DB[("SQLite WAL Database + FTS5 Indexes")]
        Files[("Immutable Uploaded Sources & Report Exports")]
    end
    subgraph Optional["Optional Cloud Providers (Off by Default)"]
        Cloud["Gemini / OpenAI (Configured API Keys Only)"]
    end

    Client -->|"HTTP / CLI"| Web
    Web --> DB
    Web --> Files
    Web -. "Optional if API keys set" .-> Cloud
```

### Diagram 7 — Database Entity Relationship Overview

```mermaid
erDiagram
    WORKSPACES ||--o{ SOURCES : owns
    WORKSPACES ||--|| WORKSPACE_SETTINGS : configures
    WORKSPACES ||--|| WORKSPACE_CACHE_STATE : tracks_version
    SOURCES ||--o{ SOURCE_VERSIONS : versions
    SOURCES ||--o{ MESSAGES : contains
    SOURCES ||--o{ DOCUMENT_BLOCKS : extracts
    MESSAGES ||--o{ EVIDENCE_REFERENCES : anchors
    DOCUMENT_BLOCKS ||--o{ EVIDENCE_REFERENCES : anchors
    WORKSPACES ||--o{ TASKS : tracks
    TASKS ||--o{ TASK_EVENTS : history
    WORKSPACES ||--o{ DECISIONS : tracks
    DECISIONS ||--o{ DECISION_EVENTS : history
    WORKSPACES ||--o{ MILESTONES : schedules
    WORKSPACES ||--o{ DEPENDENCY_EDGES : links
    WORKSPACES ||--o{ ENTITIES : graphs
    ENTITIES ||--o{ GRAPH_RELATIONS : connects
    WORKSPACES ||--o{ PROACTIVE_SIGNALS : detects
    WORKSPACES ||--o{ QUERY_SESSIONS : stores
    QUERY_SESSIONS ||--o{ QUERY_TURNS : contains
    QUERY_TURNS ||--o{ ANSWERS : produces
    WORKSPACES ||--o{ REPORTS : generates
```

---

## 5. Technology Stack

| Layer | Technologies Used | Purpose |
|---|---|---|
| **Frontend** | React 18, TypeScript, Tailwind CSS, Lucide Icons, Vite | Interactive multi-tab workspace dashboard, universal chat UI, citation inspector, report exporter |
| **Backend & API** | Python 3.12, FastAPI, Uvicorn, Pydantic v2, pydantic-settings | REST API (`81` OpenAPI endpoints), request correlation, rate limiting, bearer auth gate, static UI hosting |
| **Database & Search** | SQLite (WAL mode, FTS5 BM25), `42` core tables + full-text indexes | ACID persistence, full-text keyword ranking, append-only task/decision history, versioned schema migrations |
| **Semantic Retrieval** | NumPy, `local-subword-hinglish-v1` (256d), RRF (`k=60`) | Zero-download English + Hinglish dense similarity scoring fused cleanly with SQL and FTS5 |
| **Document Parsing & Exports** | `pypdf`, `python-docx`, `python-pptx`, `openpyxl`, `Pillow`, CSV/JSON | Multi-format ingestion preserving page/slide/sheet/heading coordinates + downloadable MD/PDF/CSV reports |
| **Reliability & Observability** | `httpx`, structured redacted telemetry, exponential retry, version cache | Transient failure backoff, secret/private-text log scrubbing, instant cache invalidation on writes |
| **Verification** | Pytest, FastAPI TestClient, Playwright (Chromium) | Unit, parser, integrity, retrieval, security, golden acceptance, and headless browser E2E tests |

**Future Architecture Options (Design Only):** PostgreSQL + `pgvector` for multi-user scaling, dedicated background worker queues for heavy OCR/video batches, and local ONNX bi-encoder/cross-encoder presets.

---

## 6. Retrieval, Trust & Safety Model

Threadwise **never runs blind vector RAG on every query**:
- Current ownership/status queries hit **Structured SQL** projections first.
- Names, dates, and exact phrases hit **SQLite FTS5 BM25** indexes.
- Bilingual Hinglish paraphrases fuse **dense character-subword search** via **Reciprocal Rank Fusion** and selective reranking.
- Confirmed canonical decisions are linked back onto earlier proposals so updated decisions win cleanly over superseded chatter.

Every factual answer displays its exact verification state (**`SUPPORTED`**, **`PARTIAL`**, or **`NOT_FOUND`**), keeps **Project-Only** mode on by default without leaking workspace data to web search, and refuses to invent missing media, reactions, owners, dates, or completion proof.

---

## 7. Installation, Configuration & Running

### Prerequisites
- **Python 3.12+** (verified on `3.12.2`)
- **Node.js 18+ & npm** (verified on `v20.20.0` / `11.11.0`, required only when rebuilding the frontend UI)

### Complete Setup Commands

```bash
# 1. Clone repository
git clone https://github.com/hemeshakthi/Threadwise.git
cd Threadwise

# 2. Create & activate virtual environment
python -m venv .venv
# Windows PowerShell:
.\.venv\Scripts\Activate.ps1
# macOS / Linux:
# source .venv/bin/activate

# 3. Install Python dependencies
pip install -r requirements.txt

# 4. Optional environment setup (runs offline cleanly without .env)
cp .env.example .env

# 5. Build React frontend production bundle
npm install --prefix src/frontend
npm run build --prefix src/frontend
```

### Run Commands (CLI, Web Server, Dev Mode & Health Checks)

```bash
# Run CLI interactively against any WhatsApp export (works from any working directory)
python run.py --chat data/team_chat.txt
python run.py --chat /path/to/any_chat.txt

# Ask a question & export Project State as JSON
python run.py --chat data/team_chat.txt --state --question "Who owns deployment?" --json --no-interactive

# Print live database, parser, index & job diagnostics
python run.py --diagnostics --json

# Start the Web App + API server (serves UI + API on port 8000)
python run.py --serve --host 127.0.0.1 --port 8000

# Optional development hot-reload mode (two terminals)
uvicorn src.backend.main:app --host 127.0.0.1 --port 8000 --reload
npm run dev --prefix src/frontend

# Verify server health & readiness
curl http://127.0.0.1:8000/api/health
curl http://127.0.0.1:8000/api/health/ready
curl http://127.0.0.1:8000/api/health/features
```

### Environment Variables (`.env.example`)
Runs 100% locally with zero keys. Optional overrides include `DATA_DIR`, `DATABASE_PATH`, `HOST`, `PORT`, `MAX_UPLOAD_SIZE_MB` (`50`), `MAX_PDF_PAGES` (`500`), `RATE_LIMIT_ENABLED`, `RATE_LIMIT_RPM` (`300`), `APP_AUTH_TOKEN` (optional Bearer protection when exposed beyond localhost), `GEMINI_API_KEY`, `OPENAI_API_KEY`, `OCR_ENGINE`, and `TRANSCRIPTION_PROVIDER`.

---

## 8. Testing, Evaluation & Performance

### Commands to Verify Everything

```bash
# Run full automated suite (unit, parsers, provenance, security, acceptance, Chromium E2E)
python -m pytest -v

# Evaluate 30 manually worked-out & adversarial questions across two workspaces
python scripts/evaluate_phase17_golden.py

# Run clean-environment latency benchmark across 1k, 5k & 20k messages
python scripts/benchmark_phase16.py
```

### Verified Results
- **Automated Test Suite (`python -m pytest -v`):** **`80 passed in 149.07s (0:02:29)`** (zero failures/skips, including Playwright browser E2E).
- **Frontend Production Build (`npm run build --prefix src/frontend`):** Passed in `4.99s` with zero TypeScript errors.
- **30-Question Manual & Adversarial Evaluation:** **`30 / 30` (`100.0%`)** covering direct facts, task owners, unassigned work, Hinglish queries, decision reversals, historical time-travel, PDF/Markdown docs, version diff, dependencies, architecture, risks, knowledge gaps, omitted media, absent PII, empty reactions, prompt-injection traps, and cross-workspace isolation ([docs/evaluation/PHASE17_30QA_EVALUATION.md](docs/evaluation/PHASE17_30QA_EVALUATION.md)).

### Measured Clean-Environment Benchmarks (Windows 11, Python 3.12.2, SQLite 3.43.1, 12 CPU Cores)

| Workload | Chat Parse | Ingest + FTS5 | Batched Embed Sync | Lexical FTS5 p95 | Dense Warm p95 | Hybrid Cold / Cached p95 | Full Answer p95 |
|---|---:|---:|---:|---:|---:|---:|---:|
| `1,000` messages | 33.29 ms | 91.05 ms | 302.31 ms | 4.61 ms | 5.43 ms | 17.82 / 61.33 ms | 46.37 ms |
| `5,000` messages | 113.90 ms | 252.07 ms | 1,652.04 ms | 7.85 ms | 5.96 ms | 27.40 / 81.39 ms | 54.84 ms |
| `20,000` messages | 466.19 ms | 1,037.81 ms | 8,824.53 ms | 24.05 ms | 6.53 ms | 58.68 / 92.89 ms | 90.25 ms |

*(Honest note: first uncached query on `20,000` messages measured `74,931.92 ms` cold before matrix caching took over at `6.53 ms` p95 due to SQLite index selection during embedding verification; replacing that join with `NOT EXISTS` is tracked for follow-up.)*

---

## 9. Security & Data Privacy

- **Upload & Archive Hardening:** Enforces streaming `50 MB` payload limits (`413`), executable signature blocking (`MZ`, `ELF`, Mach-O), magic-byte validation, path-traversal blocking, symlink/encryption rejection, and zip-bomb caps (`<= 100` entries, `<= 100x` compression ratio, `<= 200 MB` extracted).
- **Prompt Injection Defense:** Quarantines embedded injection lines from primary citations and isolates optional cloud LLM prompts inside `<UNTRUSTED_SOURCE_DATA>` tags.
- **Credential & Telemetry Privacy:** Sends optional API keys strictly in request headers (never URL query params or frontend bundles), scrubs keys/secrets and omits private chat text from structured logs, and rate-limits API endpoints via sliding-window throttling.
- **Workspace Isolation & Deletion:** Every database read/write/export and storage folder is scoped by `workspace_id`. Deleting a source or workspace cascades cleanly in SQLite, removes files on disk, and bumps cache version keys immediately. Set `APP_AUTH_TOKEN` when exposing beyond localhost.

---

## 10. Limitations & Roadmap

### Known Limitations
- **Image OCR & Audio/Video Transcription:** Require an external local engine (`tesseract`, `rapidocr_onnxruntime`, `faster_whisper`) or API key; when absent, binary media files stay safely stored and honestly marked unsearchable.
- **20k Cold Dense Verification:** First uncached dense check at `20k+` scale incurs cold join overhead before cached vector queries drop to `6.53 ms`.
- **Offline Extraction Boundaries:** Deterministic rule extraction handles standard English/Hinglish project patterns cleanly, while multi-turn sarcasm or heavily abbreviated slang benefits from UI review controls or an optional configured LLM.

### Roadmap
- Convert cold embedding verification joins to indexed `NOT EXISTS` probes for sub-second uncached `20k–100k` queries.
- Package optional offline ONNX multilingual bi-encoder & cross-encoder models.
- Add PostgreSQL/`pgvector`, asynchronous OCR/media worker queues, and multi-user OIDC authentication for shared cloud deployments.

---

## 11. Documentation

- [docs/DECOMPOSITION.md](docs/DECOMPOSITION.md) — Phase 0 task & architecture decomposition
- [docs/FINAL_NOTES.md](docs/FINAL_NOTES.md) — Run instructions, 12 + 30 Q&A results, demo video link, and reflections
- [docs/audits/FINAL_RELEASE_AUDIT.md](docs/audits/FINAL_RELEASE_AUDIT.md) — Final release readiness checklist & defect report
- [docs/architecture/README.md](docs/architecture/README.md) — System architecture & OpenAPI schema reference
- [docs/performance/BENCHMARK_REPORT.md](docs/performance/BENCHMARK_REPORT.md) — Clean-environment benchmark methodology & measurements
- [docs/SECURITY_AND_RETENTION.md](docs/SECURITY_AND_RETENTION.md) — Security controls & data retention specification

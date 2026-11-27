# Architecture Overview — Project Memory

Project Memory is a local-first, evidence-backed project intelligence system built with FastAPI, SQLite (WAL + FTS5 + recursive/relational tables), NumPy dense subword vectors, and a React + TypeScript + Tailwind frontend.

## System Diagram

```mermaid
flowchart LR
    U[WhatsApp .txt/.zip & Docs PDF/DOCX/PPTX/XLSX/CSV/MD/JSON/Images] --> S[Security Validator & Zip-Bomb Guard]
    S --> P[Parsers + SHA-256 Versioning]
    P --> DB[(SQLite WAL + FTS5 + Embeddings)]
    DB --> EXT[Extraction, Knowledge Graph & Dependency Engine]
    EXT --> SIG[Proactive Risks & Knowledge Gaps]
    Q[Universal Assistant & Quick Actions] --> AR[Central ActionRegistry]
    AR --> RET[Routed Retriever: Structured SQL + FTS5 + Dense + RRF + Cache]
    RET --> VER[Grounding Verifier & Strict Abstention Gate]
    VER --> UI[React UI + MD/PDF/CSV Reports]
```

## Core Subsystems

1. **Ingestion & Provenance (`src/backend/services/ingestion_service.py`, `src/backend/parsers/`)**
   - Validates extension allowlists, MIME hints, streaming upload limits (`50 MB` default), executable signatures, magic-byte file headers, zip-slip traversal, and zip-bomb ratios via [security.py](file:///c:/Users/Shakthi%20Vyas/Downloads/AI-Engineer-Task-main/AI-Engineer-Task-main/src/backend/security.py).
   - Stores immutable raw files per SHA-256 `SourceVersion` and records exact line ranges, PDF pages, DOCX headings, PPTX slides, and XLSX sheet ranges.
   - Marks image OCR and audio/video transcription explicitly as `not_yet_interpreted` / `transcription_unavailable` unless a real local engine (`tesseract`, `rapidocr_onnxruntime`, `faster_whisper`, `whisper`) or API key is configured.

2. **Canonical Event Store & Intelligence (`src/backend/repositories/canonical_repo.py`, `src/backend/services/`)**
   - Separates append-only `TaskEvent` / `DecisionEvent` / `AuditEvent` history from current projections and supports `as_of_date` time-travel reconstruction.
   - Builds a relational Knowledge Graph (`graph_entities`, `graph_relations`, audited merges/splits), DAG-checked dependency & milestone tracker, proactive risk/gap signals, and versioned briefing workflows (Smart Replies, Meeting Agendas, Onboarding Briefs, Reports + MD/PDF/CSV exports).

3. **Hybrid Retrieval, Caching & Grounded QA (`src/backend/retrieval/`, `src/backend/services/assistant_service.py`)**
   - Combines `StructuredRetriever` (SQL), `LexicalRetriever` (SQLite FTS5 BM25), and `DenseRetriever` (`local-subword-hinglish-v1` batched embeddings) with RRF fusion and selective reranking.
   - Quarantines prompt-injection strings and enforces `<UNTRUSTED_SOURCE_DATA>` fencing whenever an optional external LLM (`GEMINI_API_KEY`) is configured.
   - Uses SQLite-backed `workspace_cache_state` versioning ([telemetry.py](file:///c:/Users/Shakthi%20Vyas/Downloads/AI-Engineer-Task-main/AI-Engineer-Task-main/src/backend/telemetry.py)) so derived caches invalidate atomically on ingestion, extraction, correction, or deletion.

## Reference Artifacts
- [Data Dictionary](file:///c:/Users/Shakthi%20Vyas/Downloads/AI-Engineer-Task-main/AI-Engineer-Task-main/docs/architecture/DATA_DICTIONARY.md)
- [Architecture Decision Records](file:///c:/Users/Shakthi%20Vyas/Downloads/AI-Engineer-Task-main/AI-Engineer-Task-main/docs/architecture/DECISIONS.md)
- [OpenAPI Specification (81 paths)](file:///c:/Users/Shakthi%20Vyas/Downloads/AI-Engineer-Task-main/AI-Engineer-Task-main/docs/api/openapi.json)
- [Feature Wiring Matrix](file:///c:/Users/Shakthi%20Vyas/Downloads/AI-Engineer-Task-main/AI-Engineer-Task-main/docs/FEATURE_WIRING_MATRIX.md)
- [Security & Data Retention Policy](file:///c:/Users/Shakthi%20Vyas/Downloads/AI-Engineer-Task-main/AI-Engineer-Task-main/docs/SECURITY_AND_RETENTION.md)

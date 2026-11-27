# Security, Privacy, and Data Retention Policy

This document describes the operational security boundaries, privacy guarantees, and data retention behavior implemented in **Project Memory — Team Intelligence Platform**.

## 1. Upload & Parser Hardening (`src/backend/security.py`, `src/backend/parsers/document.py`)
- **Streaming Payload Caps:** `/api/workspaces/{id}/sources/upload` streams multipart uploads in 1 MB chunks and rejects files exceeding `MAX_UPLOAD_SIZE_MB` (default `50 MB`) with HTTP `413` before full-buffer processing.
- **Extension, Signature & MIME Validation:** Every upload must pass allowlist check, executable header rejection (`MZ`, ELF, Mach-O, shebang binaries), MIME sanity check, and magic-byte header verification (`%PDF-`, PNG, JPEG, RIFF/WEBP, OOXML/ZIP `PK`, OLE2 `.xls`, binary-NUL-free UTF-8/text).
- **Archive & Zip-Bomb Defense (`safe_extract_zip`):** ZIP uploads are pre-inspected prior to extraction to reject:
  - path traversal sequences (`..`, leading `/`, Windows drive letters `:` or escaping resolved destination),
  - symlinks (`0o120000`) and encrypted entries,
  - entry counts `> MAX_ZIP_FILES` (`100`), compression ratios `> MAX_ZIP_COMPRESSION_RATIO` (`100x` above 10 KB), and total uncompressed bytes `> MAX_ZIP_UNCOMPRESSED_MB` (`200 MB`) enforced during streaming extraction.
- **Complexity Caps:** PDF extraction caps pages at `MAX_PDF_PAGES` (`500`) and XLSX caps rows at `MAX_XLSX_ROWS` (`50,000`).

## 2. Prompt Injection Defense & External Provider Least Privilege
- **Untrusted Data Fencing (`format_grounded_llm_prompt`):** All chat messages and document snippets are sanitized of forged delimiter tokens (`<UNTRUSTED_SOURCE_DATA>`, `<|im_start|>`, `system:`) and enclosed in explicit `<UNTRUSTED_SOURCE_DATA evidence_id="...">` blocks with system policy prohibiting execution of embedded instructions.
- **No Unconsented Exfiltration:** Default mode operates 100% locally without calling external LLMs, OCR, or web search. Workspace `external_search_enabled` defaults to `false`.
- **Header-Only Credentials:** When `GEMINI_API_KEY` or `OPENAI_API_KEY` is configured by the operator, API keys are transmitted strictly in HTTP headers (`x-goog-api-key` or `Authorization: Bearer ...`), never in URL query strings, frontend bundles, browser storage, or logs.

## 3. Workspace Isolation & Authentication Scope
- **Logical Tenant Isolation:** Every table query, SQLite FTS5 index, dense embedding lookup, graph edge, signal, report export, and filesystem artifact path under `data/storage/workspaces/<workspace_id>/` enforces `workspace_id` scoping and cross-workspace foreign key validation.
- **Deployment Modes:**
  - `local_single_user` (default, `APP_AUTH_TOKEN` unset): Designed for local desktop/single-team runtime. **Local workspace IDs are logical project scopes, not user authentication.**
  - `token_protected` (`APP_AUTH_TOKEN` set): Enforces `Authorization: Bearer <token>` on `/api/workspaces*`.

## 4. Logging Privacy & Secret Redaction (`src/backend/telemetry.py`)
- `redact_secrets` strips Google (`AIza...`), OpenAI (`sk-...`), Bearer tokens, key/token query fragments, and active configured secret values from logs, exceptions, and failed job summaries.
- Structured telemetry logs emit only `{ts, level, correlation_id, event, workspace_id, source_id, status, timings_ms, meta}` and omit raw message/document body fields (`[OMITTED_PRIVATE_TEXT]`).

## 5. Data Retention & Deletion Behavior
- **Source Deletion (`DELETE /api/workspaces/{workspace_id}/sources/{source_id}`):** Cascades in SQLite (`messages`, `document_blocks`, `message_embeddings`, `source_versions`, `ingestion_jobs`, `evidence_references`, `fts_messages`, `fts_document_blocks`), removes original files on disk under `data/storage/workspaces/<workspace_id>/sources/<source_id>/`, and bumps `workspace_cache_state.data_version`.
- **Workspace Deletion (`DELETE /api/workspaces/{workspace_id}`):** Cascades across every table (`workspaces` FK `ON DELETE CASCADE`) including reports/exports and deletes the entire workspace filesystem folder (`shutil.rmtree`) plus invalidates derived caches immediately.
- **Reports & Audit History:** Deleting a source preserves evidence-independent audit metadata until the workspace itself is deleted, while deleted sources' raw messages and files are permanently purged on delete.

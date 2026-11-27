# Architectural Decision Records (ADRs)

**Product:** Project Memory — Team Intelligence Platform  
**Date:** 27 November 2026  

---

## ADR 001: Portable Architecture & Local Execution Baseline
* **Context:** The assignment mandates that the system run anywhere via `python run.py --chat path/to/chat.txt` without requiring external infrastructure (Docker, cloud vector databases, or paid API keys). At the same time, we need a modern responsive web workspace.
* **Decision:**
  - Standardize on Python 3.12 with **FastAPI** for API services and CLI integration.
  - Use built-in **SQLite with FTS5 (Full-Text Search)** as the primary persistence engine. This requires no installation, has zero external service dependencies, and is blazingly fast on local machines.
  - Implement a clean service layer pattern so that an external database (e.g. PostgreSQL) or vector engine (e.g. Qdrant) can be swapped in via config without modifying domain logic.
* **Consequences:** Standalone CLI works out-of-the-box on clean environments; API and web UI share the exact same domain services.

---

## ADR 002: Deterministic Universal Parser Before AI
* **Context:** Raw WhatsApp exports vary across iOS, Android, 12h/24h timestamps, and contain multiline text, system events, deleted/edited messages, and media placeholders. Feeding raw chat unparsed into an LLM causes hallucinated citations and missed continuation lines.
* **Decision:**
  - Build a deterministic regex parser that extracts line-accurate `ChatMessage` records (`line_start`, `line_end`, `raw_timestamp`, `sender`, `text`, `message_type`).
  - Store original file bytes alongside the parsed database records for complete provenance.
  - Reject or warn on unparseable lines rather than silently dropping or modifying them.
* **Consequences:** Every downstream citation is backed by physical line numbers in the original file.

---

## ADR 003: Multi-Format Document Ingestion Strategy
* **Context:** Real projects contain documents (PDF, DOCX, PPTX, Excel spreadsheets, Markdown).
* **Decision:**
  - Ingest unstructured and semi-structured documents with page/slide/sheet/cell coordinates preserved.
  - Use `pypdf` for PDFs, `python-docx` for Word documents, `python-pptx` for Slide decks, and `openpyxl`/`pandas` for Excel sheets and CSVs.
  - If vision/OCR is unconfigured for raster images, mark as `needs_vision_provider` rather than faking text extraction.
* **Consequences:** All document references retain physical coordinates (Page 2, Slide 5, Sheet 'Budget', Cell B4).

---

## ADR 004: Workspace & Source Lifecycle Idempotency
* **Context:** Users or automated processes may re-upload the same WhatsApp export or updated documents. Duplicate messages distort counts, search scores, and event sourcing.
* **Decision:**
  - Compute SHA-256 hashes of all uploaded files.
  - Enforce idempotency: re-uploading an identical file in the same workspace detects the matching content hash and returns the existing source without creating duplicate database records.
  - A modified file receives a new source version.
* **Consequences:** Ingestion is safe, idempotent, and prevents database bloat.

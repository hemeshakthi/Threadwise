# Project Memory — Team Intelligence Platform

**Project Memory** is an offline-capable, evidence-first project intelligence application that turns messy WhatsApp exports (English & Hinglish) and project documents into a verified workspace memory with strict citations, task/decision change history, timeline time-travel, knowledge graph exploration, dependency/milestone tracking, risk detection, and exportable reports.

---

## Architecture Overview

```mermaid
flowchart TD
    A[WhatsApp .txt/.zip + PDF/DOCX/PPTX/XLSX/CSV/MD/JSON] --> B[Upload Security & Zip-Bomb Validator]
    B --> C[Immutable Versioned Storage + Line/Page Provenance]
    C --> D[(SQLite WAL + FTS5 + Subword Vector Index)]
    D --> E[Tasks, Decisions, Knowledge Graph, Dependencies, Risks]
    F[Universal Chat / CLI / Quick Actions] --> G[Central ActionRegistry + Hybrid Retrieval]
    D --> G
    G --> H[Grounding Gate: SUPPORTED / PARTIAL / NOT_FOUND]
    H --> I[React Web UI & Exportable Reports MD/PDF/CSV]
```

See [docs/architecture/README.md](file:///c:/Users/Shakthi%20Vyas/Downloads/AI-Engineer-Task-main/AI-Engineer-Task-main/docs/architecture/README.md), [docs/FEATURE_WIRING_MATRIX.md](file:///c:/Users/Shakthi%20Vyas/Downloads/AI-Engineer-Task-main/AI-Engineer-Task-main/docs/FEATURE_WIRING_MATRIX.md), and [docs/api/openapi.json](file:///c:/Users/Shakthi%20Vyas/Downloads/AI-Engineer-Task-main/AI-Engineer-Task-main/docs/api/openapi.json).

---

## Supported Sources & Actual Limitations

| Source Category | Formats Supported | Actual Provenance & Limitations |
|---|---|---|
| **WhatsApp Exports** | `.txt`, `.zip` (single `.txt` extracted safely) | Preserves line ranges (`line_start`–`line_end`), sender, raw & parsed timestamps, edits/deletes, `<Media omitted>` flags. Visual media inside `<Media omitted>` is never fabricated. Ambiguous `DD/MM` vs `MM/DD` dates emit explicit warnings. |
| **Structured Documents** | `.pdf`, `.docx`, `.pptx`, `.xlsx`, `.xls`, `.csv`, `.md`, `.json`, `.txt` | Preserves PDF page/paragraph (max 500 pages), DOCX heading/paragraph, PPTX slide/notes, XLSX sheet/cell range (max 50k rows). Scanned image-only PDFs warn about non-extractable text. |
| **Images** | `.png`, `.jpg`, `.jpeg`, `.webp` | Validated cleanly via PIL + magic-byte checks. OCR/Vision runs **only** when a real local engine (`pytesseract` + `tesseract` binary or `rapidocr_onnxruntime`) or `GEMINI_API_KEY` is configured; otherwise stored safely as `not_yet_interpreted` (unsearchable). |
| **Audio / Video** | `.mp3`, `.wav`, `.m4a`, `.ogg`, `.mp4`, `.webm` | Transcription runs **only** when `faster_whisper`, `whisper`, or `OPENAI_API_KEY` is configured; otherwise stored cleanly as `transcription_unavailable`. |

---

## Installation & Environment Setup

Runs 100% locally in deterministic grounded mode with **zero API keys required**.

```bash
# 1. Create and activate a virtual environment
python -m venv .venv
# Windows PowerShell:
.\.venv\Scripts\Activate.ps1
# macOS / Linux:
# source .venv/bin/activate

# 2. Install backend dependencies
pip install -r requirements.txt

# 3. Optional: copy .env.example to .env to customize storage, rate limits, or optional API keys
cp .env.example .env

# 4. Build the React frontend bundle (pre-built under src/frontend/dist; rebuild if modifying UI)
npm install --prefix src/frontend
npm run build --prefix src/frontend
```

---

## Running the System

### 1. Required Portable CLI (works on any WhatsApp chat export from any directory)
```bash
python run.py --chat data/team_chat.txt
```

Ask a one-off question, print State of the Project, or emit structured JSON with citations:
```bash
python run.py --chat data/team_chat.txt --state --question "What is the latest payment decision?" --json --no-interactive
```

Run built-in live system/provider/index diagnostics:
```bash
python run.py --diagnostics --json
```

**Sample CLI Output:**
```text
[SUPPORTED] (Language: en, Confidence: 0.9)
------------------------------------------------------------
Confirmed final decision: ...

Evidence:
  - [02/11/26, 2:14 PM | Aarav | Line 52] haan. Razorpay test mode final. QR wala scrap.
------------------------------------------------------------
```

### 2. Full Web Application + REST API Server
```bash
python run.py --serve --host 127.0.0.1 --port 8000
```
Then open `http://127.0.0.1:8000` in your browser. Live OpenAPI docs are available at `http://127.0.0.1:8000/docs`.

**Workspace Tabs:** `Overview`, `AI Assistant` (with 9 central Quick Actions), `Source Ingestion & Messages`, `Tasks & Ownership`, `Decisions & History`, `Timeline & Time Travel`, `Graph & Architecture`, `Dependencies & Milestones`, `Workflows & Drafts`, `Briefings & Reports`, plus header `Diagnostics`.

---

## Data, Security & Privacy Behavior

- **Workspace Isolation & Local Auth Scope:** Workspaces isolate SQLite records, FTS5 indexes, dense vectors, exports, and files (`data/storage/workspaces/<id>/`) per workspace. In default `local_single_user` mode, workspace IDs enforce logical scoping (not multi-user auth). Setting `APP_AUTH_TOKEN` enables `Authorization: Bearer <token>` enforcement on `/api/workspaces*`.
- **Upload & Archive Hardening:** Rejects executable binaries (`MZ`, `ELF`, Mach-O), MIME/signature mismatches, path traversal, zip bombs (`>100x` ratio / `>200 MB` uncompressed), and oversize uploads (`413`).
- **Prompt Injection & Secret Redaction:** Wraps retrieved evidence in `<UNTRUSTED_SOURCE_DATA>` fences, quarantines embedded prompt-injection instruction lines from grounded answers, never puts provider keys in URLs or frontend code, and scrubs tokens/private text from structured logs.
- **Deletion:** Deleting a source or workspace cascades across SQLite tables/FTS5/embeddings, purges files from disk, and bumps `workspace_cache_state.data_version` immediately. See [docs/SECURITY_AND_RETENTION.md](file:///c:/Users/Shakthi%20Vyas/Downloads/AI-Engineer-Task-main/AI-Engineer-Task-main/docs/SECURITY_AND_RETENTION.md).

---

## Troubleshooting

- **Frontend shows stale UI or 404 on `/`**: Rebuild the static bundle with `npm run build --prefix src/frontend`, then restart `python run.py --serve`.
- **Image OCR or Audio transcription skipped**: Expected when no local engine (`tesseract` / `rapidocr` / `faster_whisper`) or API key is configured. Check live status via `python run.py --diagnostics` or the header `Diagnostics` tab.
- **Port 8000 already in use**: Launch with `python run.py --serve --port 8010`.
- **SQLite locked under parallel runs**: WAL mode and a `30s` busy timeout are enabled automatically in `src/backend/database.py`.

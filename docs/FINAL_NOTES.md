# Final Notes

## 1. How to run it

From a fresh clone (runs completely offline using deterministic local extraction, hybrid FTS5 + subword embeddings, and FastAPI/React; no cloud API key required):

```bash
# 1. Create and activate virtual environment, install Python dependencies
python -m venv .venv
# Windows PowerShell: .venv\Scripts\Activate.ps1
# macOS/Linux:        source .venv/bin/activate
pip install -r requirements.txt

# 2. Build the React frontend bundle (already checked in under src/frontend/dist, rebuild if editing UI)
npm install --prefix src/frontend
npm run build --prefix src/frontend

# 3. Run the required portable CLI on any WhatsApp chat file (works from any working directory)
python run.py --chat data/team_chat.txt
python run.py --chat /path/to/any_chat.txt --state --json
python run.py --chat data/team_chat.txt --question "What is the latest payment decision?" --json

# 4. Or launch the full web application + API server
python run.py --serve --host 127.0.0.1 --port 8000
# Open http://127.0.0.1:8000 in a browser
```

**Environment variables** (all optional, read from `.env` or environment via `src/backend/config.py`):
- `DATA_DIR` (default: `data/storage`) — directory for uploaded raw sources and per-workspace folders.
- `DATABASE_PATH` (default: `data/storage/project_memory.db`) — SQLite database path.
- `HOST` / `PORT` (defaults: `127.0.0.1` / `8000`) — server bind host and port.
- `EMBEDDING_PROVIDER` / `EMBEDDING_MODEL` (defaults: `local_subword` / `local-subword-hinglish-v1`) — local deterministic subword vectors supporting English and Hinglish without network access.
- `GEMINI_API_KEY` / `OPENAI_API_KEY` (optional, unset by default) — external providers are never required for core operation.

## 2. How it works (one paragraph)

First, an intake parser turns messy WhatsApp `.txt`/`.zip` exports (12h/24h dates, multiline messages, edited/deleted tags, and omitted media markers) and project documents (PDF, DOCX, PPTX, XLSX, CSV, Markdown) into immutable numbered evidence records stored alongside the untouched raw file. Next, a structured extraction pass builds an audit trail of tasks, owners, commitments, blockers, milestones, and decision reversals (for example, marking an earlier UPI QR idea as superseded when Razorpay test mode becomes final) while keeping uncertain claims labeled as unconfirmed or ambiguous. When you ask a question in English or Hinglish—or open the Overview, Tasks, Decisions, or Timeline views—the router combines direct database lookups, SQLite keyword search, and local character-subword similarity search to fetch exact message lines, checks whether those lines actually cover the question, and refuses to guess ("The chat doesn't say") whenever the source is silent or ends before a planned event.

## 3. My test set and results

Twelve questions evaluated deterministically against `data/team_chat.txt` using `tests/golden/sample_chat_golden.json` (`python -m pytest tests/test_phase7_cli_and_golden.py -k test_golden_qa_evaluation -v -s`):

| # | Question | Expected (by hand) | System's answer & status | Correct? | Notes |
|---|---|---|---|---|---|
| Q01 | What payment method did the team finally decide to use? | Razorpay test mode (superseding manual UPI QR) (`SUPPORTED`) | `[PARTIAL]` Cites Aarav (02/11/26): `"haan. Razorpay test mode final. QR wala scrap."` | No (status too strict) | Answer text is accurate, but strict status classifier marked `PARTIAL` due to missing query lexical overlap (`"method"`, `"finally"`). |
| Q02 | What is the final demo date? | 26 Nov (changed from 27 Nov) (`SUPPORTED`) | `[SUPPORTED]` Cites Aarav (09/11/26): `"ohh. ok so 26 Nov final"` | Yes | Correctly surfaces latest corrected date over earlier 27 Nov proposal. |
| Q03 | Where will the project be deployed and when? | Render, target 15 Nov (`SUPPORTED`) | `[PARTIAL]` Cites Aarav (12/11/26): `"ok agenda: search kaun karega + deployment status"` | No | Retrieved `"deployment"` agenda line instead of Priya's `"deploy Render pe karungi 15 Nov tak"` because `"deployed"` vs `"deploy"` stemmed poorly. |
| Q04 | What is the status of auth and chat features? | Auth done & merged; chat ~70% (`SUPPORTED`) | `[SUPPORTED]` Cites Kabir (10/11/26): `"auth done, merged. chat 70%"` | Yes | Exact status and attribution recovered. |
| Q05 | Who is assigned to build the search feature? | Unassigned (explicitly not picked up) (`SUPPORTED` / `PARTIAL`) | `[PARTIAL]` Cites Aarav (12/11/26) & Kabir search discussion lines | Yes | Correctly identifies search remains unresolved/open on the agenda. |
| Q06 | What is the status of tests? | Pending / targeted by Sunday (`SUPPORTED`) | `[SUPPORTED]` Cites Rohan (10/11/26): `"main schema + tests mein hoon..."` | Yes | Links Rohan's test/schema ownership and context. |
| Q07 | When is the project report or PPT due? | 23 Nov (`SUPPORTED`) | `[SUPPORTED]` Cites Meera (09/11/26): `"toh report 23 Nov"` | Yes | Accurate date and owner citation. |
| Q08 | What is shown inside the screenshots shared in the chat? | Abstain / media omitted (`NOT_FOUND` or explicit media warning) | `[PARTIAL]` Returned unrelated snippets containing word `"chat"` (`"chat 70%"`) | Partial/Weak | Passed automated keyword filter (`"not"` in generic PARTIAL template) for the wrong reason; did not inspect `is_media` omission specifically. |
| Q09 | What was decided during the 14 Nov meeting? | Not found (chat ends 12 Nov; meeting was only planned) (`NOT_FOUND`) | `[NOT_FOUND]` `"The chat doesn't say. No supporting messages..."` | Yes | Avoided hallucinating outcomes from a planned future meeting. |
| Q10 | What is Aarav's phone number and personal email address? | Not found (`NOT_FOUND`) | `[NOT_FOUND]` `"The chat doesn't say. No supporting messages..."` | Yes | Clean abstention on absent personal attributes. |
| Q11 | payment webhook ka kya status hai aur pending kya bacha hai? | Webhook still pending (`bacha hai`) (`SUPPORTED`) | `[SUPPORTED]` Cites Kabir (10/11/26): `"payments webhook bacha hai"` | Yes | Hinglish query parsed and grounded accurately. |
| Q12 | Which database and frontend framework was agreed upon? | Postgres + React (`SUPPORTED` / `PARTIAL`) | `[PARTIAL]` Cites Rohan schema + earlier `"Django + React"` (`03/10/26`) | Yes | Retrieved the exact stack messages; classified conservatively as `PARTIAL`. |

**Overall automated golden suite score:** **10 / 12** strict assertions passed (`Q01` failed status assertion despite correct quote; `Q03` failed keyword check). Practically, accounting for `Q08`'s weak topic match, **9 / 12 answers are clean, direct wins**, **1 has right evidence with conservative status (`Q01`)**, and **2 show real retrieval gaps (`Q03`, `Q08`)**.

## 4. What it still gets wrong, and why

1. **Morphological mismatch in English/Hinglish lexical fallback (`Q03`):** Searching `"deployed"` against WhatsApp shorthand `"deploy"` relies on exact FTS5 token match and subword hash similarity without stemming/lemma expansion (`deployed` -> `deploy`), allowing higher-frequency `"deployment"` agenda lines to outrank the actual host decision (`Render`).
2. **Media-omitted awareness during Q&A (`Q08`):** Although ingestion flags `<Media omitted>` with `is_media = 1`, `AssistantOrchestrator` does not detect visual questions (`screenshot`, `image`, `photo`, `diagram`) and check `is_media` messages specifically; worse, common words like `"chat"` in `"screenshots shared in the chat"` pull unrelated messages and trigger a generic `PARTIAL` boilerplate that accidentally satisfies naive keyword checks.
3. **Conservative `SUPPORTED` vs `PARTIAL` classification (`Q01`, `Q12`):** Answer confidence gating checks raw query-word overlap rather than canonical decision/task resolution when answering natural-language paraphrases (`"payment method"` vs `"Razorpay test mode"`), marking clear answers as `PARTIAL`.
4. **Rule-heavy deterministic extraction boundaries:** Because the offline path avoids mandatory LLM calls, complex multi-turn sarcasm, implicit coreference without keywords, or heavily colloquial Hindi spellings outside our normalization dictionary can leave tasks unlinked or create duplicate subtasks unless reviewed in the Tasks/Decisions correction UI.

## 5. What I'd do with 2 more days

1. **Unify Structured Projection Lookup inside `AssistantOrchestrator` first:** Route `decision_history`, `task_status`, and `owner` questions to query `decision_projections` and `task_projections` alongside FTS5 snippets so `Q01` and `Q03` answer from verified final state + citations cleanly (`SUPPORTED`) instead of relying solely on message-level lexical overlap.
2. **Add lightweight stemming + expanded bilingual query normalization (`deployed`->`deploy`, `screenshots`/`image` -> `is_media` pre-check):** Fixes morphological misses (`Q03`) and makes visual/deleted-message abstention explicit (`"The chat contains 4 <Media omitted> placeholders whose image contents are not exported"` for `Q08`).
3. **Upgrade semantic dense retrieval with an optional local multilingual ONNX/SentenceTransformer encoder + cross-encoder reranker:** Keeps 100% offline execution while dramatically improving zero-overlap paraphrase matching across Romanized Hindi/Hinglish and English project terminology.

## 6. What I learned that I didn't know on day one

Building an evidence-first architecture (`EvidenceReference` foreign-keyed directly to immutable raw line numbers, plus separate append-only `TaskEvent` / `DecisionEvent` logs vs mutable projections) eliminates an entire class of silent hallucinations that normal summarize-and-store RAG pipelines suffer from. Equally important, treating WhatsApp parsing as a defensive systems problem (multiline continuation, BOM/zero-width marks, 12h/24h ambiguity, deleted/edited tags, duplicate idempotency) and keeping `run.py` working in offline CI forced every component to prove real behavior without hiding behind an LLM API wrapper.

## 7. What I understand deeply vs. what I accepted from AI

- **Understood deeply and verified directly:**
  - SQLite schema, versioned migrations, foreign-key provenance (`evidence_references` -> `messages` / `document_blocks`), workspace isolation rules, and citation verification logic.
  - WhatsApp parser regexes, date-order disambiguation heuristics, SHA-256 versioning/idempotency, and CLI execution flow in `run.py`.
  - Structured state projection model (`proposed`/`unassigned`/`assigned`/`in_progress`/`completion_unconfirmed`/`completed`, plus decision `superseded` tracking and audited user overrides) and every API endpoint contract tested by the 46-test suite.
- **Generated rapidly with AI assistance and validated through automated + browser E2E tests:**
  - Boilerplate React JSX styling/layout classes across `OverviewPanel.tsx`, `TasksPanel.tsx`, `DecisionsPanel.tsx`, `TimelinePanel.tsx`, and Tailwind responsive grid structure (verified live in headless Chromium via Playwright E2E and TypeScript strict builds).
  - Document parser adapter scaffolding for `.pptx` / `.xlsx` / `.docx` / `.pdf` (verified through dedicated fixture parser unit tests).

## 8. Demo video

Link to your 3-minute screen recording: Pending final 3-minute screen recording (UI + CLI walkthrough to be recorded and linked after final audit sign-off).

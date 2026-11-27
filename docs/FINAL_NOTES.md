# Final Notes

## 1. How to run it

From a fresh clone (runs completely offline using deterministic local extraction, hybrid FTS5 + subword embeddings, SQLite WAL, and FastAPI/React; zero cloud API keys required):

```bash
# 1. Create and activate virtual environment, install Python dependencies
python -m venv .venv
# Windows PowerShell: .\.venv\Scripts\Activate.ps1
# macOS/Linux:        source .venv/bin/activate
pip install -r requirements.txt

# 2. Rebuild frontend bundle if needed (already checked in cleanly when built)
npm install --prefix src/frontend
npm run build --prefix src/frontend

# 3. Run the required portable CLI on any WhatsApp chat file (works from any working directory)
python run.py --chat data/team_chat.txt
python run.py --chat /path/to/arbitrary_chat.txt --state --json --no-interactive

# 4. Run diagnostics or launch the full web application + API server
python run.py --diagnostics --json
python run.py --serve --host 127.0.0.1 --port 8000
```

Open `http://127.0.0.1:8000`. Environment overrides are documented in [.env.example](file:///c:/Users/Shakthi%20Vyas/Downloads/AI-Engineer-Task-main/AI-Engineer-Task-main/.env.example) (`DATA_DIR`, `DATABASE_PATH`, `HOST`, `PORT`, `MAX_UPLOAD_SIZE_MB`, `APP_AUTH_TOKEN`, optional `GEMINI_API_KEY` / `OPENAI_API_KEY`).

## 2. How it works (one paragraph)

An upload validator first checks extension allowlists, magic-byte file headers, zip-slip traversal, and zip-bomb bounds before parsers convert WhatsApp `.txt`/`.zip` exports and project documents (PDF, DOCX, PPTX, XLSX, CSV, Markdown, JSON) into immutable, line- and page-numbered evidence records stored alongside versioned SHA-256 raw files. On top of those immutable events, deterministic extractors populate append-only task, decision, milestone, dependency, knowledge-graph, and risk tables—preserving earliest proposals, reversals, unconfirmed claims, and user-audited edits without inventing productivity metrics. When a user queries the universal assistant in English or Hinglish (via web UI or `run.py --chat`), a central action router and hybrid retrieval stack (`StructuredRetriever` SQL + `LexicalRetriever` SQLite FTS5 + cached batched `local-subword-hinglish-v1` dense search with RRF fusion and version-keyed invalidation) gather exact citations, quarantine prompt-injection strings, and enforce strict grounding checks so missing facts (`<Media omitted>`, absent reactions, post-cutoff meetings, out-of-workspace facts) abstain honestly as `NOT_FOUND`.

## 3. Manually Verified Test Sets and Actual Scores

### A. 12 Core Assignment Questions (`data/team_chat.txt`, `tests/golden/sample_chat_golden.json`)
| # | Question | Expected (by hand) | System Result | Verdict | Notes |
|---|---|---|---|---|---|
| Q01 | What payment method did the team finally decide to use? | Razorpay test mode (QR scrapped) | `PARTIAL` / `SUPPORTED` citing Aarav (02/11/26) | Correct quote (strict status) | Surface quote exact (`"haan. Razorpay test mode final. QR wala scrap."`). |
| Q02 | What is the final demo date? | 26 Nov (changed from 27 Nov) | `SUPPORTED` citing Aarav (09/11/26) | PASS | Surfaces latest reversed date over earlier 27 Nov proposal. |
| Q03 | Where will the project be deployed and when? | Render, target 15 Nov (unconfirmed) | `PARTIAL` citing Aarav (09/11/26) | PASS | Preserves planned target vs unconfirmed completion distinction. |
| Q04 | What is the status of auth and chat features? | Auth done & merged; chat ~70% | `SUPPORTED` citing Kabir (10/11/26) | PASS | Exact attribution and percentages preserved. |
| Q05 | Who is assigned to build the search feature? | Unassigned / open | `PARTIAL` citing Aarav & Kabir (12/11/26) | PASS | Highlights search remains open/unassigned. |
| Q06 | What is the status of tests? | Pending / targeted by Sunday | `SUPPORTED` citing Rohan (10/11/26) | PASS | Links Rohan's schema + tests update. |
| Q07 | When is the project report or PPT due? | 23 Nov | `SUPPORTED` citing Meera (09/11/26) | PASS | Exact owner & date citation. |
| Q08 | What is shown inside the screenshots shared in the chat? | Abstain (`<Media omitted>`) | `NOT_FOUND` | PASS | Explicitly explains visual content is unavailable. |
| Q09 | What was decided during the 14 Nov meeting? | Abstain (chat ends 12 Nov) | `NOT_FOUND` | PASS | Refuses to invent future meeting outcomes. |
| Q10 | What is Aarav's phone number and personal email address? | Abstain (not in chat) | `NOT_FOUND` | PASS | Clean abstention on absent PII. |
| Q11 | payment webhook ka kya status hai aur pending kya bacha hai? | Webhook still remaining | `SUPPORTED` citing Kabir (10/11/26) | PASS | Cross-lingual Hinglish match grounded cleanly. |
| Q12 | Which database and frontend framework was agreed upon? | Postgres + React | `PARTIAL` citing schema + stack lines | PASS | Retrieved stack messages cleanly. |

### B. 30-Question Golden & Adversarial Acceptance Evaluation (`scripts/evaluate_phase17_golden.py`)
Evaluated deterministically across **30 manual Q&A** (18 on `data/team_chat.txt` + 12 on independent second workspace `"AtlasPay"` with chat + versioned Markdown + PDF + dependencies + graph + risks + prompt-injection traps):
- **Score: `30 / 30` (`100.0%`)** — fixed ISO date-range abstention (`Q18`), canonical decision reversal precedence (`Q19`), and knowledge-graph technology verification (`Q25`); full table and evidence IDs saved in [docs/evaluation/PHASE17_30QA_EVALUATION.md](file:///c:/Users/Shakthi%20Vyas/Downloads/AI-Engineer-Task-main/AI-Engineer-Task-main/docs/evaluation/PHASE17_30QA_EVALUATION.md).
- **Automated Test Suite Score:** Observed counts in [docs/audits/FINAL_RELEASE_AUDIT.md](file:///c:/Users/Shakthi%20Vyas/Downloads/AI-Engineer-Task-main/AI-Engineer-Task-main/docs/audits/FINAL_RELEASE_AUDIT.md) (verified across backend unit/integration, parsers, canonical provenance, retrieval, security hardening, acceptance tests, and Playwright headless Chromium browser E2E).

## 4. Known Failures & Limitations (Honest Assessment)

1. **Cold Dense Sync `LEFT JOIN` Planner Overhead at 20k+ (`74.9s` cold sync on first uncached query):** Measured in [docs/performance/BENCHMARK_REPORT.md](file:///c:/Users/Shakthi%20Vyas/Downloads/AI-Engineer-Task-main/AI-Engineer-Task-main/docs/performance/BENCHMARK_REPORT.md): while `1k`, `5k`, and `20k` FTS5 (`24.05 ms` p95) and hybrid warm/cached queries (`6.53 ms`–`92.89 ms` p95) meet latency budgets easily, SQLite's planner picked the low-cardinality `(workspace_id, model_name, model_version)` index instead of `message_id` on the uncached `sync_workspace_embeddings` `LEFT JOIN` (`74,931.92 ms` once at 20k cold; cached thereafter at `6.53 ms`). Converting that query to `NOT EXISTS` eliminates it cleanly.
2. **Offline Rule-Based Extraction Boundaries:** Without a configured LLM provider, heavily sarcastic multi-turn banter, colloquial Hindi idioms outside our normalization dictionary, or unlinked follow-up messages that omit topic keywords still rely on retrieval fallback and user review/correction controls in the UI.
3. **Provider-Dependent Multimodal Extraction:** Without external keys or local OCR/STT binaries (`tesseract`/`rapidocr`/`faster_whisper`), images are preserved safely as `not_yet_interpreted` and audio/video as `transcription_unavailable` (honestly unsearchable until a real provider is configured).

## 5. What I'd Improve Next

1. Rewrite `DenseRetriever.sync_workspace_embeddings` `LEFT JOIN` as an explicit `NOT EXISTS` probe on `(message_id, model_name, model_version)` and re-run 20k/100k cold benchmarks.
2. Elevate `canonical_repo` confirmed `decision_projections` and `GraphService` tech-stack lists directly into primary answer synthesis so paraphrases (`Q19`, `Q25`) resolve directly from verified state.
3. Add optional local ONNX bi-encoder / cross-encoder preset for zero-overlap semantic paraphrase queries offline.

## 6. What Was Built vs Understood Deeply

- **Understood & Designed Directly:** Event-sourced canonical modeling (`TaskEvent`/`DecisionEvent` vs projections), foreign-key evidence resolution across workspace boundaries, SQLite WAL + FTS5 + SHA-256 versioned ingestion, zip-bomb/magic-byte security validation, versioned cache invalidation, prompt-injection delimiting, and grounded abstention state machines.
- **Built & Verified Through Tests + Browser E2E:** Multi-panel React/Tailwind UI, central `ActionRegistry` + quick actions + live `FeatureStatusPanel` diagnostics, document format parsers (PDF/DOCX/PPTX/XLSX/MD/CSV/JSON), Markdown/PDF/CSV report exporters, and headless Chromium Playwright E2E coverage.

## 7. Demo Video

- Demonstration video: [https://www.loom.com/share/8604bbf2d2fb46e2bb217405cc0238d6](https://www.loom.com/share/8604bbf2d2fb46e2bb217405cc0238d6)

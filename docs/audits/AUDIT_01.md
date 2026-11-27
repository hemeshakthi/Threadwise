# Audit Gate 1: Independent Foundation, Ingestion & Data-Integrity Audit

**Date:** 27 November 2026  
**Scope:** Phases 0–3 (Repository baseline, universal parsers, ingestion pipeline, canonical evidence foundation, migrations, API contracts, and frontend ingestion shell)  
**Pre-Audit Commit:** `9f694be`  

---

## 1. Executive Summary & Audit Checklist

| # | Audit Criterion | Status | Reproduction Command / Method | Notes |
|---|---|---|---|---|
| 1 | Inspect source tree, git history, dependencies, migrations, API contracts & tests | **PASS** | `git log --stat --reverse`; inspected `src/`, `tests/`, `docs/` | Identified missing `requirements.txt` (fixed). |
| 2a | Re-run DB migrations, backend startup, frontend build & all tests on clean temporary DBs | **PASS** | `python -m pytest -v`; `npm run build --prefix src/frontend`; `python run.py --serve --port 8011` | 23/23 pytest tests pass on isolated `tmp_path` DBs; Vite build succeeds; live HTTP `/api/health` & `/` return 200 OK. |
| 2b | Fresh blank Python virtualenv `pip install -r requirements.txt` run | **NOT TESTED** | — | Created `requirements.txt`; full clean venv installation not executed in this session (tested against host Python 3.12.2). |
| 3 | Verify `docs/DECOMPOSITION.md` committed before first code commit | **PASS** | `git log --stat --reverse` | `88da121` (`docs/DECOMPOSITION.md` alone) precedes `e98bc51` and `9f694be`. |
| 4 | Sample chat + unseen format fixtures (multiline, system, ambiguity, edited/deleted/media, Unicode, line numbers) | **PASS** | `python -m pytest tests/test_whatsapp_parser.py -v` | Fixed 2 critical/high parser bugs discovered during audit (see Section 2). |
| 5 | Re-import identical file (idempotent) + changed content (new `SourceVersion`) | **PASS** | `python -m pytest tests/test_canonical_integrity.py::test_source_versioning_and_idempotency -v` | Identical hash skips duplicate; modified bytes increment `version_number` to `2` while preserving `v1`. |
| 6 | Resolve $\ge 10$ distinct evidence IDs and verify against original source lines | **PASS** | `python -m pytest tests/test_canonical_integrity.py::test_resolve_ten_distinct_evidence_ids_against_source -v` | Tested 10 lines (`4, 12, 17, 33, 41, 49, 56, 71, 84, 90`) against raw `data/team_chat.txt`. |
| 7 | Cross-workspace access & invalid evidence ID rejection | **PASS** | `python -m pytest tests/test_canonical_integrity.py -k "isolation"` | Workspace B returns `404` on Workspace A's sources, messages, and evidence IDs; bad spans/IDs raise `ValueError`. |
| 8 | Search UI & backend for fake buttons, empty handlers, canned data, swallowed errors, sample facts & secrets | **PASS** | Recursive regex audit across `src/` | Fixed 3 issues found (`client.ts` error envelope, swallowed errors in `App.tsx`/`SourceList.tsx`, placeholder `"CampusCart"` in `WorkspaceSelector.tsx`). |
| 9 | Verify no parser assumes supplied group members or dates | **PASS** | Code inspection of `src/backend/parsers/` + unseen chat tests | Zero hardcoded names/dates in parser logic; dynamic date order & Unicode sender tests pass. |

---

## 2. Findings Discovered & Resolved

### Finding 1 — [CRITICAL] Timestamps with Seconds Failed to Parse (`WhatsAppParser`)
- **File & Line:** `src/backend/parsers/whatsapp.py:82` (pre-audit)
- **Cause:** The condition `len(time_str.split(":")[1].split()[0]) == 2 and not ":" in time_str.split(":")[1]` evaluated `True` for `9:14:10 PM` (because the middle segment `14` has length 2 and no colon), causing `datetime.strptime` to apply `"%I:%M %p"` instead of `"%I:%M:%S %p"`. The exception was silently swallowed, leaving `parsed_timestamp = None` (`Timeline: N/A to N/A` on `sample_chat_ios.txt`).
- **Fix:** Replaced with explicit `has_seconds = (time_str.count(":") == 2)` check and added parser warning emission if timestamp parsing ever fails.
- **Verification:** Re-ran `python run.py --chat data/fixtures/sample_chat_ios.txt` (now reports `2026-10-03T21:14:10 to 2026-10-03T21:20:00`) and added timestamp assertions to `test_parse_ios_bracket_format`.

### Finding 2 — [HIGH] Normal User Messages Misclassified as System Events (`WhatsAppParser`)
- **File & Line:** `src/backend/parsers/whatsapp.py:165, 222` (pre-audit)
- **Cause:** `SYSTEM_MARKERS` contained `"left"` and `"added "`, and `finalize_current()` checked `any(m in text for m in self.SYSTEM_MARKERS)` even when a valid sender existed. A user message such as `"Priya: I left the notes"` would have its sender erased and be marked `is_system=True`.
- **Fix:** Replaced with `_is_system_without_sender(rest)`, checking for system verbs only when no `"Sender: "` boundary exists or when the system verb appears *before* any colon.
- **Verification:** Added `test_user_message_containing_system_keywords_and_unicode` — PASSED.

### Finding 3 — [HIGH] Frontend Error Envelope Mismatch (`src/frontend/src/api/client.ts`)
- **File & Line:** `src/frontend/src/api/client.ts:44-45` (pre-audit)
- **Cause:** Phase 3 standardized backend errors onto `ErrorResponse` (`{error_code, message, details, request_id}`), whereas `client.ts` still read `err.detail`, masking server error messages behind `'Upload failed'`.
- **Fix:** Added `parseErrorMessage()` helper reading `body.message || body.detail || fallback` across all API client methods.

### Finding 4 — [MEDIUM] Missing Root `requirements.txt`
- **Cause:** Python dependencies were installed in the environment but not declared in a root dependency manifest.
- **Fix:** Added `requirements.txt` listing all backend, parser, and test dependencies.

### Finding 5 — [MEDIUM] Swallowed Errors, Static Health Label, & Sample Placeholder in UI
- **Files:** `src/frontend/src/App.tsx`, `src/frontend/src/components/SourceList.tsx`, `src/frontend/src/components/WorkspaceSelector.tsx`
- **Fix:**
  - Replaced `console.error`-only catches in `App.tsx` and `SourceList.tsx` with visible UI error banners (`appError`, `inspectError`).
  - Replaced static `"Online"` status badge in `App.tsx` with live `api.getHealth()` check.
  - Replaced sample name placeholder `"e.g. CampusCart Final Year"` in `WorkspaceSelector.tsx` with `"e.g. Capstone Project Team"`.

### Finding 6 — [MEDIUM] Silent Ambiguous Date Defaulting
- **File:** `src/backend/parsers/whatsapp.py:91` (pre-audit)
- **Cause:** When all dates in a file had day and month $\le 12$, `_determine_date_order()` defaulted silently to `DD/MM` without adding a file-level warning to `ParserResult.warnings`.
- **Fix:** `_determine_date_order()` now returns `(is_day_first, is_globally_ambiguous)` and emits an explicit parser warning when date order is ambiguous across the file.
- **Verification:** Added `test_ambiguous_date_warning` — PASSED.

---

## 3. Remaining Known Limitations (Acceptable for Phase 3 Scope)

1. **Automated Extraction Not Yet Built (Planned Phase 4+):** `TaskEvent`, `DecisionEvent`, `Milestone`, and `DependencyEdge` repositories and migrations are tested via repository/integrity tests, while automated LLM/rule extraction from raw chat messages begins in the next phase.
2. **UI Sub-Pages Deferred:** Only Workspace management and Source Ingestion/Inspection UI are active; Q&A, Decisions, Tasks, and Timeline views are intentionally deferred per build contract until their backend services exist.
3. **Fresh Blank Virtualenv Test:** Not executed (`NOT TESTED` in Row 2b above).

---

## 4. Verification Commands Executed Post-Fix

```text
python -m pytest -v                         -> 23 passed in 4.48s
npm run build --prefix src/frontend         -> built in 7.84s (0 TS/Vite errors)
python run.py --chat data/team_chat.txt     -> 107 lines, 102 msgs, 0 warnings
python run.py --chat data/fixtures/sample_chat_ios.txt -> 4 msgs, ISO timestamps + ambiguity warning
python run.py --serve --port 8011           -> HTTP 200 on /api/health and /
```

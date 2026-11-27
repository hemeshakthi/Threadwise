# Repository Audit & Baseline Environment

**Date:** 27 November 2026  
**Auditor:** Principal AI Engineer  
**Workspace:** `C:\Users\Shakthi Vyas\Downloads\AI-Engineer-Task-main\AI-Engineer-Task-main`

---

## 1. Directory Tree & Baseline Inventory

Inspection of the starter repository confirms that it contains **zero application source code**, no frontend framework, no backend packages, and no database. The files present at checkout:

```
AI-Engineer-Task-main/
├── README.md               (3,328 bytes - Assignment specification & submission instructions)
├── data/
│   └── team_chat.txt       (7,158 bytes, 107 lines - WhatsApp export evaluation dataset)
└── docs/
    ├── DECOMPOSITION.md    (1,787 bytes original template - Step 0 problem breakdown)
    └── FINAL_NOTES.md      (1,208 bytes original template - Final evaluation & test results)
```

### Git & Source Control State
- **Git Repository:** Not yet initialized (`.git` directory was absent at checkout).
- **Target Branch:** `main`.
- **Git Baseline Requirement:** `docs/DECOMPOSITION.md` must be committed on its own before any application code is created.

---

## 2. Runtime Environment & Tooling Audit

A comprehensive runtime inspection on this machine confirms all required tools are available:

| Runtime / Tool | Version | Status | Notes |
|---|---|---|---|
| **Python** | 3.12.2 | Installed & Active | System default Python runtime |
| **Node.js** | 20.20.0 (LTS) | Installed & Active | Modern Node runtime for Vite/React frontend |
| **npm** | 11.11.0 | Installed & Active | Package manager for frontend dependencies |
| **Git** | 2.52.0.windows.1 | Installed & Active | Local git client configured |
| **OS** | Windows 11 (64-bit) | Local OS | Shell: PowerShell |

### Installed Python Libraries (Available in Environment)
- **Web & API:** `fastapi` (0.115.8), `starlette` (0.45.3), `uvicorn` (0.30.6), `httpx` (0.28.1), `requests` (2.32.5), `websockets` (17.4)
- **Data Validation & Schemas:** `pydantic` (2.10.6), `pydantic-settings` (2.14.2)
- **Persistence & Search:** `sqlite3` (built-in standard library with FTS5 enabled), `aiosqlite` (0.22.1), `SQLAlchemy` (2.0.51), `alembic` (1.19.1)
- **ML & NLP:** `torch` (2.3.1), `transformers` (4.41.2), `scikit-learn` (1.8.0), `tokenizers` (0.19.1)
- **CLI & Output:** `rich` (13.9.4), `click` (8.3.1), `python-dotenv` (1.2.1)
- **Testing:** `pytest` (8.4.2), `pytest-asyncio` (0.23.8)
- **Frontend / Prototyping:** `streamlit` (1.39.0)

---

## 3. Dataset Audit (`data/team_chat.txt`)

- **File Size:** 7,158 bytes
- **Total Lines:** 107 lines
- **Date Range:** `03/10/26, 9:14 PM` to `12/11/26, 8:13 PM` (5 weeks)
- **Language:** English, Hinglish (Hindi written in Latin script), and colloquial engineering terms.
- **Participants Identified:**
  1. `Aarav` (Group creator, self-assigned deployment, de facto coordinator)
  2. `Priya` (Assigned listings UI & seller dashboard)
  3. `Rohan` (Initially auth, then DB schema + tests)
  4. `Meera` (Initially payments + report/PPT, then strictly report/PPT)
  5. `Kabir` (Initially search + chat, then chat + auth + payments)
  6. `System / WhatsApp notices` (Group creation, member added, encryption notice)

### WhatsApp Export Format Patterns
The file uses Android WhatsApp export standard formatting:
- Pattern: `DD/MM/YY, h:mm a - Sender: Message`
- Example: `03/10/26, 9:14 PM - Aarav: group bana diya.`
- Multiline message example: Lines 17-22:
  ```
  05/10/26, 8:02 PM - Aarav: Task split karte hain:
  Rohan - auth (login/signup)
  Priya - listings UI
  Meera - payments + report/PPT
  Kabir - search + chat between buyer/seller
  Main - deployment
  ```
  *Parsing requirement:* The parser must detect subsequent lines that do not match the timestamp header regex and append them to the current message body with preserved newlines.

### Observed Parsing Edge Cases
1. **System Notices:**
   - Line 1: `03/10/26, 9:14 PM - Messages and calls are end-to-end encrypted...` (No sender colon).
   - Line 2: `03/10/26, 9:14 PM - Aarav created group "CampusCart 🛒 Final Year"` (System action).
   - Line 3: `03/10/26, 9:14 PM - Aarav added you` (System action).
2. **Media Attachments:**
   - Lines 29, 46, 61, 104: `<Media omitted>` (Screenshots, receipts, diagrams, logos). Must be tagged as media markers without hallucinating omitted content.
3. **Edited & Deleted Messages:**
   - Line 41: `<This message was edited>` tag appended at end of message.
   - Line 47: `16/10/26, 9:55 PM - Aarav: This message was deleted` (Deleted message marker).
4. **Colons in Message Content:**
   - Messages frequently contain colons (e.g. `final decision: no Razorpay`, `Reminder: report due...`). The regex must split only on the first colon following the sender name (`^(\d{2}/\d{2}/\d{2}, \d{1,2}:\d{2}\s?[AP]M) - ([^:]+): (.*)$`).

---

## 4. Evaluator Baseline Commands

The primary CLI requirement specified by the assignment:
```bash
python run.py --chat path/to/chat.txt
```
This command must:
1. Run standalone without requiring any web server, Docker daemon, or paid API key.
2. Ingest any valid WhatsApp chat export file passed via `--chat`.
3. Output the structured "State of the Project" view (Current decisions, who owns what, open/unassigned work).
4. Support answering interactive questions with exact evidence citations.
5. Reliably output *"The chat doesn't say"* when information is missing.

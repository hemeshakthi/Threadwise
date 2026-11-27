# Decomposition (fill this in BEFORE writing code)

Commit this file on its own before any code. Write plainly. If you use AI to help you think, that's fine, but the final text must be what *you* understand. We will ask you about it.

## 1. The problem in my own words

A college student project team spent five weeks communicating inside a WhatsApp group using a mixture of English and Hinglish. Over that period, they brainstormed features, assigned tasks, changed their minds, made decisions, reversed them, made promises, missed deadlines, and joked around. Because the conversation is fragmented and contradictory, nobody on the team can state with certainty what the current state of the project is—who owns which feature, which decisions still hold, what deadlines apply, and what tasks remain completely unassigned.

I am being asked to build an automated, evidence-grounded system that ingests any WhatsApp chat export in this format and accurately answers questions about the project's current status and history. Every factual statement in the answer must link directly to verifiable source evidence (message timestamp, sender, and exact quote/line), and whenever the chat does not contain the answer, the system must reliably state "the chat doesn't say" rather than hallucinating or guessing. Finally, the system must generate a structured "state of the project" summary and run via a simple command line (`python run.py --chat path/to/chat.txt`) on unseen chats.

## 2. What I noticed in the data

Read `data/team_chat.txt` completely. List **at least 5 specific things** in the chat that would make it hard for a system to answer questions correctly. For each, quote the message (with date and time) and explain why it's hard.

| # | What I noticed (quote + timestamp) | Why it makes answering hard |
|---|---|---|
| 1 | **Explicit Decision Reversal (Payments)**<br>`20/10/26, 8:16 PM - Aarav: agreed. final decision: no Razorpay, UPI QR manual`<br>versus<br>`02/11/26, 8:49 PM - Aarav: haan. Razorpay test mode final. QR wala scrap.` | On 20 October, Aarav declares a "final decision" to drop Razorpay and use UPI QR manual confirmation due to KYC constraints. On 2 November, Kabir discovers Razorpay test mode works without KYC and integrates it, prompting Aarav to announce: "Razorpay test mode final. QR wala scrap." A naive keyword or semantic search for "payments decision" will find the earlier "final decision" from 20 October and report the wrong outcome. The system must understand temporal ordering and explicit semantic reversal phrases ("QR wala scrap", "final") to know the earlier decision was superseded. |
| 2 | **Contradictory & Corrected Deadlines**<br>`12/10/26, 7:30 PM - Meera: Reminder: report due 3 days before demo day. Demo day 4 Dec so report 1 Dec`<br>`05/11/26, 6:10 PM - Aarav: URGENT. college ne demo day prepone kar diya. ab 27 Nov (Friday)`<br>`09/11/26, 5:30 PM - Priya: Correction. Sir se baat hui. Demo day 26 Nov (Thursday), 27 nahi. Notice mein typo tha`<br>`09/11/26, 5:32 PM - Meera: toh report 23 Nov` | The project deadline shifts three times across five weeks: initially 4 Dec, then preponed to 27 Nov, and finally corrected to 26 Nov because the college notice contained a typo. Correspondingly, the report due date changes from 1 Dec to 24 Nov to 23 Nov. A system cannot just extract numbers or dates; it must resolve chronological corrections, distinguish the demo date from the report date, and recognize that the latest correction ("27 nahi. Notice mein typo tha") invalidates earlier dates. |
| 3 | **Ownership Transfers and Role Swapping**<br>`05/10/26, 8:02 PM - Aarav: Rohan - auth (login/signup)`<br>`24/10/26, 11:20 PM - Rohan: yaar mera semester project + internship dono, I'm overloaded. auth Kabir le sakta hai?...`<br>`24/10/26, 11:26 PM - Rohan: deal. schema + tests mere`<br>`02/11/26, 8:50 PM - Kabir: payments ab mere paas, Meera tum report pe focus karo` | Task ownership is dynamic rather than static. Rohan was originally assigned authentication on 5 October, but on 24 October he offloaded auth to Kabir in exchange for taking over database schema and tests. On 2 November, Kabir took over payments from Meera so Meera could focus solely on report and PPT. A system that inspects only initial assignments will assign auth to Rohan and payments to Meera; it must track ownership reassignment events over time. |
| 4 | **Promises vs. Actual Completion Status (Rohan & Tests)**<br>`12/10/26, 7:35 PM - Rohan: auth kal tak khatam. promise`<br>`06/11/26, 11:06 PM - Rohan: tests kal raat tak kar dunga`<br>`07/11/26, 11:50 PM - Rohan: sorry yaar, tests nahi ho paye. kal pakka`<br>`09/11/26, 5:40 PM - Rohan: tests ab bhi pending hain, I'll do by this Sunday` | Rohan repeatedly makes confident future commitments ("kal tak khatam", "kal raat tak kar dunga", "kal pakka", "by this Sunday") which are repeatedly postponed or failed. A naive NLP system could mistake phrases like "kar dunga" or "promise" as confirmation of completed work. The system must strictly distinguish between a promise/commitment and verified completion evidence ("auth done, merged" vs "tests ab bhi pending hain"). |
| 5 | **Hinglish Idioms and Informal Partial Progress**<br>`10/11/26, 9:12 PM - Kabir: auth done, merged. chat 70%`<br>`10/11/26, 9:13 PM - Kabir: payments webhook bacha hai` | Progress updates mix English engineering terms ("done, merged", "70%") with Hindi colloquialisms ("bacha hai" = remaining/pending). The system must interpret "payments webhook bacha hai" as "payments is in-progress / partially complete, but webhook remains unfinished", rather than classifying payments as completely done or completely untouched. |
| 6 | **Explicitly Abandoned and Unassigned Work (Search)**<br>`19/10/26, 6:16 PM - Kabir: chat main kar lunga. search koi aur le lo please`<br>`10/11/26, 9:14 PM - Priya: great. search ka kya? abhi bhi koi nahi le raha`<br>`10/11/26, 9:18 PM - Rohan: main schema + tests mein hoon. search Saturday ko discuss karte hain` | Search was assigned to Kabir on 5 October. Kabir explicitly relinquished it on 19 October due to WebSockets complexity in chat. On 10 November, Priya points out that still nobody is working on search; Aarav asks Priya, Priya declines, and Rohan defers it to a Saturday meeting. The system must report Search as **Unassigned / Open** rather than attributing it to Kabir or treating it as completed. |
| 7 | **System Placeholders, Deleted Messages, and Future Horizon**<br>`09/10/26, 10:41 PM - Priya: <Media omitted>`<br>`16/10/26, 9:55 PM - Aarav: This message was deleted`<br>`12/11/26, 8:00 PM - Aarav: Saturday 14 Nov ko team meet rakhte hain, 4 PM, college library. Who's coming?` | WhatsApp exports include `<Media omitted>` and `This message was deleted` markers which contain zero readable text. The system must never hallucinate what the deleted message or media was. Furthermore, the chat export ends on 12 November 2026. Any future event mentioned (the 14 Nov meeting, 15 Nov deployment target, 23 Nov report deadline, 26 Nov demo) has unknown execution. If asked "Did the team meet on 14 November?", the system must abstain and say "the chat doesn't say". |

## 3. The simplest thing that could work, and how it would fail

**Simplest approach (3 lines):**
Read the entire `team_chat.txt` as a single text prompt into an LLM (or a basic top-5 vector chunk retriever) and ask: *"Based on this WhatsApp chat, answer the user's question and cite the message line."*

**Three questions it would get wrong and why:**
1. **"What did the team decide about payment integration, and what is the current decision?"**
   * *Why it fails:* The 20 October message contains the emphatic phrase *"final decision: no Razorpay, UPI QR manual"*. A standard LLM or vector search matches "final decision" and "payment" with high semantic similarity and often declares UPI QR as the final decision, failing to prioritize the later 2 November message where Aarav supersedes it with *"Razorpay test mode final. QR wala scrap."*
2. **"Who is currently responsible for search, and did they finish?"**
   * *Why it fails:* In the initial task breakdown on 5 October, Aarav writes *"Kabir - search + chat"*. Naive RAG matches "search" to Kabir. The LLM then tells the user that Kabir is responsible for search, completely missing that on 19 October Kabir asked someone else to take search, and on 10 November Priya affirmed *"search ka kya? abhi bhi koi nahi le raha"* (search remains unassigned).
3. **"Did the team meet at the college library on Saturday 14 November?"**
   * *Why it fails:* A naive LLM retrieves the 12 November discussion where Aarav proposes the meeting and Priya, Meera, and Rohan agree to come. LLMs tend to extrapolate planned commitments into completed facts and hallucinate that the meeting took place, ignoring that the chat ends on 12 November and contains no confirmation of what happened on 14 November.

## 4. Break it into sub-problems

### Sub-Problem 1: Robust WhatsApp Chat Parsing & Canonical Ingestion
- **Input:** Raw WhatsApp export file (`.txt`) with varied timestamp formats (12-hour/24-hour, single/double digit days/months, dashes vs brackets), multiline messages, and system notices.
- **Output:** Clean list of typed `ChatMessage` objects containing `message_id`, `line_start`, `line_end`, `timestamp`, `sender`, `text`, `is_system`, `is_media_omitted`, `is_deleted`, and `is_edited`.
- **How I'll know it's working:** Run an automated test suite on `data/team_chat.txt` that verifies exactly 107 lines are parsed, multiline messages (e.g. lines 17-22) are captured as single messages with preserved newlines, 4 media omitted tags are detected, 1 deleted message is detected, and all 5 senders (Aarav, Priya, Rohan, Meera, Kabir) are identified without corruption.

### Sub-Problem 2: Temporal Event Sourcing & Project State Modeling
- **Input:** Chronologically ordered parsed messages.
- **Output:** Structured append-only event log (`TaskAssignmentEvent`, `DecisionEvent`, `ReversalEvent`, `CommitmentEvent`, `MilestoneEvent`) and a derived `CurrentProjectState` projection (current owner, current status, active decisions, superseded decisions, unassigned tasks, upcoming deadlines).
- **How I'll know it's working:** Assert that the materialized state accurately reflects:
  - Auth: Owner = Kabir, Status = Completed & Merged (superseding Rohan's initial assignment).
  - Payments: Owner = Kabir, Status = In Progress (test mode integrated, webhook pending), Decision = Razorpay test mode (UPI QR marked superseded).
  - Search: Owner = None (Unassigned).
  - DB Schema: Owner = Rohan, Status = Schema v2 ready with orders table.
  - Tests: Owner = Rohan, Status = Pending (Sunday commitment).
  - Demo Date: 26 Nov (superseding 4 Dec and 27 Nov).
  - Report Date: 23 Nov.

### Sub-Problem 3: Hybrid Retrieval & Query Intent Routing
- **Input:** User query in English or Hinglish (e.g., "What's the status of auth?", "Kaun kya kar raha hai?", "Who is doing search?").
- **Output:** Query classification (Structured State query, Historical Decision query, Free-form Conversation search, or Out-of-Scope query) and candidate messages retrieved via exact lexical FTS (BM25) and semantic vector search.
- **How I'll know it's working:** "Who owns payments?" routes to the structured state engine with zero LLM hallucinations; "What happened on 20 Oct?" routes to timeline search; out-of-domain queries ("What is the team's password?") are identified as ungrounded candidates.

### Sub-Problem 4: Evidence Verification & Strict Abstention Engine
- **Input:** User query + candidate evidence messages + current project state.
- **Output:** Grounded answer with explicit citation references (`timestamp`, `sender`, `line_number`, `exact_quote`) and status (`SUPPORTED`, `PARTIAL`, or `NOT_FOUND`).
- **How I'll know it's working:** Test queries with known answers produce valid line references that directly back up every claim. Adversarial queries with missing info (e.g., "What is Aarav's phone number?", "Did the 14 Nov meeting happen?") strictly return "The chat doesn't say" or "The chat doesn't contain this information."

### Sub-Problem 5: Dual Interface (CLI Evaluator + Interactive Web Dashboard)
- **Input:** Command `python run.py --chat path/to/chat.txt` or interactive UI requests.
- **Output:** Formatted terminal output meeting all assignment requirements (Current State View + Question Answering) and a clean responsive web workspace.
- **How I'll know it's working:** Run `python run.py --chat data/team_chat.txt` from a clean terminal without any browser dependencies; it outputs the state of the project and answers test queries accurately with citations.

### System Architecture Diagram

```
                     ┌──────────────────────────────────────────┐
                     │ Raw WhatsApp Chat Export (.txt file)     │
                     └────────────────────┬─────────────────────┘
                                          │
                                          ▼
                     ┌──────────────────────────────────────────┐
                     │ Universal Regex Message Parser           │
                     │  - Timestamp normalization               │
                     │  - Multiline & sender extraction         │
                     │  - Media / deleted / edited detection    │
                     └────────────────────┬─────────────────────┘
                                          │
                                          ▼
                     ┌──────────────────────────────────────────┐
                     │ Canonical Message Store (SQLite / FTS5)  │
                     │  - Immutable original line references    │
                     │  - Full-text search index (BM25)         │
                     └──────────────┬───────────────────────────┘
                                    │
                                    ▼
                     ┌──────────────────────────────────────────┐
                     │ Temporal Event Sourcing Engine           │
                     │  - Task ownership transfers              │
                     │  - Decision ledger & reversals           │
                     │  - Deadlines & commitments               │
                     └──────────────┬───────────────────────────┘
                                    │
                  ┌─────────────────┴─────────────────┐
                  ▼                                   ▼
┌───────────────────────────────────┐ ┌───────────────────────────────────┐
│ Materialized Current State        │ │ Historical Event Ledger           │
│  - Active owners & tasks          │ │  - Superseded decisions           │
│  - Unassigned work (Search)       │ │  - Reassignment timeline         │
│  - Latest verified deadlines      │ │  - Commitment log                 │
└─────────────────┬─────────────────┘ └─────────────────┬─────────────────┘
                  │                                     │
                  └─────────────────┬───────────────────┘
                                    │
                                    ▼
                     ┌──────────────────────────────────────────┐
                     │ Query Router & Retrieval Layer           │
                     │  - State & ownership queries -> SQL      │
                     │  - Content / discussion -> FTS5 + Dense  │
                     │  - Hinglish intent normalization         │
                     └────────────────────┬─────────────────────┘
                                          │
                                          ▼
                     ┌──────────────────────────────────────────┐
                     │ Evidence Verification & Abstention Guard │
                     │  - Strict citation matching (line/sender)│
                     │  - Threshold check for "chat doesn't say"│
                     └────────────────────┬─────────────────────┘
                                          │
                  ┌───────────────────────┴───────────────────────┐
                  ▼                                               ▼
┌───────────────────────────────────┐           ┌───────────────────────────────────┐
│ CLI Surface (`python run.py`)     │           │ Web UI Surface (FastAPI + React)  │
│  - Single-command evaluation      │           │  - Universal AI Assistant         │
│  - State of Project output        │           │  - Decisions, Timeline, Tasks     │
│  - Interactive terminal Q&A       │           │  - Evidence inspection modal      │
└───────────────────────────────────┘           └───────────────────────────────────┘
```

## 5. What I don't know yet

1. **Variations in WhatsApp export formats across mobile operating systems:**
   - WhatsApp on iOS uses `[DD/MM/YY, hh:mm:ss AM/PM] Sender: Message` while Android often uses `DD/MM/YY, hh:mm - Sender: Message` or 24-hour time.
   - *How I'll find out:* Inspect WhatsApp export samples across iOS and Android; write a multi-pattern regex engine with automated unit tests for multiple date formats (`DD/MM/YY`, `MM/DD/YY`, `YYYY-MM-DD`, brackets vs no brackets).
2. **Handling Hinglish vocabulary variations deterministically vs. semantically:**
   - Colloquial Hindi phrases written in Latin script have non-standardized spellings (e.g. "khatam" vs "khatm", "bacha hai" vs "baaki hai", "chalta hai" vs "chal raha hai").
   - *How I'll find out:* Build a targeted lexicon of project-relevant Hinglish keywords (status, ownership, negations, agreements) for lexical search, combined with multilingual semantic embeddings (`paraphrase-multilingual-MiniLM-L12-v2` or BAAI/bge-m3) for flexible query matching.
3. **Calibrating the exact boundary for "the chat doesn't say":**
   - Determining when to answer partially vs. when to abstain completely on complex composite questions.
   - *How I'll find out:* Write a set of 15 hand-verified test questions (including unmentioned entities, past vs future events, deleted messages) and run empirical verification checks to calibrate retrieval score thresholds.

## 6. Build order

1. **Slice 1: Universal WhatsApp Parser + Canonical Data Store + Line Mapping**
   - Smallest end-to-end foundation. Parses `data/team_chat.txt` into structured objects, stores them in SQLite with FTS5, and enables exact-line retrieval.
   - *Why first:* Without deterministic parsing and source indexing, everything downstream will hallucinate line numbers and misattribute senders.
2. **Slice 2: Temporal State & Event Extraction Engine**
   - Models tasks, decisions, ownership transfers, and reversals. Produces the "State of the Project" representation deterministically.
   - *Why second:* This directly satisfies requirement #4 ("state of the project" view) and provides the ground-truth baseline needed for trustworthy Q&A.
3. **Slice 3: Portable Evaluator CLI (`python run.py --chat path/to/chat.txt`)**
   - Implements the mandatory single-command entry point that ingests a chat, outputs the project state, and provides evidence-backed answers in the terminal.
   - *Why third:* This guarantees the assignment's primary acceptance criterion works end-to-end without requiring web servers or complex browser setups.
4. **Slice 4: Query Router, Evidence Verification, and Strict Abstention Engine**
   - Connects user queries in English and Hinglish to structured state lookups and hybrid FTS search, verifying every citation before responding and abstaining when evidence is absent.
   - *Why fourth:* Transforms the baseline CLI into an accurate, trustworthy QA system.
5. **Slice 5: Web API & Universal Assistant UI**
   - Builds the FastAPI backend and responsive React workspace, incorporating the persistent dashboards (Overview, Decisions, Timeline, Tasks) and quick-action project intelligence tools.
   - *Why fifth:* Enhances the user experience after all core logic, data integrity, and assignment evaluation criteria are proven and tested.

## 7. Where I'll use AI, and where I won't

- **Where I WON'T use AI:**
  - **Chat parsing and message splitting:** Deterministic regex is faster, predictable, and 100% reproducible across different runs. An LLM parser risks skipping lines or misinterpreting timestamps.
  - **Temporal event ordering and state aggregation:** State transitions (e.g. if Task A is reassigned on Day 10, the Day 10 owner overrides Day 1) must follow deterministic event-sourcing rules. An LLM should not guess who the current owner is if the event ledger already knows.
  - **Citation verification and line resolution:** Citations must point to actual physical line numbers and verbatim text in the file. AI must never generate citations without verification against the message store.
  - **Abstention gating:** If zero candidate messages exceed retrieval and entity-matching thresholds, deterministic code returns *"The chat doesn't say"* immediately, preventing LLM hallucination.

- **Where I WILL use AI:**
  - **Hinglish & English natural language understanding:** Understanding user query intent across diverse phrasings, synonyms, and transliterated Hindi (e.g. mapping *"Kispe kaunsa kaam bacha hai?"* to unassigned/in-progress task queries).
  - **Natural language synthesis of evidence-grounded answers:** Formulating clear, fluent, contextual answers in the language of the query (English or Hinglish) strictly using the retrieved evidence snippets.
  - **Multilingual dense embeddings:** Embedding English concepts and Hinglish text into a shared vector space so semantic search can bridge vocabulary gaps (e.g. "authentication complete" matching "auth done, merged").

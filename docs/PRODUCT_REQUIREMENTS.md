# Product Requirements & Feature Traceability Matrix

**Project:** Project Memory — Team Intelligence Platform  
**Target Release:** v1.0.0  
**Repository:** `AI-Engineer-Task-main`  
**Date:** 27 November 2026  

---

## 1. Requirement Priority Hierarchy

- **P0 (Mandatory Assignment Requirements):** Non-negotiable criteria from the assignment spec. The system fails if any P0 requirement is missing or broken.
- **P1 (Core Platform Differentiators & High-Value Capabilities):** Foundational temporal intelligence, knowledge graphs, proactive signals, and high-impact project workflows.
- **P2 (Advanced Collaboration & Intelligence Enhancements):** Richer contextual assistants, version comparisons, smart reply drafting, and handover packaging.

---

## 2. Traceability Matrix

| Req ID | Priority | Feature Description | Planned Phase | Acceptance Criteria & Test Contract |
|---|---|---|---|---|
| **REQ-P0-01** | **P0** | **Universal Chat Ingestion** | Phase 2 | Accepts any WhatsApp export format via `--chat <path>`. Handles 12h/24h timestamps, multiline messages, and system markers without code modification. |
| **REQ-P0-02** | **P0** | **English & Hinglish Support** | Phase 2, 4 | Understands queries in English, Hinglish, and transliterated Hindi. Responds accurately in the language of the prompt with correct semantic understanding. |
| **REQ-P0-03** | **P0** | **Evidence-Grounded Citations** | Phase 3, 4 | Every factual statement cites exact source evidence: timestamp, sender name, line number, and verbatim excerpt. Zero hallucinated line references. |
| **REQ-P0-04** | **P0** | **Strict, Calibrated Abstention** | Phase 4 | Returns *"The chat doesn't say"* whenever requested information is absent, deleted, or beyond the chat's temporal horizon. |
| **REQ-P0-05** | **P0** | **Structured State of Project** | Phase 3 | Generates an accurate, up-to-date project overview: active decisions, who owns what, in-progress tasks, and unassigned/open work. |
| **REQ-P0-06** | **P0** | **Decision Reversal Tracking** | Phase 3 | Correctly identifies superseded decisions (e.g. Razorpay test mode superseded UPI QR on 02/11). Never reports obsolete decisions as active. |
| **REQ-P0-07** | **P0** | **Portable Evaluator CLI** | Phase 3 | Single command: `python run.py --chat path/to/chat.txt` runs standalone in a fresh terminal without requiring a web server or paid API keys. |
| **REQ-P0-08** | **P0** | **Step 0 Decomposition Commit** | Phase 0 | `docs/DECOMPOSITION.md` completed and committed in git alone before any application code is authored. |
| **REQ-P0-09** | **P0** | **Honest Test Suite & Scoring** | Phase 5 | At least 10 hand-verified questions scored in `docs/FINAL_NOTES.md` with known failures documented transparently. |
| **REQ-P0-10** | **P0** | **Zero Secrets in Repository** | All | Credentials loaded strictly via `.env`. No API keys or credentials committed to git. `.env` listed in `.gitignore`. |
| **REQ-P1-01** | **P1** | **Discussion Thread Reconstruction** | Phase 9 | Groups temporally separated messages into coherent discussion threads (e.g. payment saga, deadline saga). Distinguishes inferred topics from explicit replies. |
| **REQ-P1-02** | **P1** | **Dependency Mapping** | Phase 11 | Models prerequisites and blocker chains (e.g. live deployment depends on Render, which requires live link and auth/payments/DB). |
| **REQ-P1-03** | **P1** | **Workload & Responsibility Analysis** | Phase 11 | Visualizes task distribution across team members; highlights overloaded individuals (Kabir holding 3 deliverables) vs unassigned work (Search). |
| **REQ-P1-04** | **P1** | **Project Risk Prediction** | Phase 12 | Flags evidence-backed risks: preponed deadline, live deployment mandate, pending tests, and unassigned search. |
| **REQ-P1-05** | **P1** | **Milestone Tracking** | Phase 11 | Tracks planned vs actual milestones (Kickoff, Stack decision, Domain purchase, Schema v1/v2, Auth merge, Deploy target 15 Nov, Demo 26 Nov). |
| **REQ-P1-06** | **P1** | **Knowledge Gap Detection** | Phase 12 | Surfaces open loops and unresolved questions (e.g. unassigned search, unconfirmed 14 Nov meeting outcome). |
| **REQ-P1-07** | **P1** | **Technical Architecture Explorer** | Phase 10 | Extracts and presents the evolving technical stack: React, Django, PostgreSQL, Render, WebSockets, Razorpay test mode. |
| **REQ-P1-08** | **P1** | **New Member Onboarding Briefing** | Phase 13 | Generates an executive briefing package for onboarding: goals, tech stack, active decisions, task ownership, and pending blockers. |
| **REQ-P2-01** | **P2** | **Smart Reply Suggestions** | Phase 13 | Generates context-aware reply drafts to team members citing grounded commitments (e.g. drafting webhook reminder to Kabir). |
| **REQ-P2-02** | **P2** | **Meeting Preparation Assistant** | Phase 13 | Synthesizes an agenda from unresolved tasks and blockers for planned meetings (e.g. 14 Nov library meeting agenda). |
| **REQ-P2-03** | **P2** | **Document Version Comparison** | Phase 8 | Compares artifact discussions across time: Schema v1 diagram (24/10) vs Schema v2 with `orders` table (06/11); Logo option comparisons. |
| **REQ-P2-04** | **P2** | **Multilingual Normalization** | Phase 9 | Normalizes Hinglish spelling variations in retrieval while preserving original verbatim text in UI and citations. |

---

## 3. UI/UX Navigation Architecture

The web application structure consolidates all features without clutter:
- **Overview:** State of project, high-level health, active risks, milestone progress.
- **AI Assistant:** The universal natural-language conversational hub with citations and quick actions.
- **Tasks & Ownership:** Task ownership board, in-progress items, open/unassigned work.
- **Decisions:** Chronological decision ledger, reversals, active vs superseded status.
- **Timeline:** Date-range interactive explorer with "state as of" time-travel capabilities.
- **Dependencies:** Task dependency graphs and blocker chains.
- **Documents:** Referenced diagrams, media placeholders, schema version comparisons.
- **Team:** Member profiles, assigned workloads, commitments vs deliveries.
- **Architecture:** System components, tech stack, hosting and external integrations.
- **Reports:** Handover generator, meeting agendas, and exportable project briefs.

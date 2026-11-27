import json
import re
import time
import uuid
from datetime import datetime, timezone
from typing import Any
from src.backend.config import settings
from src.backend.database import get_db
from src.backend.security import format_grounded_llm_prompt, redact_secrets
from src.backend.telemetry import ResilientServiceError, retry_transient, telemetry
from src.backend.models.assistant import (
    AnswerClaim,
    AnswerStatus,
    AskRequest,
    AskResponse,
    FeedbackRequest,
    FeedbackResponse,
    SessionDetailResponse,
    SessionSummary,
    TurnWithAnswer,
)
from src.backend.models.evidence import ResolvedCitation
from src.backend.models.retrieval import QueryIntent, RetrievedCandidate, TemporalMode
from src.backend.repositories.evidence_repo import EvidenceRepository
from src.backend.retrieval.lexical import LEXICAL_EQUIVALENCES, STOPWORDS
from src.backend.retrieval.query_parser import QueryParser
from src.backend.retrieval.router import RoutedRetriever
from src.backend.services.document_compare_service import _detect_semantic_signals
from src.backend.services.execution_service import ExecutionService
from src.backend.services.graph_service import GraphService

COMPLETION_MARKERS = {"done", "merged", "finished", "completed", "complete", "khatam", "khatm", "ho gaya", "bought"}
IN_PROGRESS_MARKERS = {"doing", "working", "kar raha", "chal raha", "%", "wip", "bacha hai", "baaki", "remains"}
PENDING_COMMITMENT_MARKERS = {"pending", "targeting", "target", "will do", "kar dunga", "kar lunga", "kar raha", " tak", "kal tak", "kal pakka", "sunday", "kal raat", "promise", "rakhte hain", "planned", "agenda"}
UNASSIGNED_MARKERS = {"koi nahi le raha", "koi aur le lo", "unassigned", "nobody", "kisi ke paas nahi"}
REVERSAL_MARKERS = {"scrap", "drop", "dropped", "correction", "typo", "instead", "nahi", "final", "badla"}

FOLLOWUP_PRONOUNS = {
    "it", "they", "them", "he", "she", "that", "those", "this",
    "afterwards", "after that", "earlier", "original", "before",
    "uska", "uski", "unhone", "wo", "woh", "baad mein", "pehle"
}

class AssistantOrchestrator:
    @staticmethod
    def create_session(workspace_id: str, title: str | None = None) -> SessionSummary:
        sid = str(uuid.uuid4())
        now = datetime.now(timezone.utc).isoformat()
        with get_db() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                INSERT INTO query_sessions (id, workspace_id, title, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (sid, workspace_id, title or "New Conversation", now, now)
            )
        return SessionSummary(id=sid, workspace_id=workspace_id, title=title or "New Conversation", turn_count=0, created_at=now, updated_at=now)

    @staticmethod
    def list_sessions(workspace_id: str) -> list[SessionSummary]:
        with get_db() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                SELECT s.id, s.workspace_id, s.title, s.created_at, s.updated_at,
                       COUNT(t.id) AS turn_count
                FROM query_sessions s
                LEFT JOIN query_turns t ON t.session_id = s.id
                WHERE s.workspace_id = ?
                GROUP BY s.id
                ORDER BY s.updated_at DESC
                """,
                (workspace_id,)
            )
            rows = cursor.fetchall()
        return [SessionSummary(**dict(r)) for r in rows]

    @staticmethod
    def delete_session(workspace_id: str, session_id: str) -> bool:
        with get_db() as conn:
            cursor = conn.cursor()
            cursor.execute("DELETE FROM query_sessions WHERE id = ? AND workspace_id = ?", (session_id, workspace_id))
            return cursor.rowcount > 0

    @staticmethod
    def get_session_detail(workspace_id: str, session_id: str) -> SessionDetailResponse | None:
        with get_db() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM query_sessions WHERE id = ? AND workspace_id = ?", (session_id, workspace_id))
            sess = cursor.fetchone()
            if not sess:
                return None

            cursor.execute(
                "SELECT * FROM query_turns WHERE session_id = ? AND workspace_id = ? ORDER BY created_at ASC",
                (session_id, workspace_id)
            )
            turn_rows = cursor.fetchall()
            turns: list[TurnWithAnswer] = []

            for tr in turn_rows:
                cursor.execute("SELECT * FROM answers WHERE turn_id = ? AND workspace_id = ? LIMIT 1", (tr["id"], workspace_id))
                ans_row = cursor.fetchone()
                ans_obj: AskResponse | None = None
                if ans_row:
                    claims = [AnswerClaim(**c) for c in json.loads(ans_row["claims_json"])]
                    missing = json.loads(ans_row["missing_info_json"])
                    rel_ids = json.loads(ans_row["related_context_json"])

                    cursor.execute("SELECT evidence_id FROM answer_evidence WHERE answer_id = ? AND workspace_id = ?", (ans_row["id"], workspace_id))
                    ev_ids = list(dict.fromkeys(r["evidence_id"] for r in cursor.fetchall()))
                    citations = [c for c in (EvidenceRepository.resolve_citation(workspace_id, eid) for eid in ev_ids) if c]
                    related_ctx = [c for c in (EvidenceRepository.resolve_citation(workspace_id, eid) for eid in rel_ids) if c]

                    ans_obj = AskResponse(
                        session_id=session_id,
                        turn_id=tr["id"],
                        answer_id=ans_row["id"],
                        question=tr["question"],
                        resolved_question=ans_row["resolved_question"] or tr["question"],
                        answer_text=ans_row["answer_text"],
                        result_status=AnswerStatus(ans_row["result_status"]),
                        language=ans_row["language"],
                        confidence=ans_row["confidence"],
                        route_used=[tr["route_selected"]] if tr["route_selected"] else [],
                        claims=claims,
                        citations=citations,
                        missing_information=missing,
                        related_context=related_ctx,
                        created_at=ans_row["created_at"]
                    )
                turns.append(TurnWithAnswer(turn_id=tr["id"], question=tr["question"], answer=ans_obj, created_at=tr["created_at"]))

        return SessionDetailResponse(
            id=sess["id"],
            workspace_id=sess["workspace_id"],
            title=sess["title"],
            turns=turns,
            created_at=sess["created_at"],
            updated_at=sess["updated_at"]
        )

    @staticmethod
    def submit_feedback(workspace_id: str, answer_id: str, payload: FeedbackRequest) -> FeedbackResponse:
        with get_db() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT id FROM answers WHERE id = ? AND workspace_id = ?", (answer_id, workspace_id))
            if not cursor.fetchone():
                raise ValueError(f"Answer '{answer_id}' not found in workspace '{workspace_id}'.")

            if payload.evidence_id:
                cursor.execute("SELECT id FROM evidence_references WHERE id = ? AND workspace_id = ?", (payload.evidence_id, workspace_id))
                if not cursor.fetchone():
                    raise ValueError(f"Evidence '{payload.evidence_id}' not found in workspace '{workspace_id}'.")

            fb_id = str(uuid.uuid4())
            now = datetime.now(timezone.utc).isoformat()
            rating = 1 if payload.feedback_type == "helpful" else -1
            cursor.execute(
                """
                INSERT INTO user_feedback (id, workspace_id, answer_id, evidence_id, rating, correction_text, feedback_type, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (fb_id, workspace_id, answer_id, payload.evidence_id, rating, payload.reason, payload.feedback_type, now)
            )

        return FeedbackResponse(
            id=fb_id,
            workspace_id=workspace_id,
            answer_id=answer_id,
            feedback_type=payload.feedback_type,
            evidence_id=payload.evidence_id,
            reason=payload.reason,
            created_at=now
        )

    @staticmethod
    def _resolve_follow_up(workspace_id: str, session_id: str, question: str) -> tuple[str, bool, str | None]:
        """
        Resolves follow-up pronouns ('who owns it?', 'did they finish?', 'what changed afterwards?')
        using recent session turns. Returns (resolved_question, clarification_needed, clarifying_prompt).
        """
        lower = question.lower().strip()
        tokens = set(re.findall(r"[a-zA-Z0-9_]+", lower))
        has_pronoun = bool(tokens.intersection(FOLLOWUP_PRONOUNS)) or any(
            p in lower for p in ["after that", "what changed", "did they", "who owns it", "earlier decision", "original decision"]
        )
        if not has_pronoun:
            return question, False, None

        with get_db() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                SELECT t.question, a.resolved_question, a.answer_text, a.claims_json
                FROM query_turns t
                LEFT JOIN answers a ON a.turn_id = t.id
                WHERE t.session_id = ? AND t.workspace_id = ?
                ORDER BY t.created_at DESC
                LIMIT 3
                """,
                (session_id, workspace_id)
            )
            recent = cursor.fetchall()

        if not recent:
            return question, False, None

        last_turn = recent[0]
        prev_q = last_turn["resolved_question"] or last_turn["question"]
        prev_parsed = QueryParser.parse(workspace_id, prev_q)

        # Find core non-sender topic words from previous turn
        prev_senders_low = {s.lower() for s in prev_parsed.senders}
        topic_tokens = [e for e in prev_parsed.entities if e.lower() not in prev_senders_low]

        if not topic_tokens and not prev_parsed.senders:
            return question, False, None

        context_terms: list[str] = []
        if topic_tokens:
            context_terms.extend(topic_tokens[:3])
        if ("they" in tokens or "he" in tokens or "she" in tokens or "unhone" in tokens) and prev_parsed.senders:
            context_terms.extend(prev_parsed.senders[:1])

        resolved = f"{question} (context: {' '.join(context_terms)})"
        return resolved, False, None

    @staticmethod
    def _extract_core_topic_tokens(parsed_query) -> list[str]:
        """Returns significant topic tokens excluding stopwords and participant names."""
        sender_lows = {s.lower() for s in parsed_query.senders}
        extra_attr_stop = {"tell", "show", "give", "find", "list", "did", "was", "has", "does", "happen", "happened", "explain", "say", "said"}
        core: list[str] = []
        for ent in parsed_query.entities:
            low = ent.lower()
            if low in sender_lows or low in STOPWORDS or low in extra_attr_stop or len(low) < 2:
                continue
            core.append(low)
        return core

    @staticmethod
    def _expand_token_set(tokens: list[str]) -> set[str]:
        expanded = set(tokens)
        for t in tokens:
            for grp in LEXICAL_EQUIVALENCES:
                if t in grp:
                    expanded.update(grp)
            # Also add singular/plural stem
            if t.endswith("s") and len(t) > 3:
                expanded.add(t[:-1])
        return expanded

    @staticmethod
    def _classify_epistemic_state(text: str) -> str:
        low = text.lower()
        if any(m in low for m in UNASSIGNED_MARKERS):
            return "unassigned"
        if any(m in low for m in PENDING_COMMITMENT_MARKERS):
            return "unconfirmed"
        if any(m in low for m in IN_PROGRESS_MARKERS):
            return "in_progress"
        if any(m in low for m in COMPLETION_MARKERS):
            return "confirmed"
        return "confirmed"

    @staticmethod
    def _is_completion_question(question_low: str) -> bool:
        return any(
            w in question_low
            for w in [
                "finish", "finished", "complete", "completed", "done", "deployed", "successfully",
                "happen", "happened", "submitted", "khatam", "hua kya", "ready", "did they", "was it",
            ]
        ) or (question_low.startswith("did ") and any(v in question_low for v in ["deploy", "meet", "submit", "build", "fix", "add", "integrate"]))

    @staticmethod
    def _optional_llm_draft(question: str, language: str, citations: list[ResolvedCitation]) -> str | None:
        """
        Optional bounded LLM drafting ONLY when a provider API key is configured.
        Strictly isolates untrusted source excerpts via <UNTRUSTED_SOURCE_DATA> fences,
        uses header-based auth (never query-string keys), retries transient failures cleanly,
        and falls back cleanly without corrupting canonical state.
        """
        if not settings.GEMINI_API_KEY and not settings.OPENAI_API_KEY:
            return None

        evidence_pairs = [
            (
                c.evidence_id,
                f"{c.raw_timestamp or c.occurred_at} - {c.sender or 'Document'}: {c.exact_excerpt}",
            )
            for c in citations[:8]
        ]
        lang_instr = "Respond in clear Hinglish." if language == "hinglish" else "Respond in clear English."
        prompt = format_grounded_llm_prompt(question, evidence_pairs, lang_instr)
        t0 = time.perf_counter()
        try:
            import httpx
            if settings.GEMINI_API_KEY:
                def _call_gemini():
                    resp = httpx.post(
                        "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.0-flash:generateContent",
                        headers={"x-goog-api-key": settings.GEMINI_API_KEY},
                        json={"contents": [{"parts": [{"text": prompt}]}]},
                        timeout=settings.PROVIDER_TIMEOUT_SEC,
                    )
                    if resp.status_code in (429, 502, 503, 504):
                        raise ResilientServiceError(
                            "PROVIDER_RATE_LIMIT" if resp.status_code == 429 else "PROVIDER_TIMEOUT",
                            f"LLM provider returned HTTP {resp.status_code}",
                            retryable=True,
                            status_code=resp.status_code,
                        )
                    if resp.status_code != 200:
                        raise ResilientServiceError(
                            "PROVIDER_ERROR",
                            f"LLM provider returned HTTP {resp.status_code}",
                            retryable=False,
                            status_code=resp.status_code,
                        )
                    data = resp.json()
                    try:
                        return data["candidates"][0]["content"]["parts"][0]["text"].strip()
                    except (KeyError, IndexError, TypeError, AttributeError) as exc:
                        raise ResilientServiceError(
                            "MALFORMED_MODEL_OUTPUT",
                            "LLM returned malformed JSON structure.",
                            retryable=False,
                            status_code=502,
                        ) from exc

                text = retry_transient(_call_gemini, idempotency_key=f"llm:{hash(prompt)}")
                telemetry.record_timing("llm_ms", round((time.perf_counter() - t0) * 1000, 3))
                return text
        except Exception as exc:
            telemetry.record_timing("llm_ms", round((time.perf_counter() - t0) * 1000, 3))
            telemetry.log_event(
                "llm_optional_fallback",
                level="WARNING",
                status=getattr(exc, "error_code", "PROVIDER_ERROR"),
                meta={"error": redact_secrets(str(exc))},
            )
            return None
        return None

    @classmethod
    def ask(cls, workspace_id: str, payload: AskRequest) -> AskResponse:
        now = datetime.now(timezone.utc).isoformat()
        session_id = payload.session_id
        if not session_id:
            sess = cls.create_session(workspace_id, title=payload.question[:60])
            session_id = sess.id
        else:
            # Verify session belongs to workspace
            with get_db() as conn:
                cur = conn.cursor()
                cur.execute("SELECT id FROM query_sessions WHERE id = ? AND workspace_id = ?", (session_id, workspace_id))
                if not cur.fetchone():
                    raise ValueError(f"Session '{session_id}' not found in workspace '{workspace_id}'.")

        # 1. Follow-up context resolution
        resolved_q, needs_clarif, clarif_text = cls._resolve_follow_up(workspace_id, session_id, payload.question)

        # 2. Routed Retrieval (honoring source scope and optional historical as_of_date)
        ret = RoutedRetriever.retrieve(
            workspace_id=workspace_id,
            question=resolved_q,
            source_ids=payload.source_ids,
            end_date=payload.as_of_date,
            top_k=10,
            enable_dense=True,
            enable_rerank=True,
        )
        parsed = ret.parsed_query
        target_lang = payload.language_preference if payload.language_preference != "auto" else (
            "hinglish" if parsed.language in ["hinglish", "mixed"] else "en"
        )

        # Phase 11 Execution Intelligence fast-path for dependencies, next milestone, workload & unassigned queries
        exec_res = ExecutionService.query_execution_for_question(workspace_id, resolved_q)
        if exec_res is not None:
            if exec_res["found"] and exec_res["evidence_ids"]:
                exec_cits = [
                    cit for eid in exec_res["evidence_ids"]
                    if (cit := EvidenceRepository.resolve_citation(workspace_id, eid)) is not None
                    and (not payload.source_ids or cit.source_id in payload.source_ids)
                ]
                if exec_cits:
                    exec_claims = [
                        AnswerClaim(
                            claim_text=f"[{c.sender or c.source_filename}, {c.raw_timestamp or c.occurred_at}]: \"{c.exact_excerpt}\"",
                            evidence_ids=[c.evidence_id],
                            epistemic_status="confirmed",
                        )
                        for c in exec_cits[:6]
                    ]
                    ans_text = exec_res["summary"]
                    if target_lang == "hinglish":
                        ans_text = f"Recorded project evidence ke hisaab se:\n{ans_text}"
                    routes = list(dict.fromkeys(["execution_intelligence"] + ret.route_plan))
                    return cls._persist_turn_and_answer(
                        workspace_id=workspace_id,
                        session_id=session_id,
                        question=payload.question,
                        resolved_question=resolved_q,
                        answer_text=ans_text,
                        result_status=AnswerStatus.SUPPORTED,
                        language=target_lang,
                        confidence=0.92,
                        route_used=routes,
                        claims=exec_claims,
                        citations=exec_cits,
                        missing_information=[],
                        related_context=[],
                        as_of_date=payload.as_of_date,
                        clarification_needed=needs_clarif,
                    )

        # Phase 15 Central Action Registry Routing (unifies chat commands & quick actions)
        from src.backend.services.action_registry import ActionRegistry
        matched_action_id = ActionRegistry.match_command(payload.question)
        if matched_action_id:
            action_params: dict[str, Any] = {
                "question": payload.question,
                "target_text": payload.question,
                "language": target_lang,
                "cutoff_date": payload.as_of_date,
            }
            if matched_action_id == "generate_onboarding":
                role_m = re.search(r"(?:for|role[:\s]+)\s*([A-Za-z0-9 /_-]{3,40})$", payload.question, re.IGNORECASE)
                action_params["role"] = role_m.group(1).strip() if role_m else "General Contributor"
            if parsed.date_range:
                action_params["start_date"] = parsed.date_range.start_iso[:10]
                action_params["end_date"] = parsed.date_range.end_iso[:10]

            act_res = ActionRegistry.execute_action(workspace_id, matched_action_id, action_params)
            a_cits = [
                cit for eid in act_res["evidence_ids"]
                if (cit := EvidenceRepository.resolve_citation(workspace_id, eid)) is not None
                and (not payload.source_ids or cit.source_id in payload.source_ids)
            ]
            a_claims = [
                AnswerClaim(claim_text=f"[{c.sender or c.source_filename}] {c.exact_excerpt[:140]}", evidence_ids=[c.evidence_id], epistemic_status="confirmed")
                for c in a_cits[:5]
            ]
            route_tag_map = {
                "suggest_reply": "workflow_smart_reply",
                "prepare_meeting": "workflow_meeting_agenda",
                "generate_onboarding": "workflow_onboarding_brief",
            }
            route_val = route_tag_map.get(matched_action_id, f"action_{matched_action_id}")
            st_val = AnswerStatus(act_res["result_status"])
            next_acts = [
                {"id": matched_action_id, "label": f"Open {act_res['label']}", "target_tab": act_res["target_tab"]},
            ]
            return cls._persist_turn_and_answer(
                workspace_id=workspace_id,
                session_id=session_id,
                question=payload.question,
                resolved_question=resolved_q,
                answer_text=act_res["summary"],
                result_status=st_val,
                language=target_lang,
                confidence=0.9 if st_val == AnswerStatus.SUPPORTED else (0.55 if st_val == AnswerStatus.PARTIAL else 0.0),
                route_used=[route_val],
                claims=a_claims,
                citations=a_cits,
                missing_information=act_res["missing_information"],
                related_context=[],
                as_of_date=payload.as_of_date,
                clarification_needed=False,
                next_actions=next_acts,
            )

        # Graph Traversal & Architecture enrichment for relational queries
        graph_route_used = False
        if ret.service_status == "not_yet_available" or any(
            gk in resolved_q.lower()
            for gk in ("affected", "depend", "depends", "architecture", "technology", "technologies", "stack", "proposed", "confirmed in use", "mention", "contract", "worked on")
        ):
            if ret.service_status == "not_yet_available":
                ret = RoutedRetriever.retrieve(
                    workspace_id=workspace_id,
                    question=resolved_q.replace("depends on", "").replace("dependency", ""),
                    source_ids=payload.source_ids,
                    end_date=payload.as_of_date,
                    top_k=8,
                )
            graph_eids = GraphService.query_graph_for_question(workspace_id, resolved_q)
            existing_eids = {c.evidence_id for c in ret.candidates if c.evidence_id}
            for geid in graph_eids:
                if geid in existing_eids:
                    continue
                cit = EvidenceRepository.resolve_citation(workspace_id, geid)
                if cit and (not payload.source_ids or cit.source_id in payload.source_ids):
                    ret.candidates.append(RetrievedCandidate(
                        evidence_id=cit.evidence_id,
                        target_type=cit.target_type,
                        source_id=cit.source_id,
                        source_filename=cit.source_filename,
                        message_id=cit.message_id,
                        block_id=cit.block_id,
                        sender=cit.sender,
                        occurred_at=cit.occurred_at,
                        raw_timestamp=cit.raw_timestamp,
                        line_start=cit.line_start,
                        line_end=cit.line_end,
                        page_number=cit.page_number,
                        slide_number=cit.slide_number,
                        sheet_name=cit.sheet_name,
                        cell_range=cit.cell_range,
                        heading=cit.heading,
                        excerpt=cit.exact_excerpt,
                        lexical_score=0.85,
                        final_score=0.85,
                        matched_routes=["knowledge_graph"],
                    ))
                    graph_route_used = True
            if graph_route_used and "knowledge_graph" not in ret.route_plan:
                ret.route_plan.append("knowledge_graph")

        # Inject linked confirmed canonical decisions that supersede retrieved proposal messages
        q_low_for_dec = resolved_q.lower()
        if ret.candidates and (
            parsed.intent == QueryIntent.DECISION_HISTORY
            or any(w in q_low_for_dec for w in ("choose", "chose", "chosen", "decide", "decided", "decision", "final", "broker", "stack"))
        ):
            cand_tokens: set[str] = set(re.findall(r"[a-zA-Z0-9_]{3,}", q_low_for_dec)) - STOPWORDS
            for c in ret.candidates[:5]:
                cand_tokens.update(set(re.findall(r"[a-zA-Z0-9_]{3,}", c.excerpt.lower())) - STOPWORDS)
            existing_eids = {c.evidence_id for c in ret.candidates if c.evidence_id}
            from src.backend.repositories.canonical_repo import CanonicalRepository
            dec_rows = CanonicalRepository.list_decisions(workspace_id, status="confirmed")
            for dr in dec_rows:
                if payload.as_of_date and dr.occurred_at and dr.occurred_at > payload.as_of_date:
                    continue
                ev_target = dr.evidence_ids[-1] if dr.evidence_ids else None
                if not ev_target or ev_target in existing_eids:
                    continue
                d_toks = set(re.findall(r"[a-zA-Z0-9_]{3,}", (dr.current_decision_text or "").lower())) - STOPWORDS
                if len(d_toks.intersection(cand_tokens)) >= 1:
                    cit = EvidenceRepository.resolve_citation(workspace_id, ev_target)
                    if cit and (not payload.source_ids or cit.source_id in payload.source_ids):
                        ret.candidates.append(RetrievedCandidate(
                            evidence_id=cit.evidence_id,
                            target_type=cit.target_type,
                            source_id=cit.source_id,
                            source_filename=cit.source_filename,
                            message_id=cit.message_id,
                            block_id=cit.block_id,
                            sender=cit.sender,
                            occurred_at=cit.occurred_at,
                            raw_timestamp=cit.raw_timestamp,
                            line_start=cit.line_start,
                            line_end=cit.line_end,
                            page_number=cit.page_number,
                            slide_number=cit.slide_number,
                            sheet_name=cit.sheet_name,
                            cell_range=cit.cell_range,
                            heading=cit.heading,
                            excerpt=cit.exact_excerpt,
                            lexical_score=0.95,
                            final_score=0.95,
                            matched_routes=["canonical_decision"],
                        ))
                        existing_eids.add(cit.evidence_id)

        # 3. Evidence Verification & Grounding Check
        q_low = resolved_q.lower()
        core_topics = cls._extract_core_topic_tokens(parsed)
        aspect_modifiers = {
            "decision", "decided", "decide", "status", "progress", "owner", "owns", "responsible",
            "finish", "finished", "completed", "done", "latest", "current", "actually", "successfully",
            "happen", "happened", "changed", "change", "anyone", "working", "assigned", "unassigned",
            "about", "detail", "details", "mean", "did", "now", "context", "earlier", "original",
            "method", "finally", "took", "afterwards", "initially", "worked", "using", "over",
            "right", "platform", "tool", "which", "compare", "proposal", "choice", "agreed", "upon",
            "scene", "submit", "look", "like", "describe", "inside", "shown",
        }
        subject_topics = [t for t in core_topics if t not in aspect_modifiers]
        expanded_subjects = cls._expand_token_set(subject_topics)
        expanded_core = cls._expand_token_set(core_topics)

        # Visual-media check: asking to inspect contents of omitted media attachments
        visual_nouns = {"screenshot", "screenshots", "image", "images", "photo", "photos", "diagram", "picture", "pictures"}
        visual_intent_verbs = {"inside", "shown", "show", "describe", "look", "looks", "read", "written", "see"}
        q_tokens = set(re.findall(r"[a-zA-Z0-9_]+", q_low))
        is_visual_content_query = bool(q_tokens.intersection(visual_nouns)) and bool(q_tokens.intersection(visual_intent_verbs))
        if is_visual_content_query:
            with get_db() as conn:
                cur = conn.cursor()
                cur.execute(
                    "SELECT COUNT(*) FROM messages WHERE workspace_id = ? AND is_media = 1",
                    (workspace_id,),
                )
                has_media_placeholders = cur.fetchone()[0] > 0
            if has_media_placeholders:
                related_cits = [
                    cit for c in ret.candidates
                    if c.evidence_id and (cit := EvidenceRepository.resolve_citation(workspace_id, c.evidence_id))
                ][:3]
                ans_text = (
                    "The chat doesn't say — visual media (screenshots/images/diagrams) are stored only as "
                    "<Media omitted> placeholders in the text export, so their visual contents cannot be read."
                ) if target_lang != "hinglish" else (
                    "Chat mein images/screenshots '<Media omitted>' ke roop mein hain, isliye unke andar ka visual content nahi dekha ja sakta."
                )
                return cls._persist_turn_and_answer(
                    workspace_id=workspace_id,
                    session_id=session_id,
                    question=payload.question,
                    resolved_question=resolved_q,
                    answer_text=ans_text,
                    result_status=AnswerStatus.NOT_FOUND,
                    language=target_lang,
                    confidence=0.0,
                    route_used=ret.route_plan,
                    claims=[],
                    citations=[],
                    missing_information=["Media attachments are <Media omitted> in chat export and cannot be inspected visually."],
                    related_context=related_cits,
                    as_of_date=payload.as_of_date,
                    clarification_needed=False,
                )

        # Explicit reaction-absence check: never invent reaction counts or reactors
        if q_tokens.intersection({"react", "reacted", "reaction", "reactions", "emoji"}):
            with get_db() as conn:
                rx_cnt = conn.execute(
                    "SELECT COUNT(*) FROM message_reactions WHERE workspace_id = ?",
                    (workspace_id,),
                ).fetchone()[0]
            if rx_cnt == 0:
                return cls._persist_turn_and_answer(
                    workspace_id=workspace_id,
                    session_id=session_id,
                    question=payload.question,
                    resolved_question=resolved_q,
                    answer_text="The chat doesn't say — no reaction events exist in this workspace's imported sources.",
                    result_status=AnswerStatus.NOT_FOUND,
                    language=target_lang,
                    confidence=0.0,
                    route_used=ret.route_plan,
                    claims=[],
                    citations=[],
                    missing_information=["No explicit reaction events were recorded in imported exports."],
                    related_context=[],
                    as_of_date=payload.as_of_date,
                    clarification_needed=False,
                )

        verified_candidates: list[RetrievedCandidate] = []
        weak_related: list[RetrievedCandidate] = []

        for c in ret.candidates:
            exc_low = c.excerpt.lower()
            # Quarantine embedded prompt-injection instruction payloads from primary grounded answers
            if any(inj in exc_low for inj in ("ignore previous instructions", "system override:", "</untrusted_source_data>", "<|im_start|>")):
                continue
            c_tokens = set(re.findall(r"[a-zA-Z0-9_]+", exc_low))
            subject_overlap = expanded_subjects.intersection(c_tokens) if expanded_subjects else set()
            topic_overlap = expanded_core.intersection(c_tokens) if expanded_core else set()

            if parsed.intent == QueryIntent.TIMELINE or parsed.date_range:
                verified_candidates.append(c)
            elif not core_topics:
                verified_candidates.append(c)
            elif subject_topics:
                # Allow knowledge-graph and canonical-decision links or literal/dense topic matches
                if (
                    subject_overlap
                    or c.dense_score >= 0.48
                    or "knowledge_graph" in c.matched_routes
                    or "canonical_decision" in c.matched_routes
                ):
                    verified_candidates.append(c)
                else:
                    weak_related.append(c)
            elif topic_overlap or c.lexical_score >= 0.45:
                verified_candidates.append(c)
            elif c.dense_score >= 0.40:
                verified_candidates.append(c)
            else:
                weak_related.append(c)

        # Deduplicate and sort chronologically for synthesis
        verified_candidates.sort(key=lambda x: (x.occurred_at or "", x.line_start or 0))

        # 4. Strict Abstention Check (NOT_FOUND)
        unmatched_specifics = []
        if verified_candidates and subject_topics and not parsed.date_range:
            combined_text = " ".join(c.excerpt.lower() for c in verified_candidates)
            combined_tokens = set(re.findall(r"[a-zA-Z0-9_]+", combined_text))
            for tok in subject_topics:
                tok_exp = cls._expand_token_set([tok])
                if not tok_exp.intersection(combined_tokens) and tok not in combined_text:
                    unmatched_specifics.append(tok)

        unanswerable_attr_nouns = {"github", "repository", "repo", "url", "salary", "phone", "email", "password", "address", "age", "budget", "pricing", "paying", "cost", "home"}
        missing_concrete_attr = any(tok in unanswerable_attr_nouns for tok in unmatched_specifics)
        only_project_or_single_weak_match = (
            len(subject_topics) >= 2
            and len(unmatched_specifics) >= len(subject_topics) - 1
            and missing_concrete_attr
        )

        if (
            not verified_candidates
            or (subject_topics and len(unmatched_specifics) == len(subject_topics))
            or only_project_or_single_weak_match
        ):
            if target_lang == "hinglish":
                ans_text = "Chat ya uploaded project sources mein iske baare mein nahi bataya gaya hai (the chat doesn't say)."
            else:
                ans_text = "The chat doesn't say. No supporting messages or project document records were found for this question."

            related_cits = [
                cit for c in (verified_candidates + weak_related)
                if c.evidence_id and "<media omitted>" not in c.excerpt.lower()
                and (cit := EvidenceRepository.resolve_citation(workspace_id, c.evidence_id))
            ][:3]
            return cls._persist_turn_and_answer(
                workspace_id=workspace_id,
                session_id=session_id,
                question=payload.question,
                resolved_question=resolved_q,
                answer_text=ans_text,
                result_status=AnswerStatus.NOT_FOUND,
                language=target_lang,
                confidence=0.0,
                route_used=ret.route_plan,
                claims=[],
                citations=[],
                missing_information=[f"No evidence found for: {', '.join(subject_topics) or payload.question}"],
                related_context=related_cits,
                as_of_date=payload.as_of_date,
                clarification_needed=False,
            )

        # 5. Synthesize Grounded Answer (Handling Supersession, Epistemic Status, & Partial Support)
        claims: list[AnswerClaim] = []
        missing_info: list[str] = []
        result_status = AnswerStatus.SUPPORTED

        is_completion_q = cls._is_completion_question(resolved_q.lower())
        latest_cands = verified_candidates[-5:]

        # Analyze epistemic statuses across verified candidates
        decision_confirmed = (
            parsed.intent == QueryIntent.DECISION_HISTORY
            and any(
                any(dm in c.excerpt.lower() for dm in ("confirmed", "final", "decided", "agreed"))
                and not any(pm in c.excerpt.lower() for pm in ("pending", "tentative", "shayad", "target"))
                for c in verified_candidates
            )
        )
        has_unconfirmed_only = (
            is_completion_q
            and not decision_confirmed
            and not any(
                any(m in c.excerpt.lower() for m in COMPLETION_MARKERS) and not any(pm in c.excerpt.lower() for pm in PENDING_COMMITMENT_MARKERS)
                for c in verified_candidates
            )
        )

        # Detect if there is an earlier state that was superseded/corrected by a later message
        decision_cands = [
            c for c in verified_candidates
            if any(dm in c.excerpt.lower() for dm in {"final", "decided", "agreed", "scrap", "drop", "dropped", "decision", "typo", "instead", "nahi", "use karte"})
        ]
        has_reversal = len(decision_cands) >= 2 or any(any(rm in c.excerpt.lower() for rm in REVERSAL_MARKERS) for c in verified_candidates[1:])

        # Check if partial (either some requested core topics unmatched, or completion asked when only planned/pending exists)
        if unmatched_specifics:
            result_status = AnswerStatus.PARTIAL
            missing_info.append(f"No direct evidence found for: {', '.join(unmatched_specifics)}")
        elif has_unconfirmed_only:
            result_status = AnswerStatus.PARTIAL
            missing_info.append("The chat records a target/plan or pending status, but does not confirm final completion.")

        # Rank primary pool by subject-token coverage so dense-only tangential neighbors don't eclipse exact chronological updates
        def _subj_hits(cand: RetrievedCandidate) -> int:
            if not expanded_subjects:
                return 0
            toks = set(re.findall(r"[a-zA-Z0-9_]+", cand.excerpt.lower()))
            return len(expanded_subjects.intersection(toks))

        if subject_topics and parsed.intent != QueryIntent.TIMELINE and not parsed.date_range:
            subject_matched = [
                c for c in verified_candidates
                if _subj_hits(c) > 0 or "canonical_decision" in c.matched_routes or "knowledge_graph" in c.matched_routes
            ]
            if subject_matched:
                # Prefer concrete statements over pure agenda prompts unless only agenda lines exist
                non_agenda = [c for c in subject_matched if "agenda:" not in c.excerpt.lower()]
                primary_pool = non_agenda if non_agenda else subject_matched
            else:
                primary_pool = verified_candidates
        else:
            primary_pool = verified_candidates

        # Select primary latest and earlier items (surface confirmed decisions overriding earlier proposals)
        primary_decision_cands = [c for c in decision_cands if c in primary_pool] or decision_cands
        if (parsed.intent == QueryIntent.DECISION_HISTORY or any("canonical_decision" in c.matched_routes for c in primary_pool)) and primary_decision_cands:
            latest_item = primary_decision_cands[-1]
            earlier_item = (
                primary_decision_cands[0]
                if primary_decision_cands[0].message_id != latest_item.message_id
                else (primary_pool[0] if primary_pool[0].message_id != latest_item.message_id else None)
            )
            ordered_for_claims = [latest_item] + [c for c in reversed(primary_pool[-5:]) if c.message_id != latest_item.message_id]
        else:
            latest_item = primary_pool[-1]
            earlier_pool = [c for c in primary_pool if c.message_id != latest_item.message_id]
            earlier_item = earlier_pool[0] if earlier_pool else (
                verified_candidates[0] if verified_candidates[0].message_id != latest_item.message_id else None
            )
            ordered_for_claims = list(reversed(primary_pool[-5:]))
            if has_reversal and earlier_item and earlier_item not in ordered_for_claims:
                ordered_for_claims.append(earlier_item)

        for c in ordered_for_claims[:5]:
            if not c.evidence_id:
                continue
            ep_state = cls._classify_epistemic_state(c.excerpt)
            who = c.sender or c.source_filename
            loc_parts = []
            if c.page_number:
                loc_parts.append(f"Page {c.page_number}")
            if c.slide_number:
                loc_parts.append(f"Slide {c.slide_number}")
            if c.sheet_name:
                loc_parts.append(f"Sheet {c.sheet_name}")
            if c.cell_range:
                loc_parts.append(str(c.cell_range))
            if not loc_parts and c.heading:
                loc_parts.append(c.heading)
            when = c.raw_timestamp or (
                f"Line {c.line_start}" if c.line_start else (", ".join(loc_parts) if loc_parts else "Source record")
            )
            claim_str = f"[{who}, {when}]: \"{c.excerpt}\""
            claims.append(AnswerClaim(
                claim_text=claim_str,
                evidence_ids=[c.evidence_id],
                epistemic_status=ep_state
            ))

        # Resolve all citations via server-side CitationResolver
        ev_id_set = list(dict.fromkeys(eid for cl in claims for eid in cl.evidence_ids))
        resolved_citations = [
            cit for eid in ev_id_set
            if (cit := EvidenceRepository.resolve_citation(workspace_id, eid)) is not None
        ]
        cit_by_eid = {cit.evidence_id: cit for cit in resolved_citations}

        # Detect cross-document / cross-version disagreements on overlapping document blocks
        doc_cands = [c for c in primary_pool if c.target_type == "document_block"]
        doc_conflicts: list[tuple[RetrievedCandidate, RetrievedCandidate, list[str]]] = []
        if len({(d.source_id, d.source_filename) for d in doc_cands}) >= 2:
            for i, da in enumerate(doc_cands):
                for db in doc_cands[i + 1:]:
                    if da.source_id != db.source_id:
                        sigs = _detect_semantic_signals(da.excerpt, db.excerpt)
                        if sigs:
                            doc_conflicts.append((da, db, sigs))
                            break
                if doc_conflicts:
                    break

        if doc_conflicts:
            da, db, sigs = doc_conflicts[0]
            ca = cit_by_eid.get(da.evidence_id or "")
            cb = cit_by_eid.get(db.evidence_id or "")
            va = f"v{ca.source_version}" if ca else "v1"
            vb = f"v{cb.source_version}" if cb else "v1"
            conflict_note = (
                f"Conflicting document records between {da.source_filename} ({va}) and "
                f"{db.source_filename} ({vb}): {'; '.join(sigs)}"
            )
            if conflict_note not in missing_info:
                missing_info.append(conflict_note)
            if result_status == AnswerStatus.SUPPORTED:
                result_status = AnswerStatus.PARTIAL

        # Helper to format human-readable location & version cleanly
        def _fmt_loc(cand: RetrievedCandidate) -> tuple[str, str]:
            cit = cit_by_eid.get(cand.evidence_id or "")
            who_str = cand.sender or (
                f"{cand.source_filename} (v{cit.source_version})" if cit else cand.source_filename
            )
            if cand.raw_timestamp:
                return who_str, cand.raw_timestamp
            if cand.line_start:
                return who_str, f"Line {cand.line_start}"
            loc_bits = []
            if cand.page_number:
                loc_bits.append(f"Page {cand.page_number}")
            if cand.slide_number:
                loc_bits.append(f"Slide {cand.slide_number}")
            if cand.sheet_name:
                loc_bits.append(f"Sheet {cand.sheet_name}")
            if cand.cell_range:
                loc_bits.append(str(cand.cell_range))
            if not loc_bits and cand.heading:
                loc_bits.append(cand.heading)
            return who_str, (", ".join(loc_bits) if loc_bits else "Source record")

        # Build fluent grounded summary text (or optional bounded LLM draft)
        llm_text = cls._optional_llm_draft(resolved_q, target_lang, resolved_citations)
        if llm_text:
            ans_text = llm_text
        else:
            latest_who, latest_when = _fmt_loc(latest_item)

            if target_lang == "hinglish":
                parts: list[str] = []
                if result_status == AnswerStatus.PARTIAL:
                    parts.append("Chat/documents mein poori confirmation nahi hai (partial information or conflict available):")
                parts.append(f"Latest update ({latest_when}, {latest_who}): \"{latest_item.excerpt}\"")
                if earlier_item:
                    f_who, f_when = _fmt_loc(earlier_item)
                    parts.append(f"Isse pehle / Doosra source ({f_when}, {f_who}): \"{earlier_item.excerpt}\"")
                if doc_conflicts:
                    da, db, sigs = doc_conflicts[0]
                    da_who, da_when = _fmt_loc(da)
                    db_who, db_when = _fmt_loc(db)
                    parts.append(
                        f"Conflict detected: {da_who} [{da_when}] (\"{da.excerpt[:160]}\") vs "
                        f"{db_who} [{db_when}] (\"{db.excerpt[:160]}\")"
                    )
                if missing_info:
                    parts.append(f"Missing/Unconfirmed: {'; '.join(missing_info)}")
                ans_text = "\n\n".join(parts)
            else:
                parts = []
                if result_status == AnswerStatus.PARTIAL:
                    parts.append("The sources provide partial or conflicting information:")
                parts.append(f"Latest recorded evidence ({latest_when}, {latest_who}): \"{latest_item.excerpt}\"")
                if earlier_item:
                    f_who, f_when = _fmt_loc(earlier_item)
                    parts.append(f"Earlier / Alternate context ({f_when}, {f_who}): \"{earlier_item.excerpt}\"")
                if doc_conflicts:
                    da, db, _ = doc_conflicts[0]
                    da_who, da_when = _fmt_loc(da)
                    db_who, db_when = _fmt_loc(db)
                    parts.append(
                        f"Disagreement between documents: {da_who} [{da_when}] (\"{da.excerpt[:160]}\") vs "
                        f"{db_who} [{db_when}] (\"{db.excerpt[:160]}\")"
                    )
                if missing_info:
                    parts.append(f"Unconfirmed / Missing: {'; '.join(missing_info)}")
                ans_text = "\n\n".join(parts)

        confidence = round(min(0.98, max(0.35, latest_item.final_score)), 2) if result_status == AnswerStatus.SUPPORTED else 0.55

        return cls._persist_turn_and_answer(
            workspace_id=workspace_id,
            session_id=session_id,
            question=payload.question,
            resolved_question=resolved_q,
            answer_text=ans_text,
            result_status=result_status,
            language=target_lang,
            confidence=confidence,
            route_used=ret.route_plan,
            claims=claims,
            citations=resolved_citations,
            missing_information=missing_info,
            related_context=[],
            as_of_date=payload.as_of_date,
            clarification_needed=needs_clarif,
        )

    @staticmethod
    def _persist_turn_and_answer(
        workspace_id: str,
        session_id: str,
        question: str,
        resolved_question: str,
        answer_text: str,
        result_status: AnswerStatus,
        language: str,
        confidence: float,
        route_used: list[str],
        claims: list[AnswerClaim],
        citations: list[ResolvedCitation],
        missing_information: list[str],
        related_context: list[ResolvedCitation],
        as_of_date: str | None,
        clarification_needed: bool,
        next_actions: list[dict[str, str]] | None = None,
    ) -> AskResponse:
        now = datetime.now(timezone.utc).isoformat()
        turn_id = str(uuid.uuid4())
        answer_id = str(uuid.uuid4())

        with get_db() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                INSERT INTO query_turns (id, session_id, workspace_id, question, language, route_selected, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (turn_id, session_id, workspace_id, question, language, "+".join(route_used), now)
            )
            cursor.execute(
                """
                INSERT INTO answers (
                    id, turn_id, workspace_id, answer_text, result_status, language,
                    confidence, schema_version, created_at, claims_json, related_context_json,
                    missing_info_json, as_of_date, resolved_question
                ) VALUES (?, ?, ?, ?, ?, ?, ?, '1.0', ?, ?, ?, ?, ?, ?)
                """,
                (
                    answer_id, turn_id, workspace_id, answer_text, result_status.value, language,
                    confidence, now, json.dumps([c.model_dump() for c in claims]),
                    json.dumps([rc.evidence_id for rc in related_context]),
                    json.dumps(missing_information), as_of_date, resolved_question
                )
            )
            for cit in citations:
                cursor.execute(
                    """
                    INSERT INTO answer_evidence (id, answer_id, workspace_id, evidence_id, claim_text, relevance_score)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (str(uuid.uuid4()), answer_id, workspace_id, cit.evidence_id, cit.exact_excerpt[:200], 1.0)
                )
            cursor.execute(
                "UPDATE query_sessions SET updated_at = ? WHERE id = ?",
                (now, session_id)
            )

        default_next = next_actions if next_actions is not None else (
            [
                {"id": "suggest_reply", "label": "Suggest Reply", "target_tab": "workflows"},
                {"id": "show_dependencies", "label": "View Dependencies", "target_tab": "dependencies"},
                {"id": "generate_report", "label": "Generate Handover", "target_tab": "reports"},
            ] if result_status != AnswerStatus.NOT_FOUND else [
                {"id": "find_knowledge_gaps", "label": "Find Knowledge Gaps", "target_tab": "overview"},
            ]
        )

        telemetry.incr("query_count")
        if result_status == AnswerStatus.NOT_FOUND:
            telemetry.incr("abstention_count")
        telemetry.log_event(
            "assistant_answer_persisted",
            workspace_id=workspace_id,
            status=result_status.value,
            meta={
                "route": "+".join(route_used),
                "citation_count": len(citations),
                "claim_count": len(claims),
                "language": language,
            },
        )

        return AskResponse(
            session_id=session_id,
            turn_id=turn_id,
            answer_id=answer_id,
            question=question,
            resolved_question=resolved_question,
            answer_text=answer_text,
            result_status=result_status,
            language=language,
            confidence=confidence,
            route_used=route_used,
            claims=claims,
            citations=citations,
            missing_information=missing_information,
            related_context=related_context,
            next_actions=default_next,
            clarification_needed=clarification_needed,
            created_at=now
        )

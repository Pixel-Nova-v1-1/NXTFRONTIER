"""Single Central AI Agent Orchestrator for Nova Study."""

import asyncio
import json
import time
from typing import Any, Optional

from loguru import logger

from nova_study.ai.gemini_client import gemini_client, is_gemini_configured
from nova_study.ai.tools import ORCHESTRATOR_TOOLS
from nova_study.config import (
    AGENT_MAX_TOOL_CALLS,
    AGENT_TOOL_TIMEOUT_SECONDS,
    DEFAULT_USER_ID,
)
from nova_study.database.connection import db_execute, db_fetch_one, new_id, now_iso
from nova_study.exceptions import InvalidInputError

TOOL_DESCRIPTIONS = {
    "retrieve_study_material": "Search the student's uploaded study materials for relevant excerpts with page/slide citations.",
    "explain_concept": "Explain a concept clearly using retrieved excerpts at simple, standard, or detailed depth.",
    "generate_quiz": "Generate a quiz grounded in the student's study materials.",
    "evaluate_answer": "Score a quiz attempt and update concept mastery.",
    "analyse_mistakes": "Inspect recurring mistakes and misconceptions for a subject or concept.",
    "get_student_mastery": "Fetch the student's persistent mastery metrics across concepts.",
    "identify_knowledge_gaps": "Identify weak concepts, weak prerequisites, and under-assessed topics.",
    "get_prerequisites": "Inspect prerequisite relationships between concepts.",
    "recommend_learning_activity": "Generate prioritized adaptive next-step recommendations.",
    "update_learning_progress": "Record a completed study activity on a concept.",
}


def _heuristic_tool_plan(
    message: str,
    subject_id: Optional[str],
    material_id: Optional[str],
    depth: str,
) -> tuple[str, list[dict[str, Any]]]:
    """Deterministic fallback tool planner when fast routing suffices or planning JSON is skipped."""
    lower = message.lower()
    calls: list[dict[str, Any]] = []

    if any(k in lower for k in ("weak", "gap", "struggling", "mistake", "misconception")):
        intent = "gap_analysis"
        calls.append({"tool": "identify_knowledge_gaps", "args": {"subject_id": subject_id}})
        if subject_id:
            calls.append({"tool": "analyse_mistakes", "args": {"subject_id": subject_id, "use_semantic": False}})
        return intent, calls

    if any(k in lower for k in ("recommend", "next", "what should i study", "learning path", "plan")):
        intent = "learning_recommendation"
        calls.append({"tool": "recommend_learning_activity", "args": {"subject_id": subject_id, "limit": 5}})
        return intent, calls

    if any(k in lower for k in ("mastery", "progress", "how am i doing", "score")):
        intent = "mastery_status"
        calls.append({"tool": "get_student_mastery", "args": {"subject_id": subject_id}})
        return intent, calls

    if any(k in lower for k in ("prerequisite", "before learning", "depend")):
        intent = "prerequisite_check"
        calls.append({"tool": "get_prerequisites", "args": {"subject_id": subject_id}})
        return intent, calls

    if any(k in lower for k in ("quiz me", "generate a quiz", "make a quiz", "test me on")):
        intent = "quiz_generation"
        if subject_id:
            calls.append(
                {
                    "tool": "generate_quiz",
                    "args": {
                        "subject_id": subject_id,
                        "material_id": material_id,
                        "topic": message[:100],
                        "num_questions": 5,
                    },
                }
            )
            return intent, calls

    intent = "tutor_rag_qa"
    calls.append(
        {
            "tool": "retrieve_study_material",
            "args": {
                "query": message,
                "subject_id": subject_id,
                "material_id": material_id,
                "limit": 5,
            },
        }
    )
    if subject_id:
        calls.append({"tool": "get_student_mastery", "args": {"subject_id": subject_id}})
    return intent, calls


class NovaStudyOrchestrator:
    """Single central agent orchestrator coordinating controlled learning tools."""

    async def handle_message(
        self,
        *,
        message: str,
        subject_id: Optional[str] = None,
        material_id: Optional[str] = None,
        session_id: Optional[str] = None,
        explanation_depth: str = "standard",
        user_id: str = DEFAULT_USER_ID,
    ) -> dict[str, Any]:
        """Process one student turn with strict tool limits, citations, and activity timeline."""
        if not message or not message.strip():
            raise InvalidInputError("Message cannot be empty")

        depth = explanation_depth if explanation_depth in ("simple", "standard", "detailed") else "standard"
        started = time.perf_counter()

        subject = (
            await db_fetch_one("SELECT id, name, description FROM subjects WHERE id = ?", (subject_id,))
            if subject_id
            else None
        )
        material = (
            await db_fetch_one("SELECT id, title, file_name FROM study_materials WHERE id = ?", (material_id,))
            if material_id
            else None
        )

        # Load or create learning session
        now = now_iso()
        history: list[dict[str, Any]] = []
        if session_id:
            sess = await db_fetch_one("SELECT * FROM learning_sessions WHERE id = ?", (session_id,))
            if sess:
                try:
                    history = json.loads(sess["messages_json"] or "[]")
                except Exception:
                    history = []
            else:
                session_id = None

        if not session_id:
            session_id = new_id("ses")
            title = message.strip()[:60]
            await db_execute(
                """
                INSERT INTO learning_sessions (
                    id, user_id, subject_id, material_id, session_type, title,
                    messages_json, explanation_depth, duration_seconds, created_at, updated_at
                ) VALUES (?, ?, ?, ?, 'tutor', ?, '[]', ?, 0, ?, ?)
                """,
                (session_id, user_id, subject_id, material_id, title, depth, now, now),
            )

        # Step 1: Plan which controlled tools are needed (deterministic first, Gemini router optional)
        intent, planned_calls = _heuristic_tool_plan(message, subject_id, material_id, depth)
        planned_calls = planned_calls[:AGENT_MAX_TOOL_CALLS]

        # Step 2: Execute validated tools with strict timeout & count cap
        tool_results: list[dict[str, Any]] = []
        activity_timeline: list[dict[str, str]] = []
        citations: list[dict[str, Any]] = []
        generated_quiz: Optional[dict[str, Any]] = None

        for call in planned_calls[:AGENT_MAX_TOOL_CALLS]:
            tool_name = str(call.get("tool", ""))
            tool_fn = ORCHESTRATOR_TOOLS.get(tool_name)
            if not tool_fn:
                continue
            args = dict(call.get("args") or {})
            t_start = time.perf_counter()
            try:
                res = await asyncio.wait_for(
                    tool_fn(**args),
                    timeout=AGENT_TOOL_TIMEOUT_SECONDS,
                )
                elapsed = int((time.perf_counter() - t_start) * 1000)
                tool_results.append({"tool": tool_name, "status": "ok", "output": res})

                if tool_name == "retrieve_study_material":
                    chunks = res.get("chunks", [])
                    for ch in chunks:
                        citations.append(
                            {
                                "chunk_id": ch["chunk_id"],
                                "material_id": ch["material_id"],
                                "material_title": ch["material_title"],
                                "page_number": ch.get("page_number"),
                                "slide_number": ch.get("slide_number"),
                                "citation": ch["citation"],
                                "excerpt": ch["content"][:280],
                            }
                        )
                    summary = f"Retrieved {len(chunks)} relevant excerpt(s) from study materials"
                elif tool_name == "identify_knowledge_gaps":
                    summary = f"Analyzed {res.get('count', 0)} knowledge gap(s)"
                elif tool_name == "get_student_mastery":
                    summary = f"Checked mastery across {res.get('count', 0)} concept(s)"
                elif tool_name == "recommend_learning_activity":
                    summary = f"Generated {res.get('count', 0)} adaptive recommendation(s)"
                elif tool_name == "analyse_mistakes":
                    summary = f"Reviewed {res.get('total_records', 0)} mistake record(s)"
                elif tool_name == "get_prerequisites":
                    summary = "Checked concept prerequisite relationships"
                elif tool_name == "generate_quiz":
                    generated_quiz = res
                    summary = f"Generated a {res.get('question_count', 0)}-question quiz"
                else:
                    summary = f"Executed {tool_name}"

                activity_timeline.append(
                    {
                        "tool": tool_name,
                        "status": "completed",
                        "summary": summary,
                        "duration_ms": str(elapsed),
                    }
                )
            except Exception as exc:
                elapsed = int((time.perf_counter() - t_start) * 1000)
                logger.warning(f"Orchestrator tool {tool_name} failed: {exc}")
                tool_results.append({"tool": tool_name, "status": "error", "error": str(exc)})
                activity_timeline.append(
                    {
                        "tool": tool_name,
                        "status": "failed",
                        "summary": f"{tool_name} could not complete: {str(exc)[:100]}",
                        "duration_ms": str(elapsed),
                    }
                )

        # Step 3: Synthesize concise, grounded response
        status = "success"
        error_msg: Optional[str] = None
        suggested_followups: list[str] = []

        try:
            answer_text, suggested_followups = await self._synthesize_response(
                message=message,
                subject=subject,
                material=material,
                depth=depth,
                history=history[-4:],
                tool_results=tool_results,
                citations=citations,
                generated_quiz=generated_quiz,
            )
        except Exception as exc:
            status = "error"
            error_msg = str(exc)
            raise

        # Step 4: Persist session turn & agent execution log
        latency_ms = int((time.perf_counter() - started) * 1000)
        history.append({"role": "user", "content": message, "timestamp": now})
        history.append(
            {
                "role": "assistant",
                "content": answer_text,
                "citations": citations,
                "activity_timeline": activity_timeline,
                "suggested_followups": suggested_followups,
                "quiz_id": generated_quiz["id"] if generated_quiz else None,
                "timestamp": now_iso(),
            }
        )

        await db_execute(
            """
            UPDATE learning_sessions
            SET messages_json = ?, explanation_depth = ?, updated_at = ?
            WHERE id = ?
            """,
            (json.dumps(history[-40:]), depth, now_iso(), session_id),
        )
        await db_execute(
            """
            INSERT INTO agent_execution_logs (
                id, session_id, user_id, user_query, intent, tool_calls_json,
                tool_count, latency_ms, status, error_message, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                new_id("log"),
                session_id,
                user_id,
                message[:500],
                intent,
                json.dumps(activity_timeline),
                len(activity_timeline),
                latency_ms,
                status,
                error_msg,
                now_iso(),
            ),
        )

        return {
            "session_id": session_id,
            "intent": intent,
            "answer": answer_text,
            "citations": citations,
            "activity_timeline": activity_timeline,
            "suggested_followups": suggested_followups,
            "generated_quiz": generated_quiz,
            "latency_ms": latency_ms,
        }

    async def _synthesize_response(
        self,
        *,
        message: str,
        subject: Optional[dict[str, Any]],
        material: Optional[dict[str, Any]],
        depth: str,
        history: list[dict[str, Any]],
        tool_results: list[dict[str, Any]],
        citations: list[dict[str, Any]],
        generated_quiz: Optional[dict[str, Any]],
    ) -> tuple[str, list[str]]:
        if generated_quiz:
            q_count = generated_quiz.get("question_count", 0)
            return (
                f"I generated a **{generated_quiz['difficulty']}** quiz titled **{generated_quiz['title']}** with **{q_count} questions** grounded in your study materials. You can take it directly in the **Assessments** workspace.",
                [
                    "What concepts does this quiz focus on?",
                    "Explain the hardest topic from this quiz in simple terms",
                ],
            )

        subject_label = subject["name"] if subject else "General Study"
        depth_instruction = {
            "simple": "Use simple, intuitive language, short paragraphs, and a clear everyday analogy.",
            "standard": "Provide a clear structured explanation with key points, an example, and inline citations.",
            "detailed": "Provide an in-depth explanation with step-by-step reasoning, an example, common misconceptions to avoid, and inline citations.",
        }[depth]

        has_rag_chunks = any(
            tr["tool"] == "retrieve_study_material" and tr["status"] == "ok" and tr["output"].get("count", 0) > 0
            for tr in tool_results
        )
        non_rag_results = [tr for tr in tool_results if tr["tool"] != "retrieve_study_material"]

        # If a student asks a question and no uploaded chunks exist for that subject/query
        if (
            any(tr["tool"] == "retrieve_study_material" for tr in tool_results)
            and not has_rag_chunks
            and not non_rag_results
        ):
            return (
                f"I couldn't find any uploaded study material in **{subject_label}** matching your question. Upload a PDF, PowerPoint, Word document, Markdown/text notes, or study image first so I can answer directly from your materials with page/slide citations.",
                [
                    "How do I upload study materials?",
                    "What file formats are supported?",
                ],
            )

        if not is_gemini_configured():
            # Honest deterministic response using tool outputs when Gemini API key is absent
            if citations:
                excerpts = "\n\n".join(
                    f"- **[{c['citation']}]**: {c['excerpt']}..." for c in citations[:3]
                )
                return (
                    f"**Gemini API key is not configured**, so AI synthesis is unavailable. However, here are the most relevant excerpts retrieved directly from your **{subject_label}** materials:\n\n{excerpts}",
                    ["Configure GEMINI_API_KEY in backend .env to enable full tutor explanations."],
                )
            for tr in tool_results:
                if tr["status"] == "ok":
                    return (
                        f"Here is the deterministic learning data retrieved for **{subject_label}**:\n\n```json\n{json.dumps(tr['output'], indent=2)[:1500]}\n```",
                        [],
                    )

        recent_turns = "\n".join(
            f"{t['role'].upper()}: {t['content'][:400]}" for t in history
        )
        tool_context = json.dumps(
            [
                {"tool": tr["tool"], "output": tr.get("output") or tr.get("error")}
                for tr in tool_results
            ],
            indent=2,
        )[:10_000]

        prompt = f"""Subject: {subject_label}
{f"Focused Material: {material['title']}" if material else ""}
Explanation Depth: {depth} ({depth_instruction})

Recent Conversation:
{recent_turns or "(new session)"}

Student Request:
{message}

Tool Results (ground truth from student's materials and learning profile):
{tool_context}

Respond with JSON only:
{{
  "answer": "Markdown-formatted tutor response grounded ONLY in the Tool Results. Cite sources inline as [Title (p. X)] or [Title (Slide Y)] whenever using study material excerpts. If the uploaded materials do not contain the answer, state that explicitly instead of guessing.",
  "suggested_followups": ["2-3 concise follow-up questions the student might ask next"]
}}"""

        result = await gemini_client.generate_json(
            prompt,
            system_instruction=(
                "You are Nova Study's adaptive AI Tutor. Never fabricate facts or citations outside the provided Tool Results. "
                "Keep explanations clear, supportive, and tailored to the requested depth."
            ),
            temperature=0.25,
            max_output_tokens=1600,
        )
        if isinstance(result, dict):
            answer = str(result.get("answer") or "").strip()
            followups = [
                str(f).strip()
                for f in (result.get("suggested_followups") or [])
                if str(f).strip()
            ][:3]
            if answer:
                return answer, followups

        return "I processed your request, but could not format the explanation cleanly. Please try asking again.", []


orchestrator = NovaStudyOrchestrator()

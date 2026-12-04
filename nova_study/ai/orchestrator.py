"""Single Central AI Agent Orchestrator routed across Gemini, GroqCloud, and NVIDIA NIM."""

import asyncio
import json
import os
import time
from typing import Any, Optional

from loguru import logger

from nova_study import config as cfg
from nova_study.ai.base import AIRequest, ComplexityTier, TaskType
from nova_study.ai.model_router import model_router
from nova_study.ai.prompt_registry import TUTOR_SYSTEM_PROMPT, build_tutor_synthesis_prompt
from nova_study.ai.response_validator import validate_tool_arguments, validate_tutor_payload
from nova_study.ai.security import redact_secrets
from nova_study.ai.task_classifier import classify_orchestrator_turn
from nova_study.ai.tools import ORCHESTRATOR_TOOLS
from nova_study.database.connection import db_execute, db_fetch_one, new_id, now_iso
from nova_study.exceptions import InvalidInputError


def _get_max_tool_calls() -> int:
    raw = os.environ.get("AI_MAX_TOOL_CALLS", "").strip() or os.environ.get("AGENT_MAX_TOOL_CALLS", "").strip()
    return max(1, min(8, int(raw))) if raw else cfg.AI_MAX_TOOL_CALLS


class NovaStudyOrchestrator:
    """Single central agent orchestrator coordinating controlled learning tools across AI providers."""

    async def handle_message(
        self,
        *,
        message: str,
        subject_id: Optional[str] = None,
        material_id: Optional[str] = None,
        session_id: Optional[str] = None,
        explanation_depth: str = "standard",
        user_id: str = cfg.DEFAULT_USER_ID,
    ) -> dict[str, Any]:
        """Process one student turn with strict tool validation, multi-provider routing, and citations."""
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

        # Step 1: Classify turn intent, task type, complexity tier, and controlled tool plan
        turn = classify_orchestrator_turn(message, subject_id, material_id, depth)
        max_tools = _get_max_tool_calls()
        planned_calls = turn.planned_tools[:max_tools]

        # Step 2: Validate arguments with Pydantic & execute predefined tools with timeout
        tool_results: list[dict[str, Any]] = []
        activity_timeline: list[dict[str, str]] = []
        citations: list[dict[str, Any]] = []
        generated_quiz: Optional[dict[str, Any]] = None

        for call in planned_calls:
            tool_name = str(call.get("tool", ""))
            tool_fn = ORCHESTRATOR_TOOLS.get(tool_name)
            if not tool_fn:
                continue
            t_start = time.perf_counter()
            try:
                validated_args = validate_tool_arguments(tool_name, dict(call.get("args") or {}))
                res = await asyncio.wait_for(
                    tool_fn(**validated_args),
                    timeout=cfg.AGENT_TOOL_TIMEOUT_SECONDS,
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
                safe_err = redact_secrets(exc)
                logger.warning(f"Orchestrator tool {tool_name} failed: {safe_err}")
                tool_results.append({"tool": tool_name, "status": "error", "error": safe_err})
                activity_timeline.append(
                    {
                        "tool": tool_name,
                        "status": "failed",
                        "summary": f"{tool_name} could not complete: {safe_err[:100]}",
                        "duration_ms": str(elapsed),
                    }
                )

        # Step 3: Synthesize concise, grounded response via Central Model Router
        status = "success"
        error_msg: Optional[str] = None
        suggested_followups: list[str] = []
        routed_meta: Optional[dict[str, Any]] = None

        try:
            answer_text, suggested_followups, routed_meta = await self._synthesize_response(
                message=message,
                subject=subject,
                material=material,
                depth=depth,
                history=history[-4:],
                tool_results=tool_results,
                citations=citations,
                generated_quiz=generated_quiz,
                task_type=turn.task_type,
                complexity=turn.complexity,
                escalation_reason=turn.escalation_reason,
                user_id=user_id,
            )
            if routed_meta:
                fb_note = " (fallback)" if routed_meta.get("fallback_used") else ""
                activity_timeline.append(
                    {
                        "tool": "model_router",
                        "status": "completed",
                        "summary": f"Routed synthesis to {routed_meta['provider']} ({routed_meta['model']}){fb_note}",
                        "duration_ms": str(routed_meta.get("latency_ms", 0)),
                    }
                )
        except Exception as exc:
            status = "error"
            error_msg = redact_secrets(exc)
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
                turn.intent,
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
            "intent": turn.intent,
            "answer": answer_text,
            "citations": citations,
            "activity_timeline": activity_timeline,
            "suggested_followups": suggested_followups,
            "generated_quiz": generated_quiz,
            "latency_ms": latency_ms,
            "routed_provider": routed_meta["provider"] if routed_meta else None,
            "routed_model": routed_meta["model"] if routed_meta else None,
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
        task_type: TaskType,
        complexity: ComplexityTier,
        escalation_reason: Optional[str],
        user_id: str,
    ) -> tuple[str, list[str], Optional[dict[str, Any]]]:
        if generated_quiz:
            q_count = generated_quiz.get("question_count", 0)
            return (
                f"I generated a **{generated_quiz['difficulty']}** quiz titled **{generated_quiz['title']}** with **{q_count} questions** grounded in your study materials. You can take it directly in the **Assessments** workspace.",
                [
                    "What concepts does this quiz focus on?",
                    "Explain the hardest topic from this quiz in simple terms",
                ],
                None,
            )

        subject_label = subject["name"] if subject else "General Study"
        has_rag_chunks = any(
            tr["tool"] == "retrieve_study_material" and tr["status"] == "ok" and tr["output"].get("count", 0) > 0
            for tr in tool_results
        )
        non_rag_results = [tr for tr in tool_results if tr["tool"] != "retrieve_study_material"]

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
                None,
            )

        if not model_router.is_any_provider_configured():
            if citations:
                excerpts = "\n\n".join(
                    f"- **[{c['citation']}]**: {c['excerpt']}..." for c in citations[:3]
                )
                return (
                    f"**No AI provider API keys are configured**, so AI synthesis is unavailable. However, here are the most relevant excerpts retrieved directly from your **{subject_label}** materials:\n\n{excerpts}",
                    ["Configure GEMINI_API_KEY, GROQ_API_KEY, or NVIDIA_API_KEY in backend .env to enable full tutor explanations."],
                    None,
                )
            for tr in tool_results:
                if tr["status"] == "ok":
                    return (
                        f"Here is the deterministic learning data retrieved for **{subject_label}**:\n\n```json\n{json.dumps(tr['output'], indent=2)[:1500]}\n```",
                        [],
                        None,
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
        )[:9_500]

        prompt = build_tutor_synthesis_prompt(
            subject_label=subject_label,
            material_title=material["title"] if material else None,
            depth=depth,
            recent_turns=recent_turns,
            student_message=message,
            tool_context_json=tool_context,
        )

        ai_resp = await model_router.route_request(
            AIRequest(
                task=task_type,
                prompt=prompt,
                system_instruction=TUTOR_SYSTEM_PROMPT,
                temperature=0.25,
                max_output_tokens=1600,
                expect_json=True,
                complexity=complexity,
                cache_kind=f"tutor_{depth}" if not history else None,
                cache_ttl_hours=6,
                user_id=user_id,
                escalation_reason=escalation_reason,
            )
        )
        validated = validate_tutor_payload(ai_resp.parsed_json)
        followups = [str(f).strip() for f in validated.suggested_followups if str(f).strip()][:3]
        return (
            validated.answer.strip(),
            followups,
            {
                "provider": ai_resp.provider,
                "model": ai_resp.model,
                "latency_ms": ai_resp.latency_ms,
                "fallback_used": ai_resp.fallback_used,
            },
        )


orchestrator = NovaStudyOrchestrator()

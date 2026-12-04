"""Rule-based knowledge gap detection with optional Gemini semantic mistake summary."""

from datetime import datetime, timezone
from typing import Any, Optional

from nova_study.ai.base import AIRequest, ComplexityTier, TaskType
from nova_study.ai.model_router import model_router
from nova_study.ai.prompt_registry import MISTAKE_COACH_SYSTEM_PROMPT
from nova_study.ai.tutor_context import fetch_recent_tutor_context
from nova_study.database.connection import db_fetch_all, get_active_user_id


async def detect_knowledge_gaps(
    subject_id: Optional[str] = None,
    user_id: Optional[str] = None,
) -> list[dict[str, Any]]:
    """Identify weak concepts, recurring misconceptions, weak prerequisites, and under-assessed topics."""
    uid = user_id or get_active_user_id()
    where_sub = "WHERE s.user_id = ? AND c.subject_id = ?" if subject_id else "WHERE s.user_id = ?"
    params: tuple[Any, ...] = (uid, uid, subject_id) if subject_id else (uid, uid)

    concepts = await db_fetch_all(
        f"""
        SELECT
            c.id AS concept_id,
            c.subject_id,
            s.name AS subject_name,
            c.name AS concept_name,
            c.difficulty,
            COALESCE(m.attempts_count, 0) AS attempts_count,
            COALESCE(m.correct_count, 0) AS correct_count,
            COALESCE(m.accuracy, 0.0) AS accuracy,
            COALESCE(m.mastery_score, 0.0) AS mastery_score,
            COALESCE(m.mastery_level, 'not_started') AS mastery_level,
            COALESCE(m.repeated_mistakes_count, 0) AS repeated_mistakes_count,
            m.last_studied_at
        FROM concepts c
        JOIN subjects s ON s.id = c.subject_id
        LEFT JOIN student_mastery m ON m.concept_id = c.id AND m.user_id = ?
        {where_sub}
        ORDER BY mastery_score ASC, c.created_at ASC
        """,
        params,
    )

    if not concepts:
        return []

    prereqs = await db_fetch_all(
        """
        SELECT
            cp.concept_id,
            cp.prerequisite_concept_id,
            pc.name AS prerequisite_name,
            COALESCE(pm.mastery_score, 0.0) AS prerequisite_mastery,
            COALESCE(pm.mastery_level, 'not_started') AS prerequisite_level
        FROM concept_prerequisites cp
        JOIN concepts pc ON pc.id = cp.prerequisite_concept_id
        LEFT JOIN student_mastery pm ON pm.concept_id = cp.prerequisite_concept_id AND pm.user_id = ?
        """,
        (uid,),
    )
    prereq_by_concept: dict[str, list[dict[str, Any]]] = {}
    for p in prereqs:
        prereq_by_concept.setdefault(p["concept_id"], []).append(p)

    mistakes = await db_fetch_all(
        """
        SELECT concept_id, SUM(occurrence_count) AS total_mistakes,
               MAX(misconception_summary) AS latest_misconception
        FROM mistake_records
        WHERE user_id = ? AND resolved = 0
        GROUP BY concept_id
        """,
        (uid,),
    )
    mistakes_by_concept = {m["concept_id"]: m for m in mistakes}

    now = datetime.now(timezone.utc)
    gaps: list[dict[str, Any]] = []

    for c in concepts:
        cid = c["concept_id"]
        attempts = int(c["attempts_count"])
        accuracy = float(c["accuracy"])
        mastery = float(c["mastery_score"])
        level = c["mastery_level"]
        repeated = int(c["repeated_mistakes_count"])
        mistake_info = mistakes_by_concept.get(cid)
        weak_prereqs = [
            p
            for p in prereq_by_concept.get(cid, [])
            if float(p["prerequisite_mastery"]) < 0.55
        ]

        reasons: list[str] = []
        gap_types: list[str] = []
        severity = 0.0

        if attempts >= 2 and accuracy < 0.60:
            gap_types.append("low_accuracy")
            reasons.append(f"Accuracy is {round(accuracy * 100)}% across {attempts} attempts.")
            severity += 0.45

        if repeated >= 2 or (mistake_info and int(mistake_info["total_mistakes"]) >= 2):
            gap_types.append("repeated_misconception")
            summary = mistake_info["latest_misconception"] if mistake_info else "Recurring errors recorded"
            reasons.append(f"Repeated mistakes detected: {summary}.")
            severity += 0.35

        if weak_prereqs:
            gap_types.append("weak_prerequisite")
            names = ", ".join(p["prerequisite_name"] for p in weak_prereqs[:3])
            reasons.append(f"Prerequisite concept(s) need strengthening first: {names}.")
            severity += 0.35

        if c["last_studied_at"] and level != "mastered":
            try:
                last_dt = datetime.fromisoformat(str(c["last_studied_at"]).replace("Z", "+00:00"))
                days_ago = (now - last_dt).days
                if days_ago >= 7:
                    gap_types.append("needs_revision")
                    reasons.append(f"Not revised for {days_ago} days.")
                    severity += 0.2
            except Exception:
                pass

        if attempts < 2:
            gap_types.append("under_assessed")
            reasons.append(
                "Not yet assessed sufficiently (fewer than 2 attempts)."
                if attempts == 1
                else "Concept has not been assessed yet."
            )
            severity += 0.15

        if gap_types and (level != "mastered" or weak_prereqs):
            gaps.append(
                {
                    "concept_id": cid,
                    "concept_name": c["concept_name"],
                    "subject_id": c["subject_id"],
                    "subject_name": c["subject_name"],
                    "mastery_score": mastery,
                    "mastery_level": level,
                    "accuracy": accuracy,
                    "attempts_count": attempts,
                    "gap_types": gap_types,
                    "weak_prerequisites": [
                        {
                            "concept_id": p["prerequisite_concept_id"],
                            "name": p["prerequisite_name"],
                            "mastery_score": float(p["prerequisite_mastery"]),
                        }
                        for p in weak_prereqs
                    ],
                    "severity": round(min(1.0, severity), 2),
                    "reason": " ".join(reasons),
                }
            )

    gaps.sort(key=lambda g: (-g["severity"], g["mastery_score"], g["attempts_count"]))
    return gaps


async def analyze_mistakes_with_gemini(
    subject_id: str,
    concept_id: Optional[str] = None,
    user_id: Optional[str] = None,
) -> dict[str, Any]:
    """Summarize recurring mistake patterns, using Gemini only when multiple descriptive mistakes exist."""
    uid = user_id or get_active_user_id()
    where = "WHERE m.user_id = ? AND m.subject_id = ?"
    params: list[Any] = [uid, subject_id]
    if concept_id:
        where += " AND m.concept_id = ?"
        params.append(concept_id)

    rows = await db_fetch_all(
        f"""
        SELECT m.*, c.name AS concept_name
        FROM mistake_records m
        JOIN concepts c ON c.id = m.concept_id
        {where}
        ORDER BY m.occurrence_count DESC, m.last_seen_at DESC
        LIMIT 12
        """,
        tuple(params),
    )

    if not rows:
        return {
            "total_records": 0,
            "patterns": [],
            "semantic_summary": "No recurring mistakes recorded yet for this scope.",
        }

    patterns = [
        {
            "concept_id": r["concept_id"],
            "concept_name": r["concept_name"],
            "mistake_category": r["mistake_category"],
            "misconception_summary": r["misconception_summary"],
            "occurrence_count": int(r["occurrence_count"]),
        }
        for r in rows
    ]

    summary = None
    if model_router.is_any_provider_configured() and len(rows) >= 2:
        try:
            bullets = "\n".join(
                f"- Concept: {p['concept_name']} | Category: {p['mistake_category']} | Count: {p['occurrence_count']} | Detail: {p['misconception_summary']}"
                for p in patterns[:8]
            )
            tutor_ctx = await fetch_recent_tutor_context(
                user_id=uid, subject_id=subject_id, session_limit=3, turn_limit=6
            )
            tutor_section = (
                f"\n\nRecent AI Tutor study discussions:\n{tutor_ctx['formatted_context']}"
                if tutor_ctx["formatted_context"]
                else ""
            )
            ai_resp = await model_router.route_request(
                AIRequest(
                    task=TaskType.COMPLEX_MISTAKE_ANALYSIS,
                    prompt=(
                        "Analyze these stored student assessment mistakes and give 2-3 concise, encouraging sentences "
                        "identifying the root misconception, weak prerequisites if evident, and what to revise next:\n\n"
                        f"{bullets}{tutor_section}"
                    ),
                    system_instruction=MISTAKE_COACH_SYSTEM_PROMPT,
                    temperature=0.2,
                    max_output_tokens=320,
                    expect_json=False,
                    complexity=ComplexityTier.DEEP_REASONING,
                    cache_kind="mistake_summary",
                    cache_ttl_hours=6,
                    escalation_reason="multi_record_misconception_pattern",
                    user_id=uid,
                )
            )
            summary = ai_resp.text
        except Exception:
            summary = None

    if not summary:
        top = patterns[0]
        summary = (
            f"Top recurring gap is in {top['concept_name']} ({top['mistake_category']}, "
            f"{top['occurrence_count']} occurrences): {top['misconception_summary']}."
        )

    return {
        "total_records": len(rows),
        "patterns": patterns,
        "semantic_summary": summary,
    }

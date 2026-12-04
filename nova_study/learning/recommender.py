"""Deterministic adaptive learning path recommender with prerequisite gating."""

from datetime import datetime, timezone
from typing import Any, Optional

from nova_study.database.connection import (
    db_execute,
    db_executemany,
    db_fetch_all,
    get_active_user_id,
    new_id,
    now_iso,
)
from nova_study.learning.gap_detector import detect_knowledge_gaps
from services.progress import progress_broker


async def generate_learning_recommendations(
    *,
    subject_id: Optional[str] = None,
    user_id: Optional[str] = None,
    limit: int = 8,
    persist: bool = True,
    operation_id: Optional[str] = None,
) -> list[dict[str, Any]]:
    """Build prioritized learning recommendations respecting prerequisite readiness."""
    uid = user_id or get_active_user_id()

    def _emit(
        *,
        lifecycle: str,
        percent: float,
        stage: str,
        stage_label: str,
        description: Optional[str] = None,
    ) -> None:
        progress_broker.emit(
            operation_id,
            user_id=uid,
            operation_type="learning_path",
            lifecycle=lifecycle,  # type: ignore[arg-type]
            mode="determinate",
            percent=percent,
            stage=stage,
            stage_label=stage_label,
            description=description,
        )

    _emit(
        lifecycle="preparing",
        percent=15.0,
        stage="analyzing_history",
        stage_label="Analyzing study history & mastery",
        description="Loading concept mastery levels across your subjects...",
    )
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
            COALESCE(m.accuracy, 0.0) AS accuracy,
            COALESCE(m.mastery_score, 0.0) AS mastery_score,
            COALESCE(m.mastery_level, 'not_started') AS mastery_level,
            COALESCE(m.repeated_mistakes_count, 0) AS repeated_mistakes_count,
            m.last_studied_at
        FROM concepts c
        JOIN subjects s ON s.id = c.subject_id
        LEFT JOIN student_mastery m ON m.concept_id = c.id AND m.user_id = ?
        {where_sub}
        """,
        params,
    )

    if not concepts:
        _emit(
            lifecycle="completed",
            percent=100.0,
            stage="completed",
            stage_label="Learning path up to date",
            description="No concepts available to schedule yet.",
        )
        return []

    _emit(
        lifecycle="processing",
        percent=40.0,
        stage="identifying_gaps",
        stage_label="Checking prerequisites & knowledge gaps",
        description=f"Evaluating {len(concepts)} concept(s)...",
    )

    prereq_rows = await db_fetch_all(
        """
        SELECT
            cp.concept_id,
            cp.prerequisite_concept_id,
            pc.name AS prereq_name,
            COALESCE(pm.mastery_score, 0.0) AS prereq_mastery,
            COALESCE(pm.mastery_level, 'not_started') AS prereq_level
        FROM concept_prerequisites cp
        JOIN concepts pc ON pc.id = cp.prerequisite_concept_id
        LEFT JOIN student_mastery pm ON pm.concept_id = cp.prerequisite_concept_id AND pm.user_id = ?
        """,
        (user_id,),
    )
    prereqs_by_target: dict[str, list[dict[str, Any]]] = {}
    for pr in prereq_rows:
        prereqs_by_target.setdefault(pr["concept_id"], []).append(pr)

    gaps = await detect_knowledge_gaps(subject_id=subject_id, user_id=uid)
    gap_map = {g["concept_id"]: g for g in gaps}

    now = datetime.now(timezone.utc)
    candidates: list[dict[str, Any]] = []
    seen_concepts: set[str] = set()

    for c in concepts:
        cid = c["concept_id"]
        cname = c["concept_name"]
        sid = c["subject_id"]
        sname = c["subject_name"]
        attempts = int(c["attempts_count"])
        mastery = float(c["mastery_score"])
        level = c["mastery_level"]
        repeated = int(c["repeated_mistakes_count"])

        # Enforce prerequisite gate: if any required prerequisite is weak (< 0.55),
        # do NOT recommend advancing this concept yet.
        weak_prereqs = [
            p for p in prereqs_by_target.get(cid, []) if float(p["prereq_mastery"]) < 0.55
        ]
        if weak_prereqs:
            # Instead, emit or upgrade a high-priority prerequisite recommendation
            pr = sorted(weak_prereqs, key=lambda x: float(x["prereq_mastery"]))[0]
            pr_id = pr["prerequisite_concept_id"]
            pct = round(float(pr["prereq_mastery"]) * 100)
            prereq_note = f"{pr['prereq_name']} ({pct}% mastery) is a prerequisite for {cname}. Master it before advancing."
            if pr_id not in seen_concepts:
                seen_concepts.add(pr_id)
                candidates.append(
                    {
                        "subject_id": sid,
                        "subject_name": sname,
                        "concept_id": pr_id,
                        "concept_name": pr["prereq_name"],
                        "activity_type": "practice_weak" if float(pr["prereq_mastery"]) > 0 else "learn_concept",
                        "title": f"Strengthen prerequisite: {pr['prereq_name']}",
                        "reason": prereq_note,
                        "priority_score": 0.96,
                    }
                )
            else:
                for existing in candidates:
                    if existing["concept_id"] == pr_id:
                        existing["priority_score"] = max(existing["priority_score"], 0.96)
                        if "prerequisite" not in existing["reason"].lower():
                            existing["reason"] = f"{prereq_note} {existing['reason']}"
            continue

        if cid in seen_concepts:
            continue

        days_stale = 0
        if c["last_studied_at"]:
            try:
                last_dt = datetime.fromisoformat(str(c["last_studied_at"]).replace("Z", "+00:00"))
                days_stale = max(0, (now - last_dt).days)
            except Exception:
                pass

        gap = gap_map.get(cid)
        if level == "weak" and repeated >= 2:
            activity = "ask_tutor"
            title = f"Review misconceptions in {cname}"
            reason = gap["reason"] if gap else f"Repeated mistakes recorded in {cname} ({round(mastery * 100)}% mastery)."
            priority = 0.92
        elif level == "weak":
            activity = "practice_weak"
            title = f"Practise weak concept: {cname}"
            reason = f"Current mastery is {round(mastery * 100)}% across {attempts} attempt(s). Targeted practice will close this gap."
            priority = 0.85
        elif days_stale >= 7 and level != "mastered":
            activity = "revise_topic"
            title = f"Revise {cname}"
            reason = f"Last studied {days_stale} days ago. A short revision prevents retention decay."
            priority = 0.78
        elif attempts == 0:
            activity = "learn_concept"
            title = f"Learn {cname}"
            reason = f"Prerequisites are clear, and {cname} has not been studied or assessed yet."
            priority = 0.72
        elif attempts < 3:
            activity = "take_quiz"
            title = f"Take a quick quiz on {cname}"
            reason = f"Only {attempts} assessment attempt(s) so far. Complete a short quiz to establish reliable mastery."
            priority = 0.68
        elif level == "developing":
            activity = "take_quiz"
            title = f"Advance {cname} to mastery"
            reason = f"Mastery is currently {round(mastery * 100)}% (developing). One strong medium/hard quiz can lock in mastery."
            priority = 0.60
        else:
            activity = "attempt_harder"
            title = f"Challenge yourself on {cname}"
            reason = f"You have mastered {cname} ({round(mastery * 100)}%). Try a hard assessment to keep skills sharp."
            priority = 0.40

        seen_concepts.add(cid)
        candidates.append(
            {
                "subject_id": sid,
                "subject_name": sname,
                "concept_id": cid,
                "concept_name": cname,
                "activity_type": activity,
                "title": title,
                "reason": reason,
                "priority_score": round(priority, 2),
            }
        )

    candidates.sort(key=lambda r: -r["priority_score"])
    selected = candidates[:limit]

    _emit(
        lifecycle="processing",
        percent=72.0,
        stage="prioritizing",
        stage_label="Prioritizing study path",
        description=f"Selected {len(selected)} highest-impact next steps.",
    )

    if persist:
        _emit(
            lifecycle="finalizing",
            percent=88.0,
            stage="saving",
            stage_label="Saving adaptive recommendations",
            description="Persisting updated learning path...",
        )
        if subject_id:
            await db_execute(
                "DELETE FROM learning_recommendations WHERE user_id = ? AND subject_id = ? AND status = 'pending'",
                (uid, subject_id),
            )
        else:
            await db_execute(
                "DELETE FROM learning_recommendations WHERE user_id = ? AND status = 'pending'",
                (uid,),
            )

        now_str = now_iso()
        rows_to_insert = []
        for rec in selected:
            rec_id = new_id("rec")
            rec["id"] = rec_id
            rec["status"] = "pending"
            rec["created_at"] = now_str
            rows_to_insert.append(
                (
                    rec_id,
                    uid,
                    rec["subject_id"],
                    rec["concept_id"],
                    rec["activity_type"],
                    rec["title"],
                    rec["reason"],
                    rec["priority_score"],
                    "pending",
                    None,
                    now_str,
                )
            )
        if rows_to_insert:
            await db_executemany(
                """
                INSERT INTO learning_recommendations (
                    id, user_id, subject_id, concept_id, activity_type,
                    title, reason, priority_score, status, completed_at, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                rows_to_insert,
            )

    _emit(
        lifecycle="completed",
        percent=100.0,
        stage="completed",
        stage_label="Learning path updated",
        description=f"Ready with {len(selected)} personalized recommendation(s).",
    )

    return selected

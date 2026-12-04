"""Deterministic, evidence-based student mastery calculation."""

from datetime import datetime, timezone
from typing import Optional

from nova_study.database.connection import (
    db_execute,
    db_fetch_one,
    get_active_user_id,
    new_id,
    now_iso,
)

DIFFICULTY_WEIGHTS = {
    "easy": 0.85,
    "medium": 1.0,
    "hard": 1.2,
}


def calculate_mastery_metrics(
    *,
    attempts_count: int,
    correct_count: int,
    repeated_mistakes_count: int = 0,
    difficulty: str = "medium",
    last_studied_at: Optional[str] = None,
) -> tuple[float, float, str, str]:
    """Compute transparent deterministic mastery metrics.

    Returns:
        (accuracy, mastery_score, mastery_level, recommended_difficulty)
    """
    if attempts_count <= 0:
        return 0.0, 0.0, "not_started", "easy"

    raw_accuracy = max(0.0, min(1.0, correct_count / attempts_count))

    # Evidence ramp prevents jumping to 'mastered' from 1-2 lucky guesses:
    # 1 attempt -> max ~0.33, 2 -> ~0.50, 3 -> ~0.67, 4 -> ~0.83, 5+ -> 1.0
    evidence_factor = min(1.0, (attempts_count + 1) / 6.0)

    diff_bonus = 0.0
    if difficulty == "hard" and raw_accuracy >= 0.7:
        diff_bonus = 0.05
    elif difficulty == "easy" and attempts_count >= 3:
        diff_bonus = -0.05

    mistake_penalty = min(0.25, max(0, repeated_mistakes_count) * 0.06)

    decay = 0.0
    if last_studied_at:
        try:
            dt = datetime.fromisoformat(last_studied_at.replace("Z", "+00:00"))
            days = max(0.0, (datetime.now(timezone.utc) - dt).total_seconds() / 86400.0)
            if days > 7.0:
                decay = min(0.15, (days - 7.0) * 0.01)
        except Exception:
            pass

    mastery_score = max(
        0.0,
        min(1.0, (raw_accuracy * evidence_factor) + diff_bonus - mistake_penalty - decay),
    )
    mastery_score = round(mastery_score, 3)
    accuracy = round(raw_accuracy, 3)

    if mastery_score >= 0.75 and attempts_count >= 4:
        level = "mastered"
        next_diff = "hard"
    elif mastery_score >= 0.45:
        level = "developing"
        next_diff = "medium"
    else:
        level = "weak"
        next_diff = "easy"

    return accuracy, mastery_score, level, next_diff


async def record_concept_attempt(
    *,
    concept_id: str,
    subject_id: str,
    is_correct: bool,
    difficulty: str = "medium",
    user_id: Optional[str] = None,
) -> dict:
    """Update persistent student_mastery record after an assessment or practice item."""
    user_id = user_id or get_active_user_id()
    existing = await db_fetch_one(
        "SELECT * FROM student_mastery WHERE user_id = ? AND concept_id = ?",
        (user_id, concept_id),
    )
    now = now_iso()

    if existing:
        attempts = int(existing["attempts_count"]) + 1
        correct = int(existing["correct_count"]) + (1 if is_correct else 0)
        incorrect = int(existing["incorrect_count"]) + (0 if is_correct else 1)
        repeated = int(existing["repeated_mistakes_count"]) + (0 if is_correct else 1)
        if is_correct and repeated > 0:
            # Gradually decay repeated mistake count on consecutive success
            repeated = max(0, repeated - 1)
    else:
        attempts = 1
        correct = 1 if is_correct else 0
        incorrect = 0 if is_correct else 1
        repeated = 0 if is_correct else 1

    accuracy, score, level, next_diff = calculate_mastery_metrics(
        attempts_count=attempts,
        correct_count=correct,
        repeated_mistakes_count=repeated,
        difficulty=difficulty,
        last_studied_at=now,
    )

    if existing:
        await db_execute(
            """
            UPDATE student_mastery
            SET attempts_count = ?, correct_count = ?, incorrect_count = ?,
                accuracy = ?, mastery_score = ?, mastery_level = ?,
                current_difficulty = ?, repeated_mistakes_count = ?,
                last_studied_at = ?, updated_at = ?
            WHERE id = ?
            """,
            (
                attempts,
                correct,
                incorrect,
                accuracy,
                score,
                level,
                next_diff,
                repeated,
                now,
                now,
                existing["id"],
            ),
        )
        mastery_id = existing["id"]
    else:
        mastery_id = new_id("mst")
        await db_execute(
            """
            INSERT INTO student_mastery (
                id, user_id, concept_id, subject_id, attempts_count, correct_count,
                incorrect_count, accuracy, mastery_score, mastery_level,
                current_difficulty, repeated_mistakes_count, last_studied_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                mastery_id,
                user_id,
                concept_id,
                subject_id,
                attempts,
                correct,
                incorrect,
                accuracy,
                score,
                level,
                next_diff,
                repeated,
                now,
                now,
            ),
        )

    return {
        "id": mastery_id,
        "concept_id": concept_id,
        "subject_id": subject_id,
        "attempts_count": attempts,
        "correct_count": correct,
        "incorrect_count": incorrect,
        "accuracy": accuracy,
        "mastery_score": score,
        "mastery_level": level,
        "current_difficulty": next_diff,
        "repeated_mistakes_count": repeated,
        "last_studied_at": now,
    }

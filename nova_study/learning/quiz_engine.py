"""Adaptive assessment quiz generation, deterministic objective scoring, and evaluation."""

import hashlib
import json
from typing import Any, Optional

from loguru import logger

from nova_study.ai.base import AIRequest, ComplexityTier, TaskType
from nova_study.ai.model_router import model_router
from nova_study.ai.prompt_registry import (
    EVAL_SYSTEM_PROMPT,
    QUIZ_SYSTEM_PROMPT,
    build_quiz_generation_prompt,
    build_short_answer_eval_prompt,
)
from nova_study.ai.response_validator import validate_quiz_payload, validate_short_answer_eval
from nova_study.ai.security import redact_secrets
from nova_study.ai.task_classifier import classify_short_answer_complexity
from nova_study.ai.tutor_context import fetch_recent_tutor_context
from nova_study.database.connection import (
    db_execute,
    db_executemany,
    db_fetch_all,
    db_fetch_one,
    get_active_user_id,
    new_id,
    now_iso,
)
from nova_study.exceptions import InvalidInputError, NotFoundError
from nova_study.ingestion.retriever import retrieve_relevant_chunks
from nova_study.learning.mastery import record_concept_attempt
from nova_study.learning.recommender import generate_learning_recommendations
from services.progress import progress_broker


def _question_hash(prompt: str) -> str:
    normalized = " ".join(prompt.lower().strip().split())
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()[:24]


async def _ensure_concept(subject_id: str, name: str, material_id: Optional[str] = None) -> str:
    clean = name.strip()[:120] or "General Concept"
    existing = await db_fetch_one(
        "SELECT id FROM concepts WHERE subject_id = ? AND LOWER(name) = LOWER(?)",
        (subject_id, clean),
    )
    if existing:
        return existing["id"]
    cid = new_id("cnc")
    await db_execute(
        """
        INSERT INTO concepts (id, subject_id, name, description, difficulty, source_material_id, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (cid, subject_id, clean, f"Key topic from study material: {clean}", "medium", material_id, now_iso()),
    )
    return cid


async def generate_adaptive_quiz(
    *,
    subject_id: str,
    material_id: Optional[str] = None,
    concept_id: Optional[str] = None,
    topic: Optional[str] = None,
    difficulty: str = "medium",
    num_questions: int = 5,
    question_types: Optional[list[str]] = None,
    user_id: Optional[str] = None,
    operation_id: Optional[str] = None,
) -> dict[str, Any]:
    """Generate a batched quiz grounded in uploaded study materials."""
    uid = user_id or get_active_user_id()

    def _emit_quiz(
        *,
        lifecycle: str,
        mode: str,
        percent: float,
        stage: str,
        stage_label: str,
        description: Optional[str] = None,
        stage_min: Optional[float] = None,
        stage_max: Optional[float] = None,
        error: Optional[str] = None,
        result_id: Optional[str] = None,
    ) -> None:
        progress_broker.emit(
            operation_id,
            user_id=uid,
            operation_type="quiz_generation",
            lifecycle=lifecycle,  # type: ignore[arg-type]
            mode=mode,  # type: ignore[arg-type]
            percent=percent,
            stage=stage,
            stage_label=stage_label,
            description=description,
            stage_min=stage_min,
            stage_max=stage_max,
            error=error,
            result_id=result_id,
        )

    _emit_quiz(
        lifecycle="preparing",
        mode="determinate",
        percent=12.0,
        stage="analyzing",
        stage_label="Analyzing study materials",
        description="Retrieving relevant source sections and past question history...",
    )

    subject = await db_fetch_one("SELECT * FROM subjects WHERE id = ?", (subject_id,))
    if not subject:
        _emit_quiz(
            lifecycle="failed",
            mode="determinate",
            percent=12.0,
            stage="failed",
            stage_label="Quiz generation failed",
            error=f"Subject '{subject_id}' not found",
        )
        raise NotFoundError(f"Subject '{subject_id}' not found")

    if difficulty not in ("easy", "medium", "hard"):
        raise InvalidInputError("Difficulty must be 'easy', 'medium', or 'hard'")

    num_questions = max(1, min(10, int(num_questions)))
    allowed_types = {"mcq", "true_false", "short_answer"}
    qtypes = [qt for qt in (question_types or ["mcq", "true_false"]) if qt in allowed_types]
    if not qtypes:
        qtypes = ["mcq", "true_false"]

    concept_name: Optional[str] = None
    if concept_id:
        c_row = await db_fetch_one("SELECT name FROM concepts WHERE id = ?", (concept_id,))
        if c_row:
            concept_name = c_row["name"]

    search_query = topic or concept_name or subject["name"]
    chunks = await retrieve_relevant_chunks(
        search_query,
        subject_id=subject_id,
        material_id=material_id,
        limit=5,
    )
    if not chunks:
        msg = "No indexed study material chunks found for this subject/material. Upload and process a study document first."
        _emit_quiz(
            lifecycle="failed",
            mode="determinate",
            percent=22.0,
            stage="failed",
            stage_label="No study material indexed",
            error=msg,
        )
        raise InvalidInputError(msg)

    _emit_quiz(
        lifecycle="processing",
        mode="determinate",
        percent=28.0,
        stage="selecting_concepts",
        stage_label="Selecting concepts & avoiding duplicates",
        description=f"Grounded in {len(chunks)} retrieved passage(s).",
    )

    existing_qs = await db_fetch_all(
        """
        SELECT q.prompt, q.question_hash
        FROM questions q
        JOIN quizzes z ON z.id = q.quiz_id
        WHERE z.subject_id = ?
        ORDER BY q.created_at DESC
        LIMIT 30
        """,
        (subject_id,),
    )
    seen_hashes = {r["question_hash"] for r in existing_qs}
    avoid_prompts = [r["prompt"] for r in existing_qs[:10]]

    context_block = "\n\n".join(
        f"[{c.citation_label}]\n{c.content[:1200]}" for c in chunks
    )
    tutor_ctx = await fetch_recent_tutor_context(
        user_id=uid,
        subject_id=subject_id,
        material_id=material_id,
        session_limit=4,
        turn_limit=6,
    )

    prompt = build_quiz_generation_prompt(
        subject_name=subject["name"],
        difficulty=difficulty,
        num_questions=num_questions,
        question_types=qtypes,
        focus_label=concept_name or topic,
        avoid_prompts=avoid_prompts,
        context_block=context_block,
        tutor_context=tutor_ctx["formatted_context"],
    )

    _emit_quiz(
        lifecycle="processing",
        mode="stage_estimated",
        percent=35.0,
        stage="generating_questions",
        stage_label=f"Generating {num_questions} {difficulty} questions",
        description="Drafting grounded questions and answer explanations...",
        stage_min=35.0,
        stage_max=82.0,
    )

    try:
        ai_resp = await model_router.route_request(
            AIRequest(
                task=TaskType.QUIZ_GENERATION,
                prompt=prompt,
                system_instruction=QUIZ_SYSTEM_PROMPT,
                temperature=0.25,
                max_output_tokens=2600,
                expect_json=True,
                complexity=ComplexityTier.STANDARD,
            )
        )
        _emit_quiz(
            lifecycle="processing",
            mode="determinate",
            percent=86.0,
            stage="validating",
            stage_label="Validating question format & uniqueness",
            description="Checking schema, citations, and duplicate questions...",
        )
        validated_quiz = validate_quiz_payload(ai_resp.parsed_json)
    except Exception as exc:
        _emit_quiz(
            lifecycle="failed",
            mode="stage_estimated",
            percent=82.0,
            stage="failed",
            stage_label="Quiz generation failed",
            error=redact_secrets(exc),
        )
        raise

    raw_questions = [q.model_dump() for q in validated_quiz.questions]

    quiz_id = new_id("quiz")
    quiz_title = str(validated_quiz.title or f"{subject['name']} ({difficulty.title()}) Quiz").strip()[:140]
    now = now_iso()

    deduped_rows: list[tuple[Any, ...]] = []
    response_questions: list[dict[str, Any]] = []

    for item in raw_questions[:num_questions]:
        if not isinstance(item, dict):
            continue
        q_prompt = str(item.get("prompt") or "").strip()
        if not q_prompt:
            continue
        q_hash = _question_hash(q_prompt)
        if q_hash in seen_hashes:
            continue
        seen_hashes.add(q_hash)

        q_type = str(item.get("question_type") or "mcq").strip().lower()
        if q_type not in allowed_types:
            q_type = qtypes[0]

        raw_opts = item.get("options")
        opts_list = raw_opts if isinstance(raw_opts, list) else []
        options = [str(o).strip() for o in opts_list if str(o).strip()]
        if q_type == "true_false":
            options = ["True", "False"]
        elif q_type == "short_answer":
            options = []

        correct_ans = str(item.get("correct_answer") or "").strip()
        if q_type == "mcq" and options and correct_ans not in options:
            correct_ans = options[0]
        if q_type == "true_false" and correct_ans.lower() not in ("true", "false"):
            correct_ans = "True"

        c_id = concept_id or await _ensure_concept(
            subject_id,
            str(item.get("concept_name") or topic or subject["name"]),
            material_id=material_id or chunks[0].material_id,
        )
        q_id = new_id("qst")
        explanation = str(item.get("explanation") or "Review the cited study material section.").strip()
        source_ref = str(item.get("source_reference") or chunks[0].citation_label).strip()
        q_diff = str(item.get("difficulty") or difficulty)

        deduped_rows.append(
            (
                q_id,
                quiz_id,
                c_id,
                material_id or chunks[0].material_id,
                q_type,
                q_diff,
                q_prompt,
                json.dumps(options),
                correct_ans,
                explanation,
                source_ref,
                q_hash,
                now,
            )
        )
        response_questions.append(
            {
                "id": q_id,
                "quiz_id": quiz_id,
                "concept_id": c_id,
                "question_type": q_type,
                "difficulty": q_diff,
                "prompt": q_prompt,
                "options": options,
                "source_reference": source_ref,
            }
        )

    if not deduped_rows:
        msg = "All generated questions were duplicates of existing questions. Try another topic or material."
        _emit_quiz(
            lifecycle="failed",
            mode="determinate",
            percent=88.0,
            stage="failed",
            stage_label="Duplicate questions filtered",
            error=msg,
        )
        raise InvalidInputError(msg)

    _emit_quiz(
        lifecycle="finalizing",
        mode="determinate",
        percent=94.0,
        stage="saving",
        stage_label="Saving quiz to database",
        description=f"Storing {len(deduped_rows)} validated question(s)...",
    )

    await db_execute(
        """
        INSERT INTO quizzes (
            id, subject_id, material_id, concept_id, title, difficulty,
            question_count, question_types_json, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            quiz_id,
            subject_id,
            material_id,
            concept_id,
            quiz_title,
            difficulty,
            len(deduped_rows),
            json.dumps(qtypes),
            now,
        ),
    )
    await db_executemany(
        """
        INSERT INTO questions (
            id, quiz_id, concept_id, material_id, question_type, difficulty,
            prompt, options_json, correct_answer, explanation,
            source_reference, question_hash, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        deduped_rows,
    )

    _emit_quiz(
        lifecycle="completed",
        mode="determinate",
        percent=100.0,
        stage="completed",
        stage_label="Quiz ready",
        description=f"Generated {len(deduped_rows)} questions.",
        result_id=quiz_id,
    )

    return {
        "id": quiz_id,
        "subject_id": subject_id,
        "material_id": material_id,
        "concept_id": concept_id,
        "title": quiz_title,
        "difficulty": difficulty,
        "question_count": len(response_questions),
        "questions": response_questions,
        "created_at": now,
    }


def _score_objective_answer(question_type: str, student_answer: str, correct_answer: str) -> tuple[bool, float]:
    s_norm = " ".join(student_answer.strip().lower().split())
    c_norm = " ".join(correct_answer.strip().lower().split())
    if question_type == "true_false":
        is_ok = s_norm in ("true", "t", "yes") and c_norm == "true" or s_norm in ("false", "f", "no") and c_norm == "false"
        return is_ok, (1.0 if is_ok else 0.0)
    is_ok = bool(s_norm) and s_norm == c_norm
    return is_ok, (1.0 if is_ok else 0.0)


async def _evaluate_short_answer(
    prompt: str, expected: str, student_answer: str
) -> tuple[bool, float, str, str]:
    """Route descriptive short-answer evaluation to the fastest capable model, escalating ambiguous answers."""
    if not student_answer.strip():
        return False, 0.0, "No answer was submitted.", "unanswered"

    if model_router.is_any_provider_configured():
        try:
            complexity, esc_reason = classify_short_answer_complexity(prompt, expected, student_answer)
            eval_prompt = build_short_answer_eval_prompt(
                prompt=prompt,
                expected=expected,
                student_answer=student_answer,
            )
            ai_resp = await model_router.route_request(
                AIRequest(
                    task=TaskType.SHORT_ANSWER_EVAL,
                    prompt=eval_prompt,
                    system_instruction=EVAL_SYSTEM_PROMPT,
                    temperature=0.1,
                    max_output_tokens=300,
                    expect_json=True,
                    complexity=complexity,
                    cache_kind="short_eval",
                    cache_ttl_hours=24,
                    escalation_reason=esc_reason,
                )
            )
            validated = validate_short_answer_eval(ai_resp.parsed_json)
            score = max(0.0, min(1.0, float(validated.score)))
            is_correct = bool(validated.is_correct)
            feedback = str(validated.feedback or "Evaluated against reference answer.").strip()
            cat = str(validated.mistake_category or ("none" if is_correct else "conceptual_misunderstanding"))
            return is_correct, round(score, 2), feedback, cat
        except Exception as exc:
            logger.warning(f"AI short-answer grading fell back to keyword overlap: {redact_secrets(exc)}")

    # Deterministic token overlap fallback when Gemini is unavailable
    exp_words = {w for w in expected.lower().split() if len(w) > 3}
    stu_words = {w for w in student_answer.lower().split() if len(w) > 3}
    if not exp_words:
        matched = expected.lower().strip() in student_answer.lower()
        return matched, (1.0 if matched else 0.0), "Evaluated via text match.", ("none" if matched else "conceptual_gap")
    overlap = len(exp_words & stu_words) / len(exp_words)
    is_ok = overlap >= 0.5
    return (
        is_ok,
        round(min(1.0, overlap), 2),
        f"Matched {round(overlap * 100)}% of key concepts from the reference answer.",
        "none" if is_ok else "incomplete_explanation",
    )


async def submit_quiz_attempt(
    *,
    quiz_id: str,
    answers: list[dict[str, str]],
    time_taken_seconds: int = 0,
    user_id: Optional[str] = None,
    operation_id: Optional[str] = None,
) -> dict[str, Any]:
    """Score submitted answers, save attempt, update mastery & mistakes, and refresh recommendations."""
    user_id = user_id or get_active_user_id()

    def _emit_eval(
        *,
        lifecycle: str,
        mode: str,
        percent: float,
        stage: str,
        stage_label: str,
        description: Optional[str] = None,
        stage_min: Optional[float] = None,
        stage_max: Optional[float] = None,
        error: Optional[str] = None,
        result_id: Optional[str] = None,
    ) -> None:
        progress_broker.emit(
            operation_id,
            user_id=user_id,
            operation_type="answer_evaluation",
            lifecycle=lifecycle,  # type: ignore[arg-type]
            mode=mode,  # type: ignore[arg-type]
            percent=percent,
            stage=stage,
            stage_label=stage_label,
            description=description,
            stage_min=stage_min,
            stage_max=stage_max,
            error=error,
            result_id=result_id,
        )

    _emit_eval(
        lifecycle="preparing",
        mode="determinate",
        percent=8.0,
        stage="submitting",
        stage_label="Submitting answers",
        description="Loading quiz questions and answer rubric...",
    )

    quiz = await db_fetch_one(
        "SELECT q.* FROM quizzes q JOIN subjects s ON s.id = q.subject_id WHERE q.id = ? AND s.user_id = ?",
        (quiz_id, user_id),
    )
    if not quiz:
        _emit_eval(
            lifecycle="failed",
            mode="determinate",
            percent=8.0,
            stage="failed",
            stage_label="Quiz not found",
            error=f"Quiz '{quiz_id}' not found",
        )
        raise NotFoundError(f"Quiz '{quiz_id}' not found")

    questions = await db_fetch_all(
        "SELECT * FROM questions WHERE quiz_id = ? ORDER BY created_at ASC",
        (quiz_id,),
    )
    if not questions:
        raise NotFoundError(f"No questions found for quiz '{quiz_id}'")

    answer_map = {a["question_id"]: a.get("student_answer", "") for a in answers}
    attempt_id = new_id("att")
    now = now_iso()

    total_q = len(questions)
    correct_count = 0
    total_points = 0.0
    answer_rows: list[tuple[Any, ...]] = []
    detailed_results: list[dict[str, Any]] = []

    for idx, q in enumerate(questions, start=1):
        qid = q["id"]
        qtype = q["question_type"]
        stu_ans = str(answer_map.get(qid, "") or "")

        eval_pct = 15.0 + ((idx - 1) / max(1, total_q)) * 60.0
        _emit_eval(
            lifecycle="processing",
            mode="stage_estimated" if qtype == "short_answer" else "determinate",
            percent=round(eval_pct, 1),
            stage="evaluating_answers",
            stage_label=f"Evaluating question {idx} of {total_q}",
            description=(
                "Grading short-answer response with AI rubric..."
                if qtype == "short_answer"
                else "Checking objective answer..."
            ),
            stage_min=round(eval_pct, 1) if qtype == "short_answer" else None,
            stage_max=round(15.0 + (idx / max(1, total_q)) * 60.0, 1) if qtype == "short_answer" else None,
        )

        if qtype in ("mcq", "true_false"):
            is_correct, score = _score_objective_answer(qtype, stu_ans, q["correct_answer"])
            feedback = q["explanation"]
            mistake_cat = "none" if is_correct else "factual_or_conceptual_error"
        else:
            is_correct, score, feedback, mistake_cat = await _evaluate_short_answer(
                q["prompt"], q["correct_answer"], stu_ans
            )

        if is_correct:
            correct_count += 1
        total_points += score

        ans_id = new_id("ans")
        answer_rows.append(
            (
                ans_id,
                attempt_id,
                qid,
                q["concept_id"],
                stu_ans,
                1 if is_correct else 0,
                score,
                feedback,
                mistake_cat,
                now,
            )
        )

        # Update persistent mastery for the associated concept
        if q["concept_id"]:
            await record_concept_attempt(
                concept_id=q["concept_id"],
                subject_id=quiz["subject_id"],
                is_correct=is_correct,
                difficulty=q["difficulty"],
                user_id=user_id,
            )
            if not is_correct:
                existing_m = await db_fetch_one(
                    """
                    SELECT id, occurrence_count FROM mistake_records
                    WHERE user_id = ? AND concept_id = ? AND resolved = 0
                    ORDER BY last_seen_at DESC LIMIT 1
                    """,
                    (user_id, q["concept_id"]),
                )
                summary = f"Missed question: '{q['prompt'][:90]}' (answered '{stu_ans[:50] or 'blank'}')"
                if existing_m:
                    await db_execute(
                        """
                        UPDATE mistake_records
                        SET occurrence_count = ?, misconception_summary = ?,
                            mistake_category = ?, question_id = ?, attempt_id = ?, last_seen_at = ?
                        WHERE id = ?
                        """,
                        (
                            int(existing_m["occurrence_count"]) + 1,
                            summary,
                            mistake_cat,
                            qid,
                            attempt_id,
                            now,
                            existing_m["id"],
                        ),
                    )
                else:
                    await db_execute(
                        """
                        INSERT INTO mistake_records (
                            id, user_id, concept_id, subject_id, question_id, attempt_id,
                            mistake_category, misconception_summary, occurrence_count,
                            resolved, last_seen_at, created_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1, 0, ?, ?)
                        """,
                        (
                            new_id("err"),
                            user_id,
                            q["concept_id"],
                            quiz["subject_id"],
                            qid,
                            attempt_id,
                            mistake_cat,
                            summary,
                            now,
                            now,
                        ),
                    )

        detailed_results.append(
            {
                "question_id": qid,
                "prompt": q["prompt"],
                "question_type": qtype,
                "concept_id": q["concept_id"],
                "student_answer": stu_ans,
                "correct_answer": q["correct_answer"],
                "is_correct": is_correct,
                "score": score,
                "explanation": q["explanation"],
                "feedback": feedback,
                "source_reference": q["source_reference"],
            }
        )

    score_percent = round((total_points / max(1, total_q)) * 100.0, 1)

    _emit_eval(
        lifecycle="processing",
        mode="determinate",
        percent=82.0,
        stage="updating_mastery",
        stage_label="Recording score & updating mastery profile",
        description=f"Scored {correct_count}/{total_q} ({score_percent}%).",
    )

    await db_execute(
        """
        INSERT INTO assessment_attempts (
            id, quiz_id, user_id, subject_id, total_questions, correct_count,
            score_percent, difficulty, time_taken_seconds, status, started_at, completed_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'completed', ?, ?)
        """,
        (
            attempt_id,
            quiz_id,
            user_id,
            quiz["subject_id"],
            total_q,
            correct_count,
            score_percent,
            quiz["difficulty"],
            max(0, int(time_taken_seconds)),
            now,
            now,
        ),
    )
    await db_executemany(
        """
        INSERT INTO student_answers (
            id, attempt_id, question_id, concept_id, student_answer,
            is_correct, score, ai_feedback, mistake_type, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        answer_rows,
    )

    _emit_eval(
        lifecycle="finalizing",
        mode="determinate",
        percent=92.0,
        stage="refreshing_recommendations",
        stage_label="Updating learning recommendations",
        description="Refreshing your adaptive study path based on attempt results...",
    )

    # Refresh adaptive recommendations for this subject after the new evidence
    await generate_learning_recommendations(
        subject_id=quiz["subject_id"], user_id=user_id, persist=True
    )

    _emit_eval(
        lifecycle="completed",
        mode="determinate",
        percent=100.0,
        stage="completed",
        stage_label="Evaluation complete",
        description=f"Final score: {score_percent}%",
        result_id=attempt_id,
    )

    return {
        "attempt_id": attempt_id,
        "quiz_id": quiz_id,
        "subject_id": quiz["subject_id"],
        "total_questions": total_q,
        "correct_count": correct_count,
        "score_percent": score_percent,
        "difficulty": quiz["difficulty"],
        "completed_at": now,
        "results": detailed_results,
    }

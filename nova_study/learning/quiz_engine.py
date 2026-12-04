"""Adaptive assessment quiz generation, deterministic objective scoring, and evaluation."""

import hashlib
import json
from typing import Any, Optional

from loguru import logger

from nova_study.ai.gemini_client import gemini_client, is_gemini_configured
from nova_study.config import DEFAULT_USER_ID
from nova_study.database.connection import (
    db_execute,
    db_executemany,
    db_fetch_all,
    db_fetch_one,
    new_id,
    now_iso,
)
from nova_study.exceptions import InvalidInputError, NotFoundError
from nova_study.ingestion.retriever import retrieve_relevant_chunks
from nova_study.learning.mastery import record_concept_attempt
from nova_study.learning.recommender import generate_learning_recommendations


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
) -> dict[str, Any]:
    """Generate a batched quiz grounded in uploaded study materials."""
    subject = await db_fetch_one("SELECT * FROM subjects WHERE id = ?", (subject_id,))
    if not subject:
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
        raise InvalidInputError(
            "No indexed study material chunks found for this subject/material. Upload and process a study document first."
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

    avoid_section = (
        "\nAvoid repeating or rephrasing these recent questions:\n- "
        + "\n- ".join(avoid_prompts)
        if avoid_prompts
        else ""
    )

    prompt = f"""Generate exactly {num_questions} educational assessment questions for a student studying '{subject['name']}'.
Difficulty: {difficulty}.
Allowed question types: {', '.join(qtypes)}.
{f"Focus topic/concept: {concept_name or topic}." if (concept_name or topic) else ""}
{avoid_section}

Study Material Context:
{context_block}

Return a JSON object with this exact schema:
{{
  "title": "Short quiz title",
  "questions": [
    {{
      "question_type": "mcq" | "true_false" | "short_answer",
      "concept_name": "Short concept name tested by this question",
      "difficulty": "{difficulty}",
      "prompt": "Clear question text",
      "options": ["Option A", "Option B", "Option C", "Option D"],
      "correct_answer": "Exact text of the correct option (or 'True'/'False' for true_false, or ideal concise answer for short_answer)",
      "explanation": "Concise educational explanation grounded in the material",
      "source_reference": "Citation label from context, e.g. Lecture1.pdf (p. 2)"
    }}
  ]
}}

Rules:
- Base EVERY question strictly on the Study Material Context provided above.
- For true_false, options MUST be ["True", "False"].
- For short_answer, options MUST be [].
- For mcq, provide 4 distinct plausible options and correct_answer MUST match one option verbatim.
"""

    generated = await gemini_client.generate_json(
        prompt,
        system_instruction="You are an expert educational assessment designer. Output valid JSON only.",
        temperature=0.25,
        max_output_tokens=2600,
    )

    raw_questions = generated.get("questions") if isinstance(generated, dict) else None
    if not isinstance(raw_questions, list) or not raw_questions:
        raise InvalidInputError("Quiz generation produced no valid questions. Please try again.")

    quiz_id = new_id("quiz")
    quiz_title = str(generated.get("title") or f"{subject['name']} ({difficulty.title()}) Quiz").strip()[:140]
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
        raise InvalidInputError(
            "All generated questions were duplicates of existing questions. Try another topic or material."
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
    """Use Gemini selectively for descriptive answers, with deterministic overlap fallback if needed."""
    if not student_answer.strip():
        return False, 0.0, "No answer was submitted.", "unanswered"

    if is_gemini_configured():
        try:
            eval_prompt = f"""Evaluate this student's short-answer response fairly.
Question: {prompt}
Reference Answer: {expected}
Student Answer: {student_answer}

Return JSON only:
{{
  "score": 0.0 to 1.0,
  "is_correct": true or false (true if score >= 0.65),
  "feedback": "1-2 concise sentences of constructive feedback",
  "mistake_category": "none" | "incomplete_explanation" | "conceptual_misunderstanding" | "terminology_error"
}}"""
            res = await gemini_client.generate_json(
                eval_prompt,
                system_instruction="You are a fair educational grader. Return valid JSON only.",
                temperature=0.1,
                max_output_tokens=250,
            )
            score = max(0.0, min(1.0, float(res.get("score", 0.0))))
            is_correct = bool(res.get("is_correct", score >= 0.65))
            feedback = str(res.get("feedback") or "Evaluated against reference answer.").strip()
            cat = str(res.get("mistake_category") or ("none" if is_correct else "conceptual_misunderstanding"))
            return is_correct, round(score, 2), feedback, cat
        except Exception as exc:
            logger.warning(f"Gemini short-answer grading fell back to keyword overlap: {exc}")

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
    user_id: str = DEFAULT_USER_ID,
) -> dict[str, Any]:
    """Score submitted answers, save attempt, update mastery & mistakes, and refresh recommendations."""
    quiz = await db_fetch_one("SELECT * FROM quizzes WHERE id = ?", (quiz_id,))
    if not quiz:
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

    for q in questions:
        qid = q["id"]
        qtype = q["question_type"]
        stu_ans = str(answer_map.get(qid, "") or "")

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

    # Refresh adaptive recommendations for this subject after the new evidence
    await generate_learning_recommendations(
        subject_id=quiz["subject_id"], user_id=user_id, persist=True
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

"""Subjects, concepts, and concept-prerequisite management router."""

import asyncio
from typing import Optional

from fastapi import APIRouter

from api.models import ConceptCreate, PrerequisiteCreate, SubjectCreate, SubjectUpdate
from nova_study.ai.gemini_client import gemini_client, is_gemini_configured
from nova_study.ai.security import redact_secrets
from nova_study.database.connection import (
    _use_postgres,
    db_execute,
    db_fetch_all,
    db_fetch_one,
    get_active_user_id,
    new_id,
    now_iso,
)
from nova_study.exceptions import ConflictError, InvalidInputError, NotFoundError
from services.progress import progress_broker

router = APIRouter(tags=["subjects"])


@router.get("/subjects")
async def list_subjects():
    """List all subjects with material count, concept count, and average mastery."""
    uid = get_active_user_id()
    rows = await db_fetch_all(
        """
        SELECT
            s.*,
            (SELECT COUNT(*) FROM study_materials m WHERE m.subject_id = s.id) AS material_count,
            (SELECT COUNT(*) FROM concepts c WHERE c.subject_id = s.id) AS concept_count,
            COALESCE(
                (SELECT ROUND(AVG(sm.mastery_score) * 100, 1)
                 FROM student_mastery sm
                 WHERE sm.subject_id = s.id AND sm.user_id = ?),
                0.0
            ) AS mastery_percent
        FROM subjects s
        WHERE s.user_id = ?
        ORDER BY s.updated_at DESC
        """,
        (uid, uid),
    )
    return rows


@router.post("/subjects")
async def create_subject(payload: SubjectCreate):
    """Create a new study subject."""
    uid = get_active_user_id()
    name = payload.name.strip()
    if not name:
        raise InvalidInputError("Subject name cannot be empty")
    now = now_iso()
    sid = new_id("sub")
    await db_execute(
        """
        INSERT INTO subjects (id, user_id, name, description, color_token, exam_date, created_at, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            sid,
            uid,
            name,
            payload.description.strip(),
            payload.color_token.strip() or "fern",
            payload.exam_date,
            now,
            now,
        ),
    )
    return {
        "id": sid,
        "user_id": uid,
        "name": name,
        "description": payload.description.strip(),
        "color_token": payload.color_token.strip() or "fern",
        "exam_date": payload.exam_date,
        "material_count": 0,
        "concept_count": 0,
        "mastery_percent": 0.0,
        "created_at": now,
        "updated_at": now,
    }


@router.get("/subjects/{subject_id}")
async def get_subject(subject_id: str):
    """Get full subject detail including concepts, prerequisites, and materials."""
    uid = get_active_user_id()
    subject_query = "SELECT * FROM subjects WHERE id = ? AND user_id = ?"
    material_query = """
        SELECT id, subject_id, title, file_name, file_type, file_size, page_count,
               processing_status, processing_error, created_at, updated_at
        FROM study_materials m
        WHERE m.subject_id = ?
          AND EXISTS (
              SELECT 1 FROM subjects s WHERE s.id = m.subject_id AND s.user_id = ?
          )
        ORDER BY created_at DESC
    """
    concept_query = """
        SELECT
            c.*,
            COALESCE(sm.attempts_count, 0) AS attempts_count,
            COALESCE(sm.correct_count, 0) AS correct_count,
            COALESCE(sm.accuracy, 0.0) AS accuracy,
            COALESCE(sm.mastery_score, 0.0) AS mastery_score,
            COALESCE(sm.mastery_level, 'not_started') AS mastery_level,
            sm.last_studied_at
        FROM concepts c
        JOIN subjects s ON s.id = c.subject_id
        LEFT JOIN student_mastery sm ON sm.concept_id = c.id AND sm.user_id = ?
        WHERE c.subject_id = ? AND s.user_id = ?
        ORDER BY c.created_at ASC
    """
    prerequisite_query = """
        SELECT cp.id, cp.concept_id, c.name AS concept_name,
               cp.prerequisite_concept_id, pc.name AS prerequisite_name, cp.strength
        FROM concept_prerequisites cp
        JOIN concepts c ON c.id = cp.concept_id
        JOIN concepts pc ON pc.id = cp.prerequisite_concept_id
        JOIN subjects s ON s.id = c.subject_id
        WHERE c.subject_id = ? AND s.user_id = ?
    """
    if _use_postgres():
        subject, materials, concepts, prerequisites = await asyncio.gather(
            db_fetch_one(subject_query, (subject_id, uid)),
            db_fetch_all(material_query, (subject_id, uid)),
            db_fetch_all(concept_query, (uid, subject_id, uid)),
            db_fetch_all(prerequisite_query, (subject_id, uid)),
        )
    else:
        subject = await db_fetch_one(subject_query, (subject_id, uid))
        if not subject:
            raise NotFoundError(f"Subject '{subject_id}' not found")
        materials = await db_fetch_all(
            material_query,
            (subject_id, uid),
        )
        concepts = await db_fetch_all(concept_query, (uid, subject_id, uid))
        prerequisites = await db_fetch_all(prerequisite_query, (subject_id, uid))

    if not subject:
        raise NotFoundError(f"Subject '{subject_id}' not found")

    avg_mastery = (
        round(sum(float(c["mastery_score"]) for c in concepts) / len(concepts) * 100, 1)
        if concepts
        else 0.0
    )

    return {
        **subject,
        "material_count": len(materials),
        "concept_count": len(concepts),
        "mastery_percent": avg_mastery,
        "materials": materials,
        "concepts": concepts,
        "prerequisites": prerequisites,
    }


@router.put("/subjects/{subject_id}")
async def update_subject(subject_id: str, payload: SubjectUpdate):
    uid = get_active_user_id()
    subject = await db_fetch_one("SELECT * FROM subjects WHERE id = ? AND user_id = ?", (subject_id, uid))
    if not subject:
        raise NotFoundError(f"Subject '{subject_id}' not found")

    name = payload.name.strip() if payload.name is not None else subject["name"]
    if not name:
        raise InvalidInputError("Subject name cannot be empty")
    desc = payload.description.strip() if payload.description is not None else subject["description"]
    color = payload.color_token.strip() if payload.color_token is not None else subject["color_token"]
    exam_date = payload.exam_date if payload.exam_date is not None else subject["exam_date"]

    await db_execute(
        "UPDATE subjects SET name = ?, description = ?, color_token = ?, exam_date = ?, updated_at = ? WHERE id = ? AND user_id = ?",
        (name, desc, color, exam_date, now_iso(), subject_id, uid),
    )
    return await get_subject(subject_id)


@router.delete("/subjects/{subject_id}")
async def delete_subject(subject_id: str):
    uid = get_active_user_id()
    subject = await db_fetch_one("SELECT id FROM subjects WHERE id = ? AND user_id = ?", (subject_id, uid))
    if not subject:
        raise NotFoundError(f"Subject '{subject_id}' not found")
    await db_execute("DELETE FROM chunks_fts WHERE subject_id = ?", (subject_id,))
    await db_execute("DELETE FROM subjects WHERE id = ? AND user_id = ?", (subject_id, uid))
    return {"deleted": True, "id": subject_id}


@router.post("/subjects/{subject_id}/concepts")
async def create_concept(subject_id: str, payload: ConceptCreate):
    uid = get_active_user_id()
    subject = await db_fetch_one("SELECT id FROM subjects WHERE id = ? AND user_id = ?", (subject_id, uid))
    if not subject:
        raise NotFoundError(f"Subject '{subject_id}' not found")
    name = payload.name.strip()
    if not name:
        raise InvalidInputError("Concept name cannot be empty")
    dup = await db_fetch_one(
        "SELECT id FROM concepts WHERE subject_id = ? AND LOWER(name) = LOWER(?)",
        (subject_id, name),
    )
    if dup:
        raise ConflictError(f"Concept '{name}' already exists in this subject")

    cid = new_id("cnc")
    now = now_iso()
    await db_execute(
        """
        INSERT INTO concepts (id, subject_id, name, description, difficulty, source_material_id, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (cid, subject_id, name, payload.description.strip(), payload.difficulty, payload.source_material_id, now),
    )
    return {
        "id": cid,
        "subject_id": subject_id,
        "name": name,
        "description": payload.description.strip(),
        "difficulty": payload.difficulty,
        "source_material_id": payload.source_material_id,
        "created_at": now,
    }


@router.delete("/concepts/{concept_id}")
async def delete_concept(concept_id: str):
    uid = get_active_user_id()
    existing = await db_fetch_one(
        """
        SELECT c.id FROM concepts c
        JOIN subjects s ON s.id = c.subject_id
        WHERE c.id = ? AND s.user_id = ?
        """,
        (concept_id, uid),
    )
    if not existing:
        raise NotFoundError(f"Concept '{concept_id}' not found")
    await db_execute("DELETE FROM concepts WHERE id = ?", (concept_id,))
    return {"deleted": True, "id": concept_id}


@router.post("/subjects/{subject_id}/concepts/extract")
async def extract_subject_concepts(
    subject_id: str,
    material_id: Optional[str] = None,
    operation_id: Optional[str] = None,
):
    """Extract ordered concepts & prerequisite links from uploaded materials using Gemini."""
    uid = get_active_user_id()

    def _emit(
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
    ) -> None:
        progress_broker.emit(
            operation_id,
            user_id=uid,
            operation_type="concept_extraction",
            lifecycle=lifecycle,  # type: ignore[arg-type]
            mode=mode,  # type: ignore[arg-type]
            percent=percent,
            stage=stage,
            stage_label=stage_label,
            description=description,
            stage_min=stage_min,
            stage_max=stage_max,
            error=error,
            result_id=subject_id,
        )

    _emit(
        lifecycle="preparing",
        mode="determinate",
        percent=12.0,
        stage="retrieving",
        stage_label="Loading indexed study passages",
        description="Gathering material chunks for concept analysis...",
    )

    subject = await db_fetch_one("SELECT * FROM subjects WHERE id = ? AND user_id = ?", (subject_id, uid))
    if not subject:
        _emit(
            lifecycle="failed",
            mode="determinate",
            percent=12.0,
            stage="failed",
            stage_label="Subject not found",
            error=f"Subject '{subject_id}' not found",
        )
        raise NotFoundError(f"Subject '{subject_id}' not found")

    if material_id:
        chunks = await db_fetch_all(
            "SELECT content FROM extracted_chunks WHERE subject_id = ? AND material_id = ? ORDER BY chunk_index ASC LIMIT 12",
            (subject_id, material_id),
        )
    else:
        chunks = await db_fetch_all(
            "SELECT content FROM extracted_chunks WHERE subject_id = ? ORDER BY chunk_index ASC LIMIT 12",
            (subject_id,),
        )
    if not chunks:
        msg = "No processed study material found to extract concepts from."
        _emit(
            lifecycle="failed",
            mode="determinate",
            percent=20.0,
            stage="failed",
            stage_label="No material found",
            error=msg,
        )
        raise InvalidInputError(msg)

    if not is_gemini_configured():
        msg = "Configure GEMINI_API_KEY to auto-extract concepts from study materials."
        _emit(
            lifecycle="failed",
            mode="determinate",
            percent=22.0,
            stage="failed",
            stage_label="AI key required",
            error=msg,
        )
        raise InvalidInputError(msg)

    _emit(
        lifecycle="processing",
        mode="stage_estimated",
        percent=35.0,
        stage="extracting_concepts",
        stage_label="Extracting core concepts & prerequisites",
        description=f"Analyzing {len(chunks)} passage(s) from {subject['name']}...",
        stage_min=35.0,
        stage_max=82.0,
    )

    sample_text = "\n\n".join(c["content"][:700] for c in chunks)[:7500]
    prompt = f"""Analyze this study material for subject '{subject['name']}' and identify 4 to 8 core concepts and their prerequisite ordering.
Return JSON only:
{{
  "concepts": [
    {{
      "name": "Short concept title",
      "description": "1 sentence summary",
      "difficulty": "easy" | "medium" | "hard",
      "prerequisites": ["Exact name of an earlier concept in this list, if required"]
    }}
  ]
}}

Material excerpt:
{sample_text}"""

    try:
        parsed = await gemini_client.generate_json(
            prompt,
            system_instruction="You are a curriculum designer. Return valid JSON only.",
            temperature=0.2,
            max_output_tokens=1200,
        )
    except Exception as exc:
        _emit(
            lifecycle="failed",
            mode="stage_estimated",
            percent=82.0,
            stage="failed",
            stage_label="Concept extraction failed",
            error=redact_secrets(exc),
        )
        raise

    _emit(
        lifecycle="finalizing",
        mode="determinate",
        percent=90.0,
        stage="saving",
        stage_label="Saving concepts & prerequisite links",
        description="Updating your curriculum graph...",
    )
    items = parsed.get("concepts") if isinstance(parsed, dict) else []
    if not isinstance(items, list):
        return {"created_concepts": [], "created_prerequisites": 0}

    name_to_id: dict[str, str] = {}
    existing_rows = await db_fetch_all("SELECT id, name FROM concepts WHERE subject_id = ?", (subject_id,))
    for r in existing_rows:
        name_to_id[r["name"].strip().lower()] = r["id"]

    created_concepts = []
    now = now_iso()
    for item in items[:10]:
        if not isinstance(item, dict):
            continue
        cname = str(item.get("name") or "").strip()[:120]
        if not cname:
            continue
        key = cname.lower()
        if key not in name_to_id:
            cid = new_id("cnc")
            diff = item.get("difficulty") if item.get("difficulty") in ("easy", "medium", "hard") else "medium"
            await db_execute(
                "INSERT INTO concepts (id, subject_id, name, description, difficulty, source_material_id, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (cid, subject_id, cname, str(item.get("description") or "").strip(), diff, material_id, now),
            )
            name_to_id[key] = cid
            created_concepts.append({"id": cid, "name": cname, "difficulty": diff})

    created_prereqs = 0
    for item in items[:10]:
        if not isinstance(item, dict):
            continue
        cname = str(item.get("name") or "").strip().lower()
        target_id = name_to_id.get(cname)
        if not target_id:
            continue
        for pre_name in item.get("prerequisites") or []:
            pre_id = name_to_id.get(str(pre_name).strip().lower())
            if pre_id and pre_id != target_id:
                try:
                    await db_execute(
                        "INSERT OR IGNORE INTO concept_prerequisites (id, concept_id, prerequisite_concept_id, strength, created_at) VALUES (?, ?, ?, 'required', ?)",
                        (new_id("pre"), target_id, pre_id, now),
                    )
                    created_prereqs += 1
                except Exception:
                    pass

    _emit(
        lifecycle="completed",
        mode="determinate",
        percent=100.0,
        stage="completed",
        stage_label="Concept extraction complete",
        description=f"Added {len(created_concepts)} concept(s) and {created_prereqs} prerequisite link(s).",
    )

    return {
        "created_concepts": created_concepts,
        "created_prerequisites": created_prereqs,
    }


@router.post("/prerequisites")
async def add_prerequisite(payload: PrerequisiteCreate):
    """Create a directed prerequisite relationship between two concepts."""
    uid = get_active_user_id()
    if payload.concept_id == payload.prerequisite_concept_id:
        raise InvalidInputError("A concept cannot be a prerequisite of itself")

    target = await db_fetch_one(
        "SELECT c.id FROM concepts c JOIN subjects s ON s.id = c.subject_id WHERE c.id = ? AND s.user_id = ?",
        (payload.concept_id, uid),
    )
    prereq = await db_fetch_one(
        "SELECT c.id FROM concepts c JOIN subjects s ON s.id = c.subject_id WHERE c.id = ? AND s.user_id = ?",
        (payload.prerequisite_concept_id, uid),
    )
    if not target or not prereq:
        raise NotFoundError("Both concept and prerequisite concept must exist")

    pid = new_id("pre")
    await db_execute(
        """
        INSERT OR IGNORE INTO concept_prerequisites (id, concept_id, prerequisite_concept_id, strength, created_at)
        VALUES (?, ?, ?, ?, ?)
        """,
        (pid, payload.concept_id, payload.prerequisite_concept_id, payload.strength, now_iso()),
    )
    return {
        "id": pid,
        "concept_id": payload.concept_id,
        "prerequisite_concept_id": payload.prerequisite_concept_id,
        "strength": payload.strength,
    }


@router.delete("/prerequisites/{prereq_id}")
async def remove_prerequisite(prereq_id: str):
    await db_execute("DELETE FROM concept_prerequisites WHERE id = ?", (prereq_id,))
    return {"deleted": True, "id": prereq_id}

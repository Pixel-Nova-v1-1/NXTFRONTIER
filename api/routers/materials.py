"""Study materials upload, extraction status, preview, and management router."""

import json
import os
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, BackgroundTasks, File, Form, Query, UploadFile
from loguru import logger

from nova_study.config import UPLOADS_FOLDER
from nova_study.database.connection import db_execute, db_fetch_all, db_fetch_one, new_id, now_iso
from nova_study.exceptions import InvalidInputError, NotFoundError, UnsupportedTypeException
from nova_study.ingestion.extractors import supported_extensions
from nova_study.ingestion.service import extract_and_index_material

router = APIRouter(tags=["materials"])


@router.get("/materials")
async def list_materials(subject_id: Optional[str] = Query(None)):
    """List study materials, optionally filtered by subject."""
    where = "WHERE m.subject_id = ?" if subject_id else ""
    params = (subject_id,) if subject_id else ()
    return await db_fetch_all(
        f"""
        SELECT
            m.id, m.subject_id, s.name AS subject_name, m.title, m.file_name,
            m.file_type, m.file_size, m.page_count, m.processing_status,
            m.processing_error, m.extraction_method, m.flagged_for_review,
            m.created_at, m.updated_at,
            (SELECT COUNT(*) FROM extracted_chunks c WHERE c.material_id = m.id) AS chunk_count
        FROM study_materials m
        JOIN subjects s ON s.id = m.subject_id
        {where}
        ORDER BY m.created_at DESC
        """,
        params,
    )


@router.post("/materials/upload")
async def upload_material(
    background_tasks: BackgroundTasks,
    subject_id: str = Form(...),
    title: Optional[str] = Form(None),
    process_async: bool = Form(True),
    extraction_mode: str = Form("auto"),
    file: UploadFile = File(...),
):
    """Upload a study file (PDF, PPTX, DOCX, TXT, MD, Image) and extract/index it."""
    subject = await db_fetch_one("SELECT id FROM subjects WHERE id = ?", (subject_id,))
    if not subject:
        raise NotFoundError(f"Subject '{subject_id}' not found")

    original_name = Path(file.filename or "study_material.txt").name
    ext = Path(original_name).suffix.lower()
    if ext not in supported_extensions():
        raise UnsupportedTypeException(
            f"Unsupported file format '{ext}'. Supported: PDF, PPTX, DOCX, TXT, MD, PNG, JPG, WEBP."
        )

    mat_id = new_id("mat")
    safe_filename = f"{mat_id}_{original_name}"
    dest_path = (Path(UPLOADS_FOLDER) / safe_filename).resolve()
    uploads_root = Path(UPLOADS_FOLDER).resolve()
    if not str(dest_path).startswith(str(uploads_root)):
        raise InvalidInputError("Invalid upload filename")

    raw_bytes = await file.read()
    if not raw_bytes:
        raise InvalidInputError("Uploaded file is empty")

    dest_path.write_bytes(raw_bytes)
    clean_title = (title or "").strip() or Path(original_name).stem
    now = now_iso()

    await db_execute(
        """
        INSERT INTO study_materials (
            id, subject_id, title, file_name, file_type, file_path,
            file_size, page_count, processing_status, created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, 0, 'pending', ?, ?)
        """,
        (
            mat_id,
            subject_id,
            clean_title,
            original_name,
            ext.lstrip("."),
            str(dest_path),
            len(raw_bytes),
            now,
            now,
        ),
    )

    safe_mode = extraction_mode if extraction_mode in ("auto", "nvidia", "offline") else "auto"
    if process_async:
        background_tasks.add_task(
            extract_and_index_material,
            mat_id,
            subject_id,
            str(dest_path),
            auto_embed=True,
            extraction_mode=safe_mode,
        )
    else:
        await extract_and_index_material(
            mat_id,
            subject_id,
            str(dest_path),
            auto_embed=True,
            extraction_mode=safe_mode,
        )

    material = await get_material(mat_id)
    return material


@router.get("/materials/{material_id}")
async def get_material(material_id: str):
    """Get detailed study material metadata, extracted text preview, and chunk references."""
    row = await db_fetch_one(
        """
        SELECT m.*, s.name AS subject_name
        FROM study_materials m
        JOIN subjects s ON s.id = m.subject_id
        WHERE m.id = ?
        """,
        (material_id,),
    )
    if not row:
        raise NotFoundError(f"Study material '{material_id}' not found")

    chunks = await db_fetch_all(
        """
        SELECT id, chunk_index, page_number, slide_number, section_title, content, token_count
        FROM extracted_chunks
        WHERE material_id = ?
        ORDER BY chunk_index ASC
        LIMIT 100
        """,
        (material_id,),
    )
    extraction_metadata = None
    raw_meta = row.get("extraction_metadata_json")
    if raw_meta:
        try:
            extraction_metadata = json.loads(raw_meta)
        except Exception:
            extraction_metadata = None

    return {
        **row,
        "flagged_for_review": bool(row.get("flagged_for_review")),
        "extraction_metadata": extraction_metadata,
        "chunk_count": len(chunks),
        "chunks": chunks,
    }


@router.post("/materials/{material_id}/reprocess")
async def reprocess_material(
    material_id: str,
    extraction_mode: str = Query("auto"),
):
    """Retry extraction and indexing for a study material."""
    row = await db_fetch_one("SELECT * FROM study_materials WHERE id = ?", (material_id,))
    if not row:
        raise NotFoundError(f"Study material '{material_id}' not found")
    safe_mode = extraction_mode if extraction_mode in ("auto", "nvidia", "offline") else "auto"
    await extract_and_index_material(
        material_id,
        row["subject_id"],
        row["file_path"],
        auto_embed=True,
        extraction_mode=safe_mode,
    )
    return await get_material(material_id)


@router.delete("/materials/{material_id}")
async def delete_material(material_id: str):
    """Delete a study material, its chunks, FTS entries, and uploaded file."""
    row = await db_fetch_one("SELECT * FROM study_materials WHERE id = ?", (material_id,))
    if not row:
        raise NotFoundError(f"Study material '{material_id}' not found")

    await db_execute("DELETE FROM chunks_fts WHERE material_id = ?", (material_id,))
    await db_execute("DELETE FROM study_materials WHERE id = ?", (material_id,))

    file_path = Path(row["file_path"])
    if file_path.exists():
        try:
            os.unlink(file_path)
        except Exception as exc:
            logger.warning(f"Could not delete file {file_path}: {exc}")

    return {"deleted": True, "id": material_id}

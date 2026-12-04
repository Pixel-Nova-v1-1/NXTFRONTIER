"""Study materials upload, private storage, extraction status, preview, and management router."""

import json
import os
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, BackgroundTasks, File, Form, Query, UploadFile
from loguru import logger

from nova_study.config import UPLOADS_FOLDER
from nova_study.database.connection import (
    _use_postgres,
    db_execute,
    db_fetch_all,
    db_fetch_one,
    get_active_user_id,
    new_id,
    now_iso,
)
from nova_study.exceptions import InvalidInputError, NotFoundError, UnsupportedTypeException
from nova_study.ingestion.extractors import supported_extensions
from nova_study.ingestion.service import extract_and_index_material
from services.supabase.client import is_supabase_configured
from services.supabase.documents import (
    create_and_upload_document,
    delete_user_document,
    get_user_document,
    list_user_documents,
    process_supabase_document,
)
from services.supabase.storage import supabase_storage

router = APIRouter(tags=["materials"])


def _supabase_active() -> bool:
    return _use_postgres() and is_supabase_configured()


@router.get("/materials")
async def list_materials(
    subject_id: Optional[str] = Query(None),
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
):
    """List study materials owned by the authenticated user with pagination."""
    uid = get_active_user_id()
    if _supabase_active():
        return await list_user_documents(
            user_id=uid,
            subject_id=subject_id,
            limit=limit,
            offset=offset,
        )

    where = "WHERE 1=1"
    params: list[object] = []
    if subject_id:
        where += " AND m.subject_id = ?"
        params.append(subject_id)
    params.extend([limit, offset])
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
        LIMIT ? OFFSET ?
        """,
        tuple(params),
    )


@router.post("/materials/upload")
async def upload_material(
    background_tasks: BackgroundTasks,
    subject_id: str = Form(...),
    title: Optional[str] = Form(None),
    process_async: bool = Form(True),
    extraction_mode: str = Form("auto"),
    operation_id: Optional[str] = Form(None),
    file: UploadFile = File(...),
):
    """Upload a study file, store privately, and extract/chunk/embed it."""
    uid = get_active_user_id()
    safe_mode = extraction_mode if extraction_mode in ("auto", "nvidia", "offline") else "auto"
    raw_bytes = await file.read()
    original_name = Path(file.filename or "study_material.txt").name

    if _supabase_active():
        subject = await db_fetch_one(
            "SELECT id FROM subjects WHERE id = ? AND user_id = ?",
            (subject_id, uid),
        )
        if not subject:
            raise NotFoundError(f"Subject '{subject_id}' not found")

        doc, is_dup = await create_and_upload_document(
            user_id=uid,
            subject_id=subject_id,
            title=title,
            raw_bytes=raw_bytes,
            original_filename=original_name,
            declared_mime=file.content_type,
            operation_id=operation_id,
        )
        if is_dup:
            return await get_user_document(doc["id"], user_id=uid)

        if process_async:
            background_tasks.add_task(
                process_supabase_document,
                document_id=doc["id"],
                user_id=uid,
                raw_bytes=raw_bytes,
                extraction_mode=safe_mode,
                resume_only=False,
                operation_id=operation_id,
            )
        else:
            await process_supabase_document(
                document_id=doc["id"],
                user_id=uid,
                raw_bytes=raw_bytes,
                extraction_mode=safe_mode,
                resume_only=False,
                operation_id=operation_id,
            )
        return await get_user_document(doc["id"], user_id=uid)

    # Local SQLite fallback (offline unit tests)
    subject = await db_fetch_one("SELECT id FROM subjects WHERE id = ?", (subject_id,))
    if not subject:
        raise NotFoundError(f"Subject '{subject_id}' not found")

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

    if process_async:
        background_tasks.add_task(
            extract_and_index_material,
            mat_id,
            subject_id,
            str(dest_path),
            auto_embed=True,
            extraction_mode=safe_mode,
            operation_id=operation_id,
        )
    else:
        await extract_and_index_material(
            mat_id,
            subject_id,
            str(dest_path),
            auto_embed=True,
            extraction_mode=safe_mode,
            operation_id=operation_id,
        )

    return await get_material(mat_id)


@router.get("/materials/{material_id}")
async def get_material(material_id: str):
    """Get detailed study material metadata, extracted text preview, and chunk references."""
    uid = get_active_user_id()
    if _supabase_active():
        return await get_user_document(material_id, user_id=uid, include_chunks=True)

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


@router.get("/materials/{material_id}/signed-url")
async def get_material_signed_url(
    material_id: str,
    expires_in: Optional[int] = Query(None, ge=30, le=3600),
):
    """Generate a short-lived signed URL for private document access after strict ownership verification."""
    uid = get_active_user_id()
    if not _supabase_active():
        raise InvalidInputError("Signed storage URLs are only available when Supabase Storage is configured.")
    doc = await get_user_document(material_id, user_id=uid, include_chunks=False)
    signed_url = supabase_storage.create_signed_url(
        doc["storage_path"],
        expected_user_id=uid,
        expires_in=expires_in,
    )
    return {
        "document_id": material_id,
        "signed_url": signed_url,
        "expires_in": expires_in or 300,
    }


@router.post("/materials/{material_id}/reprocess")
async def reprocess_material(
    material_id: str,
    extraction_mode: str = Query("auto"),
    force_reextract: bool = Query(False),
    operation_id: Optional[str] = Query(None),
):
    """Retry extraction or resume embedding for a study material owned by the current user."""
    uid = get_active_user_id()
    safe_mode = extraction_mode if extraction_mode in ("auto", "nvidia", "offline") else "auto"

    if _supabase_active():
        await process_supabase_document(
            document_id=material_id,
            user_id=uid,
            extraction_mode=safe_mode,
            resume_only=not force_reextract,
            operation_id=operation_id,
        )
        return await get_user_document(material_id, user_id=uid)

    row = await db_fetch_one("SELECT * FROM study_materials WHERE id = ?", (material_id,))
    if not row:
        raise NotFoundError(f"Study material '{material_id}' not found")
    await extract_and_index_material(
        material_id,
        row["subject_id"],
        row["file_path"],
        auto_embed=True,
        extraction_mode=safe_mode,
        operation_id=operation_id,
    )
    return await get_material(material_id)


@router.delete("/materials/{material_id}")
async def delete_material(material_id: str):
    """Delete a study material, its chunks, embeddings, FTS entries, and private stored file."""
    uid = get_active_user_id()
    if _supabase_active():
        return await delete_user_document(material_id, user_id=uid)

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

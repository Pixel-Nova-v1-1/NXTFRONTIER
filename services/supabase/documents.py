"""Supabase PostgreSQL + pgvector repository for documents, chunks, embeddings, and user-scoped RAG."""

import hashlib
import json
import os
import re
import tempfile
import uuid
from pathlib import Path
from typing import Any, Optional

from loguru import logger

from nova_study import config as cfg
from nova_study.ai.model_router import model_router
from nova_study.ai.security import redact_secrets
from nova_study.exceptions import NotFoundError
from nova_study.ingestion.chunker import chunk_segments
from nova_study.ingestion.extractors import extract_study_file_async
from nova_study.ingestion.retriever import RetrievedChunk
from services.progress import progress_broker
from services.supabase.client import get_pg_pool
from services.supabase.storage import compute_sha256, supabase_storage


def _vector_literal(vec: list[float]) -> str:
    return "[" + ",".join(f"{float(v):.8f}" for v in vec) + "]"


async def find_duplicate_user_document(
    *,
    user_id: str,
    file_hash: str,
    subject_id: Optional[str] = None,
) -> Optional[dict[str, Any]]:
    """Find an existing non-failed document with the same SHA-256 hash owned by the user."""
    pool = await get_pg_pool()
    async with pool.connection() as conn:
        async with conn.cursor() as cur:
            if subject_id:
                await cur.execute(
                    """
                    SELECT d.*, s.name AS subject_name
                    FROM public.documents d
                    LEFT JOIN public.subjects s ON s.id = d.subject_id
                    WHERE d.user_id = %s::uuid AND d.file_hash = %s AND d.subject_id = %s AND d.status <> 'failed'
                    ORDER BY d.created_at DESC
                    LIMIT 1
                    """,
                    (user_id, file_hash, subject_id),
                )
            else:
                await cur.execute(
                    """
                    SELECT d.*, s.name AS subject_name
                    FROM public.documents d
                    LEFT JOIN public.subjects s ON s.id = d.subject_id
                    WHERE d.user_id = %s::uuid AND d.file_hash = %s AND d.status <> 'failed'
                    ORDER BY d.created_at DESC
                    LIMIT 1
                    """,
                    (user_id, file_hash),
                )
            row = await cur.fetchone()
            return _normalize_document_row(dict(row)) if row else None


def _normalize_document_row(row: dict[str, Any]) -> dict[str, Any]:
    """Map PostgreSQL documents row into API response shape compatible with Nova Study UI."""
    meta = row.get("extraction_metadata_json")
    if isinstance(meta, str):
        try:
            meta = json.loads(meta)
        except Exception:
            meta = None

    status = str(row.get("status") or "uploaded")
    # Backward-compatible status alias alongside granular Supabase lifecycle status
    ui_status = (
        "completed"
        if status == "ready"
        else "failed"
        if status == "failed"
        else "pending"
        if status in ("uploaded", "queued")
        else "processing"
    )
    ext = Path(str(row.get("original_filename") or row.get("filename") or "")).suffix.lstrip(".").lower()

    return {
        "id": str(row["id"]),
        "user_id": str(row["user_id"]),
        "subject_id": row.get("subject_id"),
        "subject_name": row.get("subject_name"),
        "title": row["title"],
        "filename": row["filename"],
        "file_name": row["original_filename"],
        "original_filename": row["original_filename"],
        "file_type": ext or "txt",
        "mime_type": row["mime_type"],
        "storage_path": row["storage_path"],
        "compressed_storage_path": row.get("compressed_storage_path"),
        "file_size": int(row["file_size"]),
        "compressed_size": int(row["compressed_size"]) if row.get("compressed_size") is not None else None,
        "file_hash": row["file_hash"],
        "status": status,
        "processing_status": ui_status,
        "processing_error": row.get("error_message"),
        "error_message": row.get("error_message"),
        "extraction_method": row.get("extraction_method"),
        "page_count": int(row.get("page_count") or 0),
        "extracted_text": row.get("extracted_text"),
        "raw_extracted_text": row.get("raw_extracted_text"),
        "extraction_metadata": meta,
        "flagged_for_review": bool(row.get("flagged_for_review")),
        "chunk_count": int(row.get("chunk_count") or 0),
        "created_at": row["created_at"].isoformat() if hasattr(row["created_at"], "isoformat") else str(row["created_at"]),
        "updated_at": row["updated_at"].isoformat() if hasattr(row["updated_at"], "isoformat") else str(row["updated_at"]),
    }


async def list_user_documents(
    *,
    user_id: str,
    subject_id: Optional[str] = None,
    limit: int = 50,
    offset: int = 0,
) -> list[dict[str, Any]]:
    """Paginated listing of documents strictly owned by user_id."""
    limit = max(1, min(limit, 100))
    offset = max(0, offset)
    pool = await get_pg_pool()
    async with pool.connection() as conn:
        async with conn.cursor() as cur:
            where = "WHERE d.user_id = %s::uuid"
            params: list[Any] = [user_id]
            if subject_id:
                where += " AND d.subject_id = %s"
                params.append(subject_id)
            params.extend([limit, offset])
            await cur.execute(
                f"""
                SELECT d.id, d.user_id, d.subject_id, s.name AS subject_name,
                       d.title, d.filename, d.original_filename, d.storage_path,
                       d.compressed_storage_path, d.mime_type, d.file_size,
                       d.compressed_size, d.file_hash, d.status, d.extraction_method,
                       d.page_count, d.flagged_for_review, d.error_message,
                       d.created_at, d.updated_at,
                       (SELECT COUNT(*) FROM public.document_chunks c WHERE c.document_id = d.id) AS chunk_count
                FROM public.documents d
                LEFT JOIN public.subjects s ON s.id = d.subject_id
                {where}
                ORDER BY d.created_at DESC
                LIMIT %s OFFSET %s
                """,
                tuple(params),
            )
            rows = await cur.fetchall()
            return [_normalize_document_row(dict(r)) for r in rows]


async def get_user_document(
    document_id: str,
    *,
    user_id: str,
    include_chunks: bool = True,
) -> dict[str, Any]:
    """Fetch a single document + chunks strictly verifying ownership."""
    pool = await get_pg_pool()
    async with pool.connection() as conn:
        async with conn.cursor() as cur:
            await cur.execute(
                """
                SELECT d.*, s.name AS subject_name,
                       (SELECT COUNT(*) FROM public.document_chunks c WHERE c.document_id = d.id) AS chunk_count
                FROM public.documents d
                LEFT JOIN public.subjects s ON s.id = d.subject_id
                WHERE d.id = %s::uuid AND d.user_id = %s::uuid
                """,
                (document_id, user_id),
            )
            row = await cur.fetchone()
            if not row:
                raise NotFoundError(f"Document '{document_id}' not found")
            doc = _normalize_document_row(dict(row))

            if include_chunks:
                await cur.execute(
                    """
                    SELECT id, chunk_index, page_number, slide_number, section_title, content, token_count
                    FROM public.document_chunks
                    WHERE document_id = %s::uuid AND user_id = %s::uuid
                    ORDER BY chunk_index ASC
                    LIMIT 100
                    """,
                    (document_id, user_id),
                )
                chunks: list[dict[str, Any]] = []
                for c in await cur.fetchall():
                    c_dict: dict[str, Any] = dict(c)
                    c_dict["id"] = str(c_dict["id"])
                    chunks.append(c_dict)
                doc["chunks"] = chunks
                doc["chunk_count"] = max(doc["chunk_count"], len(chunks))
            return doc


async def update_document_status(
    document_id: str,
    *,
    user_id: str,
    status: str,
    error_message: Optional[str] = None,
) -> None:
    pool = await get_pg_pool()
    async with pool.connection() as conn:
        async with conn.cursor() as cur:
            await cur.execute(
                """
                UPDATE public.documents
                SET status = %s, error_message = %s, updated_at = NOW()
                WHERE id = %s::uuid AND user_id = %s::uuid
                """,
                (status, error_message, document_id, user_id),
            )
        await conn.commit()


async def create_and_upload_document(
    *,
    user_id: str,
    subject_id: Optional[str],
    title: Optional[str],
    raw_bytes: bytes,
    original_filename: str,
    declared_mime: Optional[str] = None,
    operation_id: Optional[str] = None,
) -> tuple[dict[str, Any], bool]:
    """Validate, check duplicate hash, upload to private Supabase Storage, and insert document row.

    Returns (document_dict, is_duplicate). Cleans up Storage on DB insert failure.
    """
    progress_broker.emit(
        operation_id,
        user_id=user_id,
        operation_type="document_upload",
        lifecycle="preparing",
        mode="determinate",
        percent=4,
        stage="preparing",
        stage_label="Preparing document",
        description=f"Preparing {original_filename}",
        stage_min=0,
        stage_max=5,
    )
    progress_broker.emit(
        operation_id,
        user_id=user_id,
        operation_type="document_upload",
        lifecycle="processing",
        mode="determinate",
        percent=22,
        stage="validating",
        stage_label="Validating document",
        description="Checking file signature, extension, and duplicate hash",
        stage_min=20,
        stage_max=25,
    )
    file_hash = compute_sha256(raw_bytes)
    existing = await find_duplicate_user_document(
        user_id=user_id,
        file_hash=file_hash,
        subject_id=subject_id,
    )
    if existing and existing["status"] == "ready":
        progress_broker.emit(
            operation_id,
            user_id=user_id,
            operation_type="document_upload",
            lifecycle="completed",
            mode="determinate",
            percent=100,
            stage="completed",
            stage_label="Document already indexed",
            description="Matching document found in your library.",
            result_id=existing["id"],
        )
        return existing, True

    doc_id = str(uuid.uuid4())
    progress_broker.emit(
        operation_id,
        user_id=user_id,
        operation_type="document_upload",
        lifecycle="processing",
        mode="stage_estimated",
        percent=16,
        stage="uploading",
        stage_label="Saving to private storage",
        description=f"Storing {original_filename} in private Supabase Storage",
        stage_min=5,
        stage_max=20,
    )
    storage_meta = supabase_storage.upload_document(
        user_id=user_id,
        document_id=doc_id,
        raw_bytes=raw_bytes,
        original_filename=original_filename,
        declared_mime=declared_mime,
    )
    progress_broker.emit(
        operation_id,
        user_id=user_id,
        operation_type="document_upload",
        lifecycle="processing",
        mode="determinate",
        percent=24,
        stage="validating",
        stage_label="Validated document metadata",
        description="Private storage object created.",
        stage_min=20,
        stage_max=25,
    )
    clean_title = (title or "").strip() or Path(storage_meta["original_filename"]).stem

    pool = await get_pg_pool()
    try:
        async with pool.connection() as conn:
            async with conn.cursor() as cur:
                await cur.execute(
                    """
                    INSERT INTO public.documents (
                        id, user_id, subject_id, title, filename, original_filename,
                        storage_path, compressed_storage_path, mime_type, file_size,
                        compressed_size, file_hash, status
                    ) VALUES (
                        %s::uuid, %s::uuid, %s, %s, %s, %s,
                        %s, %s, %s, %s,
                        %s, %s, 'uploaded'
                    )
                    """,
                    (
                        doc_id,
                        user_id,
                        subject_id,
                        clean_title,
                        storage_meta["filename"],
                        storage_meta["original_filename"],
                        storage_meta["storage_path"],
                        storage_meta["compressed_storage_path"],
                        storage_meta["mime_type"],
                        storage_meta["file_size"],
                        storage_meta["compressed_size"],
                        storage_meta["file_hash"],
                    ),
                )
            await conn.commit()
    except Exception:
        # Roll back uploaded Storage objects to prevent orphaned files
        try:
            supabase_storage.delete_document_objects(
                expected_user_id=user_id,
                storage_path=storage_meta["storage_path"],
                compressed_storage_path=storage_meta["compressed_storage_path"],
            )
        except Exception:
            pass
        raise

    return await get_user_document(doc_id, user_id=user_id, include_chunks=False), False


async def process_supabase_document(
    *,
    document_id: str,
    user_id: str,
    raw_bytes: Optional[bytes] = None,
    extraction_mode: str = "auto",
    resume_only: bool = True,
    operation_id: Optional[str] = None,
) -> dict[str, Any]:
    """Run extraction -> chunking -> pgvector embedding -> status='ready' cleanly and idempotently."""
    doc = await get_user_document(document_id, user_id=user_id, include_chunks=True)
    subject_id = doc.get("subject_id")

    def _emit(
        *,
        lifecycle: str,
        mode: str,
        percent: Optional[int],
        stage: str,
        stage_label: str,
        description: Optional[str] = None,
        stage_min: int = 0,
        stage_max: int = 100,
        error: Optional[str] = None,
    ) -> None:
        progress_broker.emit(
            operation_id,
            user_id=user_id,
            operation_type="document_upload",
            lifecycle=lifecycle,  # type: ignore[arg-type]
            mode=mode,  # type: ignore[arg-type]
            percent=percent,
            stage=stage,
            stage_label=stage_label,
            description=description,
            stage_min=stage_min,
            stage_max=stage_max,
            error=error,
            result_id=document_id,
        )

    # Resumable path: if chunks already exist and caller wants resume, skip re-extraction
    existing_chunks = doc.get("chunks") or []
    if resume_only and existing_chunks and doc.get("extracted_text"):
        chunk_records = existing_chunks
        warnings: list[str] = []
        _emit(
            lifecycle="processing",
            mode="determinate",
            percent=78,
            stage="chunking",
            stage_label="Resuming from existing extracted chunks",
            description=f"{len(chunk_records)} chunk(s) ready for embedding",
            stage_min=70,
            stage_max=78,
        )
    else:
        await update_document_status(document_id, user_id=user_id, status="extracting")
        _emit(
            lifecycle="processing",
            mode="stage_estimated",
            percent=26,
            stage="extracting",
            stage_label="Extracting text / OCR",
            description=f"Processing {doc['original_filename']}",
            stage_min=25,
            stage_max=60,
        )
        if raw_bytes is None:
            raw_bytes = supabase_storage.download_document_bytes(
                doc["storage_path"],
                expected_user_id=user_id,
            )

        def _on_page(done: int, total: int, msg: str) -> None:
            if total > 1:
                pct = 25 + int((done / total) * 34)
                _emit(
                    lifecycle="processing",
                    mode="determinate",
                    percent=pct,
                    stage="extracting",
                    stage_label="Extracting text / OCR",
                    description=msg,
                    stage_min=25,
                    stage_max=60,
                )
            else:
                _emit(
                    lifecycle="processing",
                    mode="stage_estimated",
                    percent=28 if done == 0 else 58,
                    stage="extracting",
                    stage_label="Extracting text / OCR",
                    description=msg,
                    stage_min=25,
                    stage_max=60,
                )

        ext = Path(doc["original_filename"]).suffix or ".bin"
        try:
            with tempfile.TemporaryDirectory() as tmp_dir:
                tmp_path = Path(tmp_dir) / f"{document_id}{ext}"
                tmp_path.write_bytes(raw_bytes)
                extracted = await extract_study_file_async(
                    str(tmp_path),
                    document_id=document_id,
                    mode=extraction_mode,
                    on_page_progress=_on_page,
                )
        except Exception as exc:
            safe_err = redact_secrets(exc)[:400]
            await update_document_status(
                document_id,
                user_id=user_id,
                status="failed",
                error_message=safe_err,
            )
            _emit(
                lifecycle="failed",
                mode="determinate",
                percent=None,
                stage="failed",
                stage_label="Extraction failed",
                description=safe_err,
                error=safe_err,
            )
            return {"status": "failed", "error": safe_err}

        full_text = extracted.full_text
        norm_doc = extracted.normalized
        raw_text = norm_doc.full_raw_text if norm_doc else full_text
        extraction_method = (
            ",".join(dict.fromkeys(p.extractor_used for p in norm_doc.pages))
            if norm_doc and norm_doc.pages
            else "legacy"
        )
        flagged = bool(norm_doc and norm_doc.flagged_for_review)
        meta_json = norm_doc.model_dump_json() if norm_doc else None
        warnings = list(extracted.warnings)

        _emit(
            lifecycle="processing",
            mode="determinate",
            percent=64,
            stage="structuring",
            stage_label="Structuring extracted content",
            description=f"Normalized {extracted.page_count} page(s) via {extraction_method}",
            stage_min=60,
            stage_max=70,
        )

        # Save extracted output before chunking/embedding
        pool = await get_pg_pool()
        async with pool.connection() as conn:
            async with conn.cursor() as cur:
                await cur.execute(
                    """
                    UPDATE public.documents
                    SET status = 'extracted',
                        page_count = %s,
                        extraction_method = %s,
                        extracted_text = %s,
                        raw_extracted_text = %s,
                        extraction_metadata_json = %s::jsonb,
                        flagged_for_review = %s,
                        updated_at = NOW()
                    WHERE id = %s::uuid AND user_id = %s::uuid
                    """,
                    (
                        extracted.page_count,
                        extraction_method,
                        full_text,
                        raw_text,
                        meta_json,
                        flagged,
                        document_id,
                        user_id,
                    ),
                )
            await conn.commit()

        # Chunking phase
        await update_document_status(document_id, user_id=user_id, status="chunking")
        _emit(
            lifecycle="processing",
            mode="determinate",
            percent=72,
            stage="chunking",
            stage_label="Splitting into chunks",
            description="Creating page-preserving study chunks",
            stage_min=70,
            stage_max=78,
        )
        chunks = chunk_segments(extracted.segments)

        # Map page metadata from normalized pages to enrich chunk JSONB metadata
        page_meta_map = (
            {p.page_number: p for p in norm_doc.pages}
            if norm_doc and norm_doc.pages
            else {}
        )

        pool = await get_pg_pool()
        chunk_records = []
        async with pool.connection() as conn:
            async with conn.cursor() as cur:
                await cur.execute(
                    "DELETE FROM public.document_embeddings WHERE document_id = %s::uuid AND user_id = %s::uuid",
                    (document_id, user_id),
                )
                await cur.execute(
                    "DELETE FROM public.document_chunks WHERE document_id = %s::uuid AND user_id = %s::uuid",
                    (document_id, user_id),
                )
                total_chunks = max(1, len(chunks))
                for idx_c, c in enumerate(chunks):
                    cid = str(uuid.uuid4())
                    chash = hashlib.sha256(c.content.encode("utf-8")).hexdigest()
                    p_info = page_meta_map.get(c.page_number or 0)
                    c_meta = {
                        "headings": p_info.heading_hierarchy if p_info else [],
                        "has_tables": bool(p_info and p_info.tables),
                        "has_math": bool(p_info and p_info.math_expressions),
                        "extractor": p_info.extractor_used if p_info else extraction_method,
                    }
                    await cur.execute(
                        """
                        INSERT INTO public.document_chunks (
                            id, document_id, user_id, subject_id, chunk_index,
                            content, token_count, page_number, slide_number,
                            section_title, metadata, content_hash
                        ) VALUES (
                            %s::uuid, %s::uuid, %s::uuid, %s, %s,
                            %s, %s, %s, %s,
                            %s, %s::jsonb, %s
                        )
                        """,
                        (
                            cid,
                            document_id,
                            user_id,
                            subject_id,
                            c.chunk_index,
                            c.content,
                            c.token_count,
                            c.page_number,
                            c.slide_number,
                            c.section_title,
                            json.dumps(c_meta),
                            chash,
                        ),
                    )
                    chunk_records.append({"id": cid, "content": c.content})
                    if idx_c == len(chunks) - 1 or idx_c % 5 == 0:
                        _emit(
                            lifecycle="processing",
                            mode="determinate",
                            percent=72 + int(((idx_c + 1) / total_chunks) * 6),
                            stage="chunking",
                            stage_label="Splitting into chunks",
                            description=f"Saved chunk {idx_c + 1} of {len(chunks)}",
                            stage_min=70,
                            stage_max=78,
                        )
            await conn.commit()

    # Embedding phase (outside DB transaction so long AI calls never hold locks!)
    await update_document_status(document_id, user_id=user_id, status="embedding")
    _emit(
        lifecycle="processing",
        mode="stage_estimated",
        percent=80,
        stage="embedding",
        stage_label="Generating embeddings",
        description=f"Embedding {len(chunk_records)} chunk(s) for semantic search",
        stage_min=78,
        stage_max=92,
    )
    expected_dim = int(os.environ.get("SUPABASE_EMBEDDING_DIMENSION", str(cfg.SUPABASE_EMBEDDING_DIMENSION)) or 3072)
    embedded_ok = False
    has_embed_provider = any(p in model_router.configured_providers() for p in ("gemini", "nvidia"))

    if chunk_records and has_embed_provider:
        try:
            emb_resp = await model_router.route_embeddings(
                [str(c["content"]) for c in chunk_records],
                input_type="passage",
                preferred_dimension=expected_dim,
                user_id=user_id,
            )
            _emit(
                lifecycle="finalizing",
                mode="determinate",
                percent=93,
                stage="saving",
                stage_label="Saving to vector store",
                description=f"Writing {len(chunk_records)} embedding vector(s) to PostgreSQL + pgvector",
                stage_min=92,
                stage_max=98,
            )
            if emb_resp.vectors and len(emb_resp.vectors) == len(chunk_records) and emb_resp.dimension == expected_dim:
                pool = await get_pg_pool()
                async with pool.connection() as conn:
                    async with conn.cursor() as cur:
                        await cur.execute(
                            "DELETE FROM public.document_embeddings WHERE document_id = %s::uuid AND user_id = %s::uuid",
                            (document_id, user_id),
                        )
                        for idx, c in enumerate(chunk_records):
                            vec_lit = _vector_literal(emb_resp.vectors[idx])
                            await cur.execute(
                                """
                                INSERT INTO public.document_embeddings (
                                    id, document_id, chunk_id, user_id, embedding,
                                    embedding_model, embedding_version, embedding_dimension
                                ) VALUES (
                                    %s::uuid, %s::uuid, %s::uuid, %s::uuid, %s::vector,
                                    %s, 'v1', %s
                                )
                                """,
                                (
                                    str(uuid.uuid4()),
                                    document_id,
                                    str(c["id"]),
                                    user_id,
                                    vec_lit,
                                    emb_resp.model,
                                    emb_resp.dimension,
                                ),
                            )
                    await conn.commit()
                embedded_ok = True
            elif emb_resp.dimension != expected_dim:
                warnings.append(
                    f"Vector dimension {emb_resp.dimension} did not match pgvector column ({expected_dim}); full-text search remains active."
                )
        except Exception as exc:
            safe_err = redact_secrets(exc)
            warnings.append(f"Indexed full-text search (embeddings deferred: {safe_err})")
            logger.warning(f"Supabase embedding skipped for {document_id}: {safe_err}")

    _emit(
        lifecycle="finalizing",
        mode="determinate",
        percent=99,
        stage="finalizing",
        stage_label="Final validation and completion",
        description="Finalizing document status",
        stage_min=98,
        stage_max=99,
    )
    await update_document_status(
        document_id,
        user_id=user_id,
        status="ready",
        error_message="; ".join(warnings)[:400] if warnings else None,
    )
    _emit(
        lifecycle="completed",
        mode="determinate",
        percent=100,
        stage="completed",
        stage_label="Document ready",
        description=f"Indexed {len(chunk_records)} chunk(s)",
        stage_min=100,
        stage_max=100,
    )
    return {
        "status": "ready",
        "chunks_created": len(chunk_records),
        "embedded": embedded_ok,
        "warnings": warnings,
    }


async def delete_user_document(document_id: str, *, user_id: str) -> dict[str, Any]:
    """Delete embeddings, chunks, storage objects, and metadata strictly after ownership verification."""
    doc = await get_user_document(document_id, user_id=user_id, include_chunks=False)

    # 1. Remove private storage objects first (retryable if fails before DB deletion)
    supabase_storage.delete_document_objects(
        expected_user_id=user_id,
        storage_path=doc["storage_path"],
        compressed_storage_path=doc.get("compressed_storage_path"),
    )

    # 2. Remove embeddings, chunks, and document row inside one transaction
    pool = await get_pg_pool()
    async with pool.connection() as conn:
        async with conn.cursor() as cur:
            await cur.execute(
                "DELETE FROM public.document_embeddings WHERE document_id = %s::uuid AND user_id = %s::uuid",
                (document_id, user_id),
            )
            await cur.execute(
                "DELETE FROM public.document_chunks WHERE document_id = %s::uuid AND user_id = %s::uuid",
                (document_id, user_id),
            )
            await cur.execute(
                "DELETE FROM public.documents WHERE id = %s::uuid AND user_id = %s::uuid",
                (document_id, user_id),
            )
        await conn.commit()

    return {"deleted": True, "id": document_id}


async def retrieve_supabase_chunks(
    query: str,
    *,
    user_id: str,
    subject_id: Optional[str] = None,
    document_ids: Optional[list[str]] = None,
    limit: int = cfg.MAX_RETRIEVED_CHUNKS,
) -> list[RetrievedChunk]:
    """User-scoped hybrid pgvector + PostgreSQL full-text RAG retrieval."""
    limit = max(1, min(limit, 8))
    if not query or not query.strip():
        return []

    expected_dim = int(os.environ.get("SUPABASE_EMBEDDING_DIMENSION", str(cfg.SUPABASE_EMBEDDING_DIMENSION)) or 3072)
    vec_hits: dict[str, tuple[float, dict[str, Any]]] = {}

    has_embed_provider = any(p in model_router.configured_providers() for p in ("gemini", "nvidia"))
    if has_embed_provider:
        try:
            emb_resp = await model_router.route_embeddings(
                [query],
                input_type="query",
                preferred_dimension=expected_dim,
                user_id=user_id,
            )
            if emb_resp.vectors and emb_resp.vectors[0] and len(emb_resp.vectors[0]) == expected_dim:
                q_lit = _vector_literal(emb_resp.vectors[0])
                pool = await get_pg_pool()
                async with pool.connection() as conn:
                    async with conn.cursor() as cur:
                        await cur.execute(
                            """
                            SELECT * FROM public.match_document_chunks(
                                %s::vector, %s, %s, %s::uuid[], %s::uuid, NULL
                            )
                            """,
                            (
                                q_lit,
                                limit * 3,
                                subject_id,
                                document_ids if document_ids else None,
                                user_id,
                            ),
                        )
                        for r in await cur.fetchall():
                            r_dict: dict[str, Any] = dict(r)
                            cid = str(r_dict["chunk_id"])
                            vec_hits[cid] = (float(r_dict.get("similarity") or 0.0), r_dict)
        except Exception as exc:
            logger.warning(f"pgvector retrieval fell back to Postgres FTS: {redact_secrets(exc)}")

    # Full-text search scoped strictly to user_id
    fts_hits: dict[str, tuple[float, dict[str, Any]]] = {}
    pool = await get_pg_pool()
    async with pool.connection() as conn:
        async with conn.cursor() as cur:
            where = ["dc.user_id = %s::uuid", "d.user_id = %s::uuid"]
            params: list[Any] = [query, user_id, user_id]
            if subject_id:
                where.append("dc.subject_id = %s")
                params.append(subject_id)
            if document_ids:
                where.append("dc.document_id = ANY(%s::uuid[])")
                params.append(document_ids)
            params.append(limit * 3)

            await cur.execute(
                f"""
                SELECT
                    dc.id AS chunk_id,
                    dc.document_id,
                    d.title AS document_title,
                    d.original_filename,
                    dc.subject_id,
                    dc.content,
                    dc.page_number,
                    dc.slide_number,
                    dc.section_title,
                    ts_rank(to_tsvector('english', dc.content), plainto_tsquery('english', %s)) AS fts_rank
                FROM public.document_chunks dc
                JOIN public.documents d ON d.id = dc.document_id
                WHERE {' AND '.join(where)}
                ORDER BY fts_rank DESC, dc.chunk_index ASC
                LIMIT %s
                """,
                tuple(params),
            )
            for r in await cur.fetchall():
                fts_dict: dict[str, Any] = dict(r)
                cid = str(fts_dict["chunk_id"])
                fts_hits[cid] = (float(fts_dict.get("fts_rank") or 0.0), fts_dict)

    # Reciprocal Rank + Similarity fusion
    all_ids = set(vec_hits.keys()) | set(fts_hits.keys())
    query_terms = set(re.findall(r"[a-zA-Z0-9]{2,}", query.lower()))
    scored: list[tuple[float, dict[str, Any]]] = []

    for cid in all_ids:
        v_score, v_row = vec_hits.get(cid, (0.0, {}))
        f_score, f_row = fts_hits.get(cid, (0.0, {}))
        row = v_row or f_row
        score = max(0.0, v_score) * 0.75 + min(1.0, f_score) * 0.35
        if query_terms:
            low = str(row.get("content") or "").lower()
            hits = sum(1 for t in query_terms if t in low)
            score += (hits / max(1, len(query_terms))) * 0.1
        scored.append((score, row))

    scored.sort(key=lambda item: item[0], reverse=True)
    results: list[RetrievedChunk] = []
    for score, row in scored[:limit]:
        results.append(
            RetrievedChunk(
                chunk_id=str(row["chunk_id"]),
                material_id=str(row["document_id"]),
                material_title=str(row.get("document_title") or row.get("original_filename") or "Document"),
                subject_id=str(row.get("subject_id") or ""),
                content=str(row["content"]),
                page_number=row.get("page_number"),
                slide_number=row.get("slide_number"),
                section_title=row.get("section_title"),
                score=round(float(score), 4),
            )
        )
    return results
